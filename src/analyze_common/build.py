"""Building a consumer app: the bundled assets, the PyInstaller bundle and the platform installer.

The consumer's ``build.py`` passes its ``App`` to ``main()``; the command line is the same for every consumer:

    python build.py                     # Download assets + verify + PyInstaller
    python build.py --installer         # + platform installer (Inno Setup / DMG)
    python build.py --skip-download     # Skip asset download (use existing)
    python build.py --skip-build        # Skip PyInstaller build
    python build.py --update-checksums  # Download assets + update checksums.json
    python build.py --ffmpeg-only       # Download ffmpeg/ffprobe into build_assets/bin only
"""

import argparse
import hashlib
import io
import json
import os
import shutil
import stat
import subprocess
import sys
import urllib.request
import zipfile
from dataclasses import dataclass
from pathlib import Path

from analyze_common import ffmpeg_release, network

IS_WINDOWS = sys.platform == "win32"
IS_MAC = sys.platform == "darwin"

_EXE = ".exe" if IS_WINDOWS else ""
REQUIRED_BINS = [f"ffmpeg{_EXE}", f"ffprobe{_EXE}", f"deno{_EXE}"]
UPLOT_FILES = ("uPlot.iife.min.js", "uPlot.min.css")


@dataclass(frozen=True)
class App:
    """A consumer app: its repository root, its Python package (``analyze_loudness``), the name its window, ``.app``
    and DMG carry (``Loudness Analyzer``) and the uPlot version it bundles."""

    root: Path
    package: str
    display_name: str
    uplot_version: str

    @property
    def dist_name(self) -> str:
        """``analyze-loudness``: the spec's file name and the PyInstaller COLLECT directory."""
        return self.package.replace("_", "-")

    @property
    def spec(self) -> Path:
        return self.root / f"{self.dist_name}.spec"

    @property
    def iss(self) -> Path:
        return self.root / "installer.iss"

    @property
    def dist_bundle(self) -> Path:
        return self.root / "dist" / self.dist_name

    @property
    def dist_app(self) -> Path:
        return self.root / "dist" / f"{self.display_name}.app"

    @property
    def dmg_name(self) -> str:
        return self.display_name.replace(" ", "-") + ".dmg"

    @property
    def bin_dir(self) -> Path:
        return self.root / "build_assets" / "bin"

    @property
    def vendor_dir(self) -> Path:
        return self.root / "frontend" / "vendor"

    @property
    def checksums_file(self) -> Path:
        return self.root / "build_assets" / "checksums.json"

    @property
    def ffmpeg_pin(self) -> Path:
        """The ffmpeg/ffprobe series of each OS and the macOS builds (analyze_common.ffmpeg_release).
        macOS fetches the arm64 native build from semnil/ffmpeg-macos-build, so the bundle has no x86_64 binary
        (macOS 26 warns that support for apps for Intel processors is ending); there is no x86_64 support for Intel Macs.
        Windows fetches the build of the pin's Windows series in BtbN/FFmpeg-Builds' latest."""
        return self.root / "build_assets" / "ffmpeg.json"


def _read_version(app: App) -> str:
    import re
    init = app.root / "src" / app.package / "__init__.py"
    match = re.search(r'__version__\s*=\s*"([^"]+)"', init.read_text())
    return match.group(1)


def _read_mutex_name(app: App) -> str:
    """The ``mutex_name`` of UPDATE_CONFIG in src/<package>/update.py."""
    import ast
    path = app.root / "src" / app.package / "update.py"
    tree = ast.parse(path.read_text(encoding="utf-8"))
    for node in ast.walk(tree):
        if isinstance(node, ast.keyword) and node.arg == "mutex_name" and isinstance(node.value, ast.Constant):
            return node.value.value
    raise SystemExit(f"mutex_name not found in src/{app.package}/update.py")


def _sha256(path: Path) -> str:
    """Compute SHA256 hex digest for a file."""
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(8192), b""):
            h.update(chunk)
    return h.hexdigest()


def _load_checksums(app: App) -> dict:
    if app.checksums_file.exists():
        return json.loads(app.checksums_file.read_text(encoding="utf-8"))
    return {}


def _save_checksums(app: App, checksums: dict):
    app.checksums_file.parent.mkdir(parents=True, exist_ok=True)
    app.checksums_file.write_text(
        json.dumps(checksums, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )
    print(f"\nChecksums saved: {app.checksums_file}")


def _verify_checksums(app: App):
    """Verify uPlot CDN assets against checksums.json. The arm64 ffmpeg/ffprobe
    are verified by `_download_ffmpeg_macos()` with the SHA256 in build_assets/ffmpeg.json.
    deno and the Windows ffmpeg come from dynamic sources (latest tag / the
    series' latest build), so they are not pinned in advance."""
    all_checksums = _load_checksums(app)
    uplot = all_checksums.get("uplot") if all_checksums else None
    if not uplot:
        print("WARNING: checksums.json missing or has no uplot entry -- skipping")
        print("  Run 'python build.py --update-checksums' to generate it")
        return

    errors = []
    for file_key, expected_hash in uplot.items():
        if not file_key.startswith("sha256_"):
            continue
        filename = file_key.replace("sha256_", "", 1)
        path = app.vendor_dir / filename
        if not path.exists():
            errors.append(f"  {path.name}: file not found")
            continue
        actual = _sha256(path)
        if actual != expected_hash:
            errors.append(
                f"  {path.name}: MISMATCH\n"
                f"    expected: {expected_hash}\n"
                f"    actual:   {actual}"
            )
        else:
            print(f"  {path.name}: OK")

    if errors:
        print("\nChecksum verification FAILED:")
        for e in errors:
            print(e)
        print("\nIf assets were intentionally updated, run:")
        print("  python build.py --update-checksums")
        sys.exit(1)
    else:
        print("All checksums verified.")


def download_assets(app: App) -> None:
    """Download or update all external assets."""
    app.bin_dir.mkdir(parents=True, exist_ok=True)
    app.vendor_dir.mkdir(parents=True, exist_ok=True)

    _download_deno(app)
    _download_ffmpeg(app)
    _download_uplot(app)


def _make_executable(path: Path) -> None:
    if not IS_WINDOWS:
        path.chmod(path.stat().st_mode | stat.S_IEXEC | stat.S_IXGRP | stat.S_IXOTH)


def _github_api_open(url: str):
    """Open a GitHub API URL, adding auth header if GITHUB_TOKEN is set (avoids 60/hr rate limit)."""
    req = urllib.request.Request(url)
    token = os.environ.get("GITHUB_TOKEN") or os.environ.get("GH_TOKEN")
    if token:
        # Not carried to the host of a redirect, which urllib does with a header added by add_header().
        req.add_unredirected_header("Authorization", f"Bearer {token}")
    req.add_header("Accept", "application/vnd.github+json")
    return network.urlopen(req)


def _download_deno(app: App):
    """Download latest deno binary (required by yt-dlp for YouTube JS extraction)."""
    deno_exe = f"deno{_EXE}"
    dest = app.bin_dir / deno_exe
    print("Fetching latest deno release info...")
    with _github_api_open(
        "https://api.github.com/repos/denoland/deno/releases/latest"
    ) as r:
        release = json.loads(r.read())
    tag = release["tag_name"]

    if dest.exists():
        print(f"  {deno_exe} exists, updating to {tag}...")
    else:
        print(f"  Downloading deno {tag}...")

    if IS_WINDOWS:
        asset = "deno-x86_64-pc-windows-msvc.zip"
    elif IS_MAC:
        # Universal2 is not provided; grab arm64 for Apple Silicon runners.
        asset = "deno-aarch64-apple-darwin.zip"
    else:
        asset = "deno-x86_64-unknown-linux-gnu.zip"

    url = f"https://github.com/denoland/deno/releases/download/{tag}/{asset}"
    with network.urlopen(url) as r:
        data = io.BytesIO(r.read())

    member = "deno.exe" if IS_WINDOWS else "deno"
    with zipfile.ZipFile(data) as zf:
        with zf.open(member) as src, open(dest, "wb") as dst:
            shutil.copyfileobj(src, dst)
    _make_executable(dest)
    print(f"  -> {dest} ({dest.stat().st_size // 1024 // 1024} MB)")


def _get_ffmpeg_win_url(app: App) -> str:
    """Get the download URL for the win64 gpl build of the pin's Windows ffmpeg series."""
    # Windows reads only its series, so a pin that still names the osxexperts.net builds, as a consumer's does until
    # its own update follows this library's, builds as well.
    series = ffmpeg_release.load_pin(app.ffmpeg_pin, released=True)["windows_x64"]["series"]
    print(f"Fetching the ffmpeg {series} build (BtbN/FFmpeg-Builds latest)...")
    token = os.environ.get("GITHUB_TOKEN") or os.environ.get("GH_TOKEN")
    asset = ffmpeg_release.btbn_asset(ffmpeg_release.fetch_btbn_latest(token), series)
    print(f"  Found: {asset['name']}")
    return asset["url"]


def _download_ffmpeg(app: App):
    """Download latest ffmpeg/ffprobe build for the current platform."""
    if IS_WINDOWS:
        _download_ffmpeg_windows(app)
    elif IS_MAC:
        _download_ffmpeg_macos(app)
    else:
        raise RuntimeError(f"Unsupported platform: {sys.platform}")


def _download_ffmpeg_windows(app: App):
    url = _get_ffmpeg_win_url(app)
    print("Downloading ffmpeg (win64)...")
    with network.urlopen(url) as r:
        data = io.BytesIO(r.read())

    with zipfile.ZipFile(data) as zf:
        for name in zf.namelist():
            basename = Path(name).name
            if basename in ("ffmpeg.exe", "ffprobe.exe"):
                dest = app.bin_dir / basename
                with zf.open(name) as src, open(dest, "wb") as dst:
                    shutil.copyfileobj(src, dst)
                print(f"  -> {dest} ({dest.stat().st_size // 1024 // 1024} MB)")


def _download_ffmpeg_macos(app: App):
    """Download arm64-native ffmpeg/ffprobe (semnil/ffmpeg-macos-build) with SHA256 verification, and the release's
    NOTICES.txt when the pin names it (build_assets/bin/ffmpeg-NOTICES.txt, which the spec bundles)."""
    macos = ffmpeg_release.load_pin(app.ffmpeg_pin)["macos_arm64"]
    for name in ffmpeg_release.TOOLS:
        print(f"Downloading {name} {macos['series']} arm64 (semnil/ffmpeg-macos-build)...")
        dest = app.bin_dir / name
        dest.write_bytes(ffmpeg_release.fetch_macos_binary(macos[name], name))
        _make_executable(dest)
        size_mb = dest.stat().st_size // 1024 // 1024
        print(f"  -> {dest} ({size_mb} MB, arm64)")
    notices = app.bin_dir / ffmpeg_release.MACOS_NOTICES
    if "notices" in macos:
        print(f"Downloading {ffmpeg_release.NOTICES_ASSET} (semnil/ffmpeg-macos-build)...")
        notices.write_bytes(ffmpeg_release.fetch_macos_notices_text(macos["notices"]))
        print(f"  -> {notices}")
    else:
        # A copy from a build of an earlier pin would name other binaries.
        notices.unlink(missing_ok=True)


def _download_uplot(app: App):
    """Download uPlot JS/CSS."""
    base = f"https://cdn.jsdelivr.net/npm/uplot@{app.uplot_version}/dist"
    for filename in UPLOT_FILES:
        dest = app.vendor_dir / filename
        print(f"Downloading {filename}...")
        with network.urlopen(f"{base}/{filename}") as r:
            dest.write_bytes(r.read())
        print(f"  -> {dest}")


def update_checksums(app: App):
    """Download assets and compute checksums.json for static CDN-hosted uPlot.

    deno (latest) and ffmpeg/ffprobe (the series' latest from BtbN / semnil/ffmpeg-macos-build version-pinned)
    update quickly and differ between platforms, so they are not SHA-pinned in
    advance. The semnil/ffmpeg-macos-build arm64 build is verified on its own with the SHA256
    in build_assets/ffmpeg.json.
    """
    download_assets(app)

    print("\nComputing checksums for uPlot CDN assets...")
    uplot_entry = {"version": app.uplot_version}
    for filename in UPLOT_FILES:
        h = _sha256(app.vendor_dir / filename)
        uplot_entry[f"sha256_{filename}"] = h
        print(f"  {filename}: {h[:16]}...")

    _save_checksums(app, {"uplot": uplot_entry})


def check_prerequisites(app: App):
    """Verify all build requirements are met."""
    errors = []

    try:
        import PyInstaller  # noqa: F401
    except ImportError:
        errors.append("PyInstaller not installed: pip install pyinstaller")

    try:
        import certifi  # noqa: F401
    except ImportError:
        errors.append('certifi not installed (the update check\'s CA bundle): pip install -e ".[gui]"')

    for name in REQUIRED_BINS:
        if not (app.bin_dir / name).exists():
            errors.append(f"Missing binary: build_assets/bin/{name}")
    macos = {}
    if sys.platform == "darwin" and app.ffmpeg_pin.exists():
        macos = ffmpeg_release.load_pin(app.ffmpeg_pin, released=True)["macos_arm64"]
    if "notices" in macos and not (app.bin_dir / ffmpeg_release.MACOS_NOTICES).exists():
        errors.append(f"Missing notices: build_assets/bin/{ffmpeg_release.MACOS_NOTICES}")

    if errors:
        print("Build prerequisites not met:")
        for e in errors:
            print(f"  - {e}")
        sys.exit(1)


def _build_icns_macos(app: App):
    """Generate icon.icns from icon.iconset/ on macOS so .app bundles carry the icon."""
    if not IS_MAC:
        return
    iconset = app.root / "build_assets" / "icon.iconset"
    icns = app.root / "build_assets" / "icon.icns"
    if not iconset.is_dir():
        print(f"WARNING: {iconset} not found -- .app will lack an icon")
        return
    iconutil = shutil.which("iconutil")
    if not iconutil:
        print("WARNING: iconutil not found -- .app will lack an icon")
        return
    print("Building icon.icns from icon.iconset/ ...")
    subprocess.run(
        [iconutil, "-c", "icns", str(iconset), "-o", str(icns)],
        check=True,
    )
    print(f"  -> {icns}")


def build_pyinstaller(app: App):
    """Run PyInstaller to create the application bundle."""
    _build_icns_macos(app)
    print("\n" + "=" * 60)
    print("  Building with PyInstaller...")
    print("=" * 60)
    subprocess.run(
        [sys.executable, "-m", "PyInstaller", str(app.spec), "--noconfirm"],
        check=True,
    )
    out = app.dist_app if IS_MAC else app.dist_bundle
    print(f"\nBuild output: {out}")


def build_installer(app: App):
    """Dispatch to the platform-specific installer builder."""
    if IS_WINDOWS:
        _build_inno(app)
    elif IS_MAC:
        _build_dmg(app)
    else:
        print(f"No installer builder configured for {sys.platform}.")


def _build_dmg(app: App):
    """Run create-dmg to package the macOS .app into a DMG."""
    if not app.dist_app.exists():
        print(f"\n.app bundle not found: {app.dist_app}. Skipping DMG creation.")
        return

    create_dmg = shutil.which("create-dmg")
    if not create_dmg:
        print("\ncreate-dmg not found. Install with: brew install create-dmg")
        return

    output_dir = app.root / "installer_output"
    output_dir.mkdir(parents=True, exist_ok=True)
    dmg_path = output_dir / app.dmg_name
    if dmg_path.exists():
        dmg_path.unlink()

    print("\n" + "=" * 60)
    print("  Building DMG with create-dmg...")
    print("=" * 60)
    subprocess.run(
        [
            create_dmg,
            "--volname", app.display_name,
            "--window-size", "600", "400",
            "--icon-size", "100",
            "--icon", app.dist_app.name, "150", "180",
            "--app-drop-link", "450", "180",
            "--no-internet-enable",
            str(dmg_path),
            str(app.dist_app),
        ],
        check=True,
    )
    print(f"\nInstaller output: {dmg_path}")


def _build_inno(app: App):
    """Run Inno Setup to create the Windows installer."""
    iscc = shutil.which("iscc")
    if not iscc:
        local_appdata = os.environ.get("LOCALAPPDATA", "")
        for path in [
            r"C:\Program Files (x86)\Inno Setup 6\ISCC.exe",
            r"C:\Program Files\Inno Setup 6\ISCC.exe",
            os.path.join(local_appdata, r"Programs\Inno Setup 6\ISCC.exe"),
        ]:
            if Path(path).exists():
                iscc = path
                break

    if not iscc:
        print("\nInno Setup (ISCC.exe) not found. Skipping installer creation.")
        print("Install from: https://jrsoftware.org/isinfo.php")
        return

    print("\n" + "=" * 60)
    print("  Building installer with Inno Setup...")
    print("=" * 60)
    version = _read_version(app)
    subprocess.run([iscc, f"/DMyAppVersion={version}", f"/DMyAppMutex={_read_mutex_name(app)}", str(app.iss)],
                   check=True)
    output_dir = app.root / "installer_output"
    print(f"\nInstaller output: {output_dir}")


def main(app: App, argv=None):
    parser = argparse.ArgumentParser(description=f"Build {app.dist_name}")
    parser.add_argument("--installer", action="store_true",
                        help="Also build platform installer (Inno Setup / DMG)")
    parser.add_argument("--skip-download", action="store_true",
                        help="Skip downloading/updating external assets")
    parser.add_argument("--skip-build", action="store_true",
                        help="Skip PyInstaller build (assumes dist/ already exists)")
    parser.add_argument("--update-checksums", action="store_true",
                        help="Download assets and update checksums.json")
    parser.add_argument("--ffmpeg-only", action="store_true",
                        help="Download ffmpeg/ffprobe into build_assets/bin and exit")
    args = parser.parse_args(argv)

    if args.update_checksums:
        update_checksums(app)
        return

    if args.ffmpeg_only:
        app.bin_dir.mkdir(parents=True, exist_ok=True)
        _download_ffmpeg(app)
        return

    if not args.skip_download:
        download_assets(app)

    if not args.skip_build:
        print("\nVerifying checksums...")
        _verify_checksums(app)
        check_prerequisites(app)
        build_pyinstaller(app)

    if args.installer:
        build_installer(app)

    print("\nDone.")
