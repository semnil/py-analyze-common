"""Pin the bundled ffmpeg / ffprobe and find newer builds (build.py and CI).

Each app keeps a pin file, ``build_assets/ffmpeg.json``::

    {
      "macos_arm64": {
        "series": "9.1",
        "ffmpeg": {"url": "https://github.com/semnil/ffmpeg-macos-build/releases/download/v9.1-1/ffmpeg.zip",
                   "sha256": "..."},
        "ffprobe": {"url": "https://github.com/semnil/ffmpeg-macos-build/releases/download/v9.1-1/ffprobe.zip",
                    "sha256": "..."},
        "notices": {"url": "https://github.com/semnil/ffmpeg-macos-build/releases/download/v9.1-1/NOTICES.txt",
                    "sha256": "..."}
      },
      "windows_x64": {"series": "9.0"}
    }

macOS bundles the Apple Silicon builds of a release of semnil/ffmpeg-macos-build
the pin names (tag ``v{FFmpeg version}-{build number}``), of the series
``macos_arm64.series``.  Each ``sha256`` is the digest of the binary inside the
zip: the builds are not reproducible, so the pin holds the digest of the
published binary (the release publishes the digest of each zip as
``{zip}.sha256``, which ``detect`` checks the download against).
``notices`` is the release's ``NOTICES.txt``, the copyright notices and
licences of the libopus and dav1d code in the binaries, with its own digest
(the release publishes ``NOTICES.txt.sha256``); the build bundles it as
``MACOS_NOTICES``.  It is optional: the releases before ``NOTICES.txt`` have
none, and ``detect`` adds it when the release has it.  A pin a
release tag holds may name the osxexperts.net builds the apps bundled before;
only ``released_pin()`` reads those.  Windows bundles the build of the series
``windows_x64.series`` in the floating ``latest`` release of BtbN/FFmpeg-Builds
(``ffmpeg-n{series}-latest-win64-gpl-{series}.zip``), which has no pinned
digest.  A pin of the earlier form, one top-level ``series`` for both OSes
(``{"series", "macos_arm64": {"ffmpeg", "ffprobe"}}``), is read as that series
on both; a pin is always written in the form above.

    python -m analyze_common.ffmpeg_release detect --pin PIN --version-file FILE \\
        --candidate OUT.json [--pyproject FILE] [--github-output FILE]

``detect`` compares the pin with the latest release of
semnil/ffmpeg-macos-build and BtbN's ``latest`` release (both through the
GitHub API).  macOS takes the builds of that latest release.  Windows takes
its series when BtbN's ``latest`` has it, and otherwise the newest series
``latest`` has from the pin's Windows series up to it.  When the macOS builds
differ from the pin, it downloads each zip, checks it against the digest the
release publishes and pins the digest of the binary inside; when the pin
changes, it writes the new pin to ``--candidate``.  It then decides whether
the app takes a patch release: when ``__version__`` equals the latest
``vX.Y.Z`` tag and either the pin changes now or the pin already differs from
the one that tag released (``released_pin()``: the pin file at the tag, or,
for a tag without it, the pin file as the first commit after the tag added
it).  With ``--pyproject``, the app's ``pyproject.toml``, it also takes one when
the ``yt-dlp==`` pin there differs from the one at that tag, whichever of the
two is newer.  When ``__version__`` has no ``v{version}`` tag, ``release_sha``
names the first-parent commit that set it (``pending_release()``), so a bump
that never got its tag can be released.  It prints ``pin_update``, ``bump``,
``series`` (macOS), ``windows_series``, ``version``, ``next_version``,
``yt_dlp_version`` and ``released_yt_dlp_version`` (the two yt-dlp pins, empty
without ``--pyproject``) and ``release_sha`` as ``key=value`` lines, and appends
them to ``--github-output`` when given.
It exits 3 when no address of a host it fetches from accepted the connection
(``network.ConnectError``), 1 on any other failure.
"""

import argparse
import hashlib
import io
import json
import os
import re
import subprocess
import sys
import time
import tomllib
import urllib.error
import urllib.request
import zipfile
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from pathlib import Path
from urllib.parse import urlsplit

from analyze_common import network

MACOS_BUILD_REPO = "semnil/ffmpeg-macos-build"
MACOS_BUILD_URL = f"https://github.com/{MACOS_BUILD_REPO}"
MACOS_LATEST_URL = f"https://api.github.com/repos/{MACOS_BUILD_REPO}/releases/latest"
OSXEXPERTS_HOST = "www.osxexperts.net"
# The release asset with the notices of the libraries in the macOS binaries, and the name the build gives its copy in
# build_assets/bin/ (the spec bundles it next to THIRD_PARTY_LICENSES.txt).
NOTICES_ASSET = "NOTICES.txt"
MACOS_NOTICES = "ffmpeg-NOTICES.txt"
BTBN_LATEST_URL = "https://api.github.com/repos/FFmpeg-Builds/FFmpeg-Builds/releases/tags/latest"
TOOLS = ("ffmpeg", "ffprobe")
WINDOWS_LICENSES = ("gpl",)

EXIT_UNREACHABLE = 3

_PAGE_TIMEOUT = 60
_DOWNLOAD_TIMEOUT = 300
_HTTP_DATE = re.compile(
    r"(?:(?:Mon|Tue|Wed|Thu|Fri|Sat|Sun), [0-9]{2} "
    r"(?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec) [0-9]{4} [0-9]{2}:[0-9]{2}:[0-9]{2} GMT"
    r"|(?:Monday|Tuesday|Wednesday|Thursday|Friday|Saturday|Sunday), [0-9]{2}-"
    r"(?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)-(?P<short_year>[0-9]{2}) "
    r"[0-9]{2}:[0-9]{2}:[0-9]{2} GMT"
    r"|(?:Mon|Tue|Wed|Thu|Fri|Sat|Sun) (?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec) "
    r"(?:[0-9]{2}| [0-9]) [0-9]{2}:[0-9]{2}:[0-9]{2} [0-9]{4})"
)
_SERIES = re.compile(r"[0-9]+\.[0-9]+")
_SHA256 = re.compile(r"[0-9a-f]{64}")
_BTBN_NAME = re.compile(r"ffmpeg-n([0-9]+\.[0-9]+)-latest-win64-[a-z]+-\1\.zip")
_RELEASE_TAG = re.compile(r"v([0-9]+)\.([0-9]+)\.([0-9]+)")
_RELEASE_VERSION = re.compile(r"([0-9]+)\.([0-9]+)\.([0-9]+)")
_VERSION_LINE = re.compile(r'^__version__\s*=\s*"([^"]*)"\s*$', re.MULTILINE)
_YT_DLP_PIN = re.compile(r"yt-dlp==([^\s;,]+)")

# A release tag of semnil/ffmpeg-macos-build: v<the FFmpeg version it builds>-<build number>, the build number being
# the digits its release workflow accepts.
_MACOS_TAG = re.compile(r"v(?P<version>[0-9]+\.[0-9]+(?:\.[0-9]+)?)-[0-9]+")
_MACOS_ZIP = re.compile(
    rf"/{re.escape(MACOS_BUILD_REPO)}/releases/download/(?P<tag>[^/]+)/(?P<tool>ffmpeg|ffprobe)\.zip"
)
# A sha256sum line: the digest, then the file name, optionally marked binary with "*".
_ZIP_DIGEST = re.compile(r"(?P<digest>[0-9a-fA-F]{64})[ \t]+\*?(?P<name>[^\s/]+)[ \t]*\r?\n?")


class FfmpegReleaseError(Exception):
    """The page, the pin or a download is not what this module expects."""


def _macos_zip(tag: str, tool: str) -> str:
    """The URL of ``tool``'s zip in the semnil/ffmpeg-macos-build release ``tag``."""
    return _macos_asset(tag, f"{tool}.zip")


def _macos_asset(tag: str, name: str) -> str:
    """The URL of the asset ``name`` of the semnil/ffmpeg-macos-build release ``tag``."""
    return f"{MACOS_BUILD_URL}/releases/download/{tag}/{name}"


def _macos_series(url: str, tool: str, released: bool) -> str | None:
    """The series of the semnil/ffmpeg-macos-build release whose ``tool`` zip ``url`` is, or None for the
    osxexperts.net zip a released pin (``released``) may name; FfmpegReleaseError for anything else."""
    parts = urlsplit(url)
    if parts.scheme == "https" and parts.netloc == "github.com" and not (parts.query or parts.fragment):
        match = _MACOS_ZIP.fullmatch(parts.path)
        tag = _MACOS_TAG.fullmatch(match["tag"]) if match is not None and match["tool"] == tool else None
        if tag is not None:
            return ".".join(tag["version"].split(".")[:2])
    if released and parts.scheme == "https" and parts.hostname == OSXEXPERTS_HOST and parts.path.endswith(".zip"):
        return None
    raise FfmpegReleaseError(f"{url} is not the {tool}.zip of a {MACOS_BUILD_REPO} release")


def _validate_series(value, where: str) -> str:
    if not isinstance(value, str) or not _SERIES.fullmatch(value):
        raise FfmpegReleaseError(f"the pin's {where} is not a MAJOR.MINOR series")
    return value


def _validate_macos(macos, released: bool = False) -> dict:
    keys = ("series", *TOOLS)
    if not isinstance(macos, dict) or not set(keys) <= set(macos) or not set(macos) <= {*keys, "notices"}:
        raise FfmpegReleaseError(f"the pin's \"macos_arm64\" needs exactly {', '.join(keys)}, and may have notices")
    series = set()
    _validate_series(macos["series"], "macos_arm64.series")
    for tool in TOOLS:
        entry = macos[tool]
        if not isinstance(entry, dict) or set(entry) != {"url", "sha256"}:
            raise FfmpegReleaseError(f"the pin's macos_arm64.{tool} needs exactly \"url\" and \"sha256\"")
        if not isinstance(entry["url"], str):
            raise FfmpegReleaseError(f"the pin's macos_arm64.{tool}.url is not a string")
        series.add(_macos_series(entry["url"], tool, released))
        if not isinstance(entry["sha256"], str) or not _SHA256.fullmatch(entry["sha256"]):
            raise FfmpegReleaseError(f"the pin's macos_arm64.{tool}.sha256 is not 64 lowercase hex digits")
    tags = {urlsplit(macos[tool]["url"]).path.rsplit("/", 2)[-2] for tool in TOOLS}
    if series != {None} and (len(tags) != 1 or series != {macos["series"]}):
        raise FfmpegReleaseError(f"the pin's macos_arm64 needs ffmpeg and ffprobe of one {MACOS_BUILD_REPO} release "
                                 f"of the series {macos['series']}")
    if "notices" in macos:
        notices = macos["notices"]
        if not isinstance(notices, dict) or set(notices) != {"url", "sha256"}:
            raise FfmpegReleaseError("the pin's macos_arm64.notices needs exactly \"url\" and \"sha256\"")
        if series == {None} or notices["url"] != _macos_asset(tags.pop(), NOTICES_ASSET):
            raise FfmpegReleaseError(f"the pin's macos_arm64.notices.url is not the {NOTICES_ASSET} of the release of "
                                     f"its ffmpeg and ffprobe")
        if not isinstance(notices["sha256"], str) or not _SHA256.fullmatch(notices["sha256"]):
            raise FfmpegReleaseError("the pin's macos_arm64.notices.sha256 is not 64 lowercase hex digits")
    return macos


def validate_pin(pin, released: bool = False) -> dict:
    """``pin`` in the current form (a pin of the earlier form converted), or FfmpegReleaseError naming what is
    malformed.  The macOS URLs name the zips of one semnil/ffmpeg-macos-build release; with ``released``, the pin of
    a release tag, they may also name the osxexperts.net zips the apps bundled before."""
    if not isinstance(pin, dict):
        raise FfmpegReleaseError("the pin is not a JSON object")
    if "series" in pin:
        if set(pin) != {"series", "macos_arm64"}:
            raise FfmpegReleaseError("a pin with a top-level \"series\" needs exactly \"series\" and \"macos_arm64\"")
        series = _validate_series(pin["series"], "series")
        macos = pin["macos_arm64"]
        if not isinstance(macos, dict) or set(macos) != set(TOOLS):
            raise FfmpegReleaseError(f"the pin's \"macos_arm64\" needs exactly {', '.join(TOOLS)}")
        pin = {"macos_arm64": {"series": series, **macos}, "windows_x64": {"series": series}}
    if set(pin) != {"macos_arm64", "windows_x64"}:
        raise FfmpegReleaseError("the pin needs exactly \"macos_arm64\" and \"windows_x64\"")
    _validate_macos(pin["macos_arm64"], released)
    windows = pin["windows_x64"]
    if not isinstance(windows, dict) or set(windows) != {"series"}:
        raise FfmpegReleaseError("the pin's \"windows_x64\" needs exactly \"series\"")
    _validate_series(windows["series"], "windows_x64.series")
    return pin


def load_pin(path, released: bool = False) -> dict:
    """The pin file ``path``, validated as ``validate_pin(pin, released)`` does."""
    try:
        pin = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError) as e:
        raise FfmpegReleaseError(f"cannot read the pin {path}: {e}") from e
    return validate_pin(pin, released)


def dump_pin(pin: dict) -> str:
    return json.dumps(validate_pin(pin), indent=2) + "\n"


def parse_macos_release(release) -> dict:
    """The builds the semnil/ffmpeg-macos-build release ``release`` (the GitHub API's release object) offers:
    ``{"series", "ffmpeg": url, "ffprobe": url}``, with ``"notices": url`` when the release has NOTICES.txt."""
    if not isinstance(release, dict):
        raise FfmpegReleaseError(f"the {MACOS_BUILD_REPO} release is not a JSON object")
    tag = release.get("tag_name")
    match = _MACOS_TAG.fullmatch(tag) if isinstance(tag, str) else None
    if match is None:
        raise FfmpegReleaseError(f"the {MACOS_BUILD_REPO} release tag {tag!r} is not v<FFmpeg version>-<build number>")
    if release.get("draft") is not False or release.get("prerelease") is not False:
        raise FfmpegReleaseError(f"the {MACOS_BUILD_REPO} release {tag} is a draft or a prerelease")
    assets = release.get("assets")
    assets = assets if isinstance(assets, list) else []
    offered = {"series": ".".join(match["version"].split(".")[:2])}
    for tool in TOOLS:
        urls = [asset.get("browser_download_url") for asset in assets
                if isinstance(asset, dict) and asset.get("name") == f"{tool}.zip"]
        url = _macos_zip(tag, tool)
        if urls != [url]:
            raise FfmpegReleaseError(f"the {MACOS_BUILD_REPO} release {tag} has no {tool}.zip at {url}")
        offered[tool] = url
    urls = [asset.get("browser_download_url") for asset in assets
            if isinstance(asset, dict) and asset.get("name") == NOTICES_ASSET]
    if urls:
        url = _macos_asset(tag, NOTICES_ASSET)
        if urls != [url]:
            raise FfmpegReleaseError(f"the {MACOS_BUILD_REPO} release {tag} has no {NOTICES_ASSET} at {url}")
        offered["notices"] = url
    return offered


def _btbn_build(release: dict, series: str) -> dict | None:
    urls = {asset.get("name"): asset.get("browser_download_url") for asset in release.get("assets", [])}
    for license_name in WINDOWS_LICENSES:
        name = f"ffmpeg-n{series}-latest-win64-{license_name}-{series}.zip"
        if urls.get(name):
            return {"name": name, "url": urls[name]}
    return None


def _no_btbn_build(what: str) -> FfmpegReleaseError:
    return FfmpegReleaseError(f"BtbN/FFmpeg-Builds latest has no win64 {'/'.join(WINDOWS_LICENSES)} build of {what}")


def _series_key(series: str) -> tuple[int, int]:
    major, minor = series.split(".")
    return int(major), int(minor)


def btbn_asset(release: dict, series: str) -> dict:
    """The win64 gpl build of ``series`` in BtbN's ``latest`` release: ``{"name", "url"}``."""
    asset = _btbn_build(release, series)
    if asset is None:
        raise _no_btbn_build(f"the {series} series")
    return asset


def windows_series(release: dict, target: str, current: str) -> str:
    """The series Windows bundles: ``target`` when BtbN's ``latest`` release has its win64 gpl build, otherwise the
    newest series it has a win64 gpl build of from ``current`` up to ``target``; FfmpegReleaseError when it has none."""
    if _btbn_build(release, target) is not None:
        return target
    low, high = sorted((current, target), key=_series_key)
    offered = {match.group(1) for asset in release.get("assets", [])
               if (match := _BTBN_NAME.fullmatch(str(asset.get("name"))))}
    between = [series for series in offered if _series_key(low) <= _series_key(series) <= _series_key(high)
               and _btbn_build(release, series) is not None]
    if between:
        return max(between, key=_series_key)
    if current == target:
        raise _no_btbn_build(f"the {target} series")
    raise _no_btbn_build(f"the {target} series, nor of a series from {low} to {high}")


def _retry_after(value: str, timeout: int) -> float | None:
    """Read a Retry-After delay only when it fits within the fetch timeout."""
    try:
        value = value.strip(" \t")
        if re.fullmatch(r"[0-9]+", value):
            delay = int(value)
        else:
            match = _HTTP_DATE.fullmatch(value)
            if match is None:
                return None
            date = parsedate_to_datetime(value).replace(tzinfo=timezone.utc)
            now = time.time()
            if match["short_year"] is not None:
                current = datetime.fromtimestamp(now, timezone.utc)
                upper_year = current.year + 50
                year = upper_year - (upper_year - int(match["short_year"])) % 100
                date = date.replace(year=year)
                if (date.year, date.month, date.day, date.hour, date.minute, date.second) > (
                        upper_year, current.month, current.day, current.hour, current.minute, current.second):
                    date = date.replace(year=year - 100)
            delay = max(0, date.timestamp() - now)
        return delay if delay <= timeout else None
    except (ValueError, TypeError, OverflowError):
        return None


def _read(url: str, timeout: int, token: str | None = None) -> bytes:
    request = urllib.request.Request(url, headers={"User-Agent": "analyze-common"})
    if token:
        # Not carried to the host of a redirect, which urllib does with a header added by add_header().
        request.add_unredirected_header("Authorization", f"Bearer {token}")
        request.add_header("Accept", "application/vnd.github+json")
    for attempt in range(2):
        try:
            with network.urlopen(request, timeout) as response:
                return response.read()
        except urllib.error.HTTPError as e:
            retry_values = [value for name, value in e.headers.items() if name.lower() == "retry-after"]
            retry_after = ", ".join(retry_values)
            detail = f"{e.url}: HTTP {e.code} {e.reason} (Retry-After: {retry_after!r})"
            e.close()
            delay = (_retry_after(retry_after, timeout)
                     if e.code == 429 and attempt == 0 and len(retry_values) == 1 else None)
            if delay is None:
                raise FfmpegReleaseError(detail) from e
            print(f"{detail}; retrying once after {delay:g} seconds", file=sys.stderr)
            time.sleep(delay)


def fetch_macos_release(token: str | None = None, url: str = MACOS_LATEST_URL) -> dict:
    return json.loads(_read(url, _PAGE_TIMEOUT, token))


def fetch_btbn_latest(token: str | None = None, url: str = BTBN_LATEST_URL) -> dict:
    return json.loads(_read(url, _PAGE_TIMEOUT, token))


def extract_binary(data: bytes, tool: str) -> bytes:
    """The one file named ``tool`` in the zip ``data``."""
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        members = [name for name in archive.namelist() if not name.endswith("/") and Path(name).name == tool]
        if len(members) != 1:
            raise FfmpegReleaseError(f"the zip holds {len(members)} files named {tool}, not 1")
        return archive.read(members[0])


def fetch_macos_binary(entry: dict, tool: str) -> bytes:
    """Download ``entry["url"]`` and return ``tool`` from it, checked against ``entry["sha256"]``."""
    binary = extract_binary(_read(entry["url"], _DOWNLOAD_TIMEOUT), tool)
    actual = hashlib.sha256(binary).hexdigest()
    if actual != entry["sha256"]:
        raise FfmpegReleaseError(f"{tool} from {entry['url']}: SHA256 {actual}, expected {entry['sha256']}")
    return binary


def fetch_zip_digest(url: str, tool: str) -> str:
    """The SHA256 the release publishes for the zip ``url``, from ``url + ".sha256"``."""
    return fetch_published_digest(url, f"{tool}.zip")


def fetch_published_digest(url: str, name: str) -> str:
    """The SHA256 the release publishes for its asset ``name`` at ``url``, from ``url + ".sha256"``."""
    text = _read(url + ".sha256", _PAGE_TIMEOUT).decode("utf-8", "replace")
    match = _ZIP_DIGEST.fullmatch(text)
    if match is None or match["name"] != name:
        raise FfmpegReleaseError(f"{url}.sha256 is not one SHA256 line for {name}: {text[:200]!r}")
    return match["digest"].lower()


def fetch_macos_notices(url: str) -> dict:
    """The pin entry of the release's NOTICES.txt ``url``: ``{"url", "sha256"}``, after the file is checked against
    the digest the release publishes for it."""
    expected = fetch_published_digest(url, NOTICES_ASSET)
    actual = hashlib.sha256(_read(url, _DOWNLOAD_TIMEOUT)).hexdigest()
    if actual != expected:
        raise FfmpegReleaseError(f"{url}: SHA256 {actual}, published {expected}")
    return {"url": url, "sha256": expected}


def fetch_macos_notices_text(entry: dict) -> bytes:
    """Download ``entry["url"]``, checked against ``entry["sha256"]``."""
    data = _read(entry["url"], _DOWNLOAD_TIMEOUT)
    actual = hashlib.sha256(data).hexdigest()
    if actual != entry["sha256"]:
        raise FfmpegReleaseError(f"{entry['url']}: SHA256 {actual}, expected {entry['sha256']}")
    return data


def fetch_macos_build(url: str, tool: str) -> dict:
    """The pin entry of the zip ``url``: ``{"url", "sha256"}`` with the digest of ``tool`` inside it, after the zip
    is checked against the digest the release publishes for it.  The download sends no token: the zip redirects to
    another host."""
    expected = fetch_zip_digest(url, tool)
    data = _read(url, _DOWNLOAD_TIMEOUT)
    actual = hashlib.sha256(data).hexdigest()
    if actual != expected:
        raise FfmpegReleaseError(f"{url}: SHA256 {actual}, published {expected}")
    return {"url": url, "sha256": hashlib.sha256(extract_binary(data, tool)).hexdigest()}


def read_version(path) -> str:
    match = _VERSION_LINE.search(Path(path).read_text(encoding="utf-8"))
    if match is None:
        raise FfmpegReleaseError(f"no __version__ line in {path}")
    return match.group(1)


def next_patch(version: str) -> str:
    match = _RELEASE_VERSION.fullmatch(version)
    if match is None:
        raise FfmpegReleaseError(f"{version} is not MAJOR.MINOR.PATCH")
    major, minor, patch = (int(part) for part in match.groups())
    return f"{major}.{minor}.{patch + 1}"


def _git(repo, *args) -> str:
    env = dict(os.environ, LC_ALL="C", LANG="C")
    result = subprocess.run(["git", "-C", str(repo), *args], capture_output=True, text=True, env=env)
    if result.returncode != 0:
        raise FfmpegReleaseError(f"git {' '.join(args)} failed (exit {result.returncode}): {result.stderr.strip()}")
    return result.stdout


def latest_release_tag(repo) -> str | None:
    """The highest ``vX.Y.Z`` tag reachable from HEAD."""
    tags = [tag for tag in _git(repo, "tag", "--list", "v*", "--merged", "HEAD").split()
            if _RELEASE_TAG.fullmatch(tag)]
    if not tags:
        return None
    return max(tags, key=lambda tag: tuple(int(part) for part in _RELEASE_TAG.fullmatch(tag).groups()))


def _repo_path(repo, path) -> tuple[Path, str]:
    """The repository's top directory and ``path`` relative to it."""
    top = Path(_git(repo, "rev-parse", "--show-toplevel").strip())
    return top, Path(path).resolve().relative_to(top.resolve()).as_posix()


def pin_at(repo, ref: str, path) -> dict | None:
    """The pin file at ``ref``, or None when ``ref`` has no such file."""
    top, relative = _repo_path(repo, path)
    if not _git(top, "ls-tree", "--name-only", ref, "--", relative).strip():
        return None
    try:
        return validate_pin(json.loads(_git(top, "show", f"{ref}:{relative}")), released=True)
    except ValueError as e:
        raise FfmpegReleaseError(f"the pin at {ref} is not JSON: {e}") from e


def released_pin(repo, tag: str, path) -> dict | None:
    """The pin ``tag`` released: the pin file at the tag, or, when the tag has none, the pin file as the
    first commit after the tag added it.  None when neither exists."""
    pin = pin_at(repo, tag, path)
    if pin is not None:
        return pin
    top, relative = _repo_path(repo, path)
    added = _git(top, "log", "--diff-filter=A", "--format=%H", f"{tag}..HEAD", "--", relative).split()
    return pin_at(repo, added[-1], path) if added else None


def yt_dlp_pin(text: str, where: str) -> str:
    """The version in the one ``yt-dlp==<version>`` of ``project.dependencies`` in the pyproject.toml ``text``, or
    FfmpegReleaseError naming ``where`` the text is from."""
    try:
        dependencies = tomllib.loads(text)["project"]["dependencies"]
    except (ValueError, KeyError) as e:
        raise FfmpegReleaseError(f"cannot read project.dependencies of {where}: {e!r}") from e
    versions = [match.group(1) for match in map(_YT_DLP_PIN.fullmatch, dependencies) if match]
    if len(versions) != 1:
        raise FfmpegReleaseError(f"{where} has {len(versions)} yt-dlp==<version> dependencies, not 1")
    return versions[0]


def released_yt_dlp_pin(repo, tag: str, pyproject) -> str:
    """The yt-dlp version the ``pyproject`` file pins at ``tag``."""
    top, relative = _repo_path(repo, pyproject)
    return yt_dlp_pin(_git(top, "show", f"{tag}:{relative}"), f"{relative} at {tag}")


def _version_at(top: Path, ref: str, relative: str) -> str | None:
    if not _git(top, "ls-tree", "--name-only", ref, "--", relative).strip():
        return None
    match = _VERSION_LINE.search(_git(top, "show", f"{ref}:{relative}"))
    return match.group(1) if match else None


def pending_release(repo, version_file, version: str) -> str:
    """The first-parent commit of HEAD that set ``__version__`` to ``version``, when ``version`` is
    MAJOR.MINOR.PATCH and there is no ``v{version}`` tag; "" otherwise."""
    if not _RELEASE_VERSION.fullmatch(version):
        return ""
    top, relative = _repo_path(repo, version_file)
    if _git(top, "tag", "--list", f"v{version}").strip():
        return ""
    commits = _git(top, "rev-list", "--first-parent", "HEAD").split()
    for commit, parent in zip(commits, commits[1:]):
        if _version_at(top, parent, relative) != version:
            return commit
    return ""


def plan(pin: dict, offer: dict, version: str, released_tag: str | None, released_pin: dict | None,
         yt_dlp: str = "", released_yt_dlp: str = "") -> dict:
    """What ``detect`` reports for the pin, the page's offer, the yt-dlp pin and the latest release."""
    pin_update = offer != pin
    released = released_tag is not None and released_tag == f"v{version}"
    bump = released and (pin_update or (released_pin is not None and released_pin != pin)
                         or released_yt_dlp != yt_dlp)
    return {
        "pin_update": "true" if pin_update else "false",
        "bump": "true" if bump else "false",
        "series": offer["macos_arm64"]["series"],
        "windows_series": offer["windows_x64"]["series"],
        "version": version,
        "next_version": next_patch(version) if bump else "",
        "yt_dlp_version": yt_dlp,
        "released_yt_dlp_version": released_yt_dlp,
    }


def detect(pin_path, version_file, candidate_path, *, pyproject=None, token=None,
           fetch_macos=None, fetch_btbn=None, fetch_build=None, fetch_notices=None) -> dict:
    fetch_macos = fetch_macos or fetch_macos_release
    fetch_btbn = fetch_btbn or fetch_btbn_latest
    fetch_build = fetch_build or fetch_macos_build
    fetch_notices = fetch_notices or fetch_macos_notices
    pin = load_pin(pin_path)
    version = read_version(version_file)
    yt_dlp = yt_dlp_pin(Path(pyproject).read_text(encoding="utf-8"), str(pyproject)) if pyproject else ""
    offered = parse_macos_release(fetch_macos(token))
    series = offered["series"]
    release = fetch_btbn(token)
    windows = windows_series(release, series, pin["windows_x64"]["series"])
    if windows != series:
        print(f"BtbN/FFmpeg-Builds latest has no win64 {'/'.join(WINDOWS_LICENSES)} build of the "
              f"{series} series; Windows bundles {windows}", file=sys.stderr)
    repo = Path(pin_path).resolve().parent
    released_tag = latest_release_tag(repo)
    baseline = released_pin(repo, released_tag, pin_path) if released_tag else None
    released_yt_dlp = released_yt_dlp_pin(repo, released_tag, pyproject) if pyproject and released_tag else ""
    macos = pin["macos_arm64"]
    if (macos["series"] != series or any(macos[tool]["url"] != offered[tool] for tool in TOOLS)
            or macos.get("notices", {}).get("url") != offered.get("notices")):
        macos = {"series": series}
        for tool in TOOLS:
            macos[tool] = fetch_build(offered[tool], tool)
            print(f"{offered[tool]}: the zip matches its published SHA256", file=sys.stderr)
        if "notices" in offered:
            macos["notices"] = fetch_notices(offered["notices"])
            print(f"{offered['notices']}: the file matches its published SHA256", file=sys.stderr)
    offer = {"macos_arm64": macos, "windows_x64": {"series": windows}}
    result = plan(pin, offer, version, released_tag, baseline, yt_dlp, released_yt_dlp)
    result["release_sha"] = pending_release(repo, version_file, version)
    if result["pin_update"] == "true":
        print(f"BtbN/FFmpeg-Builds latest: {btbn_asset(release, windows)['name']}", file=sys.stderr)
        Path(candidate_path).write_text(dump_pin(offer), encoding="utf-8")
    return result


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(prog="python -m analyze_common.ffmpeg_release")
    commands = parser.add_subparsers(dest="command", required=True)
    detect_parser = commands.add_parser("detect", help="compare the pin with semnil/ffmpeg-macos-build and BtbN")
    detect_parser.add_argument("--pin", required=True, type=Path)
    detect_parser.add_argument("--version-file", required=True, type=Path)
    detect_parser.add_argument("--candidate", required=True, type=Path)
    detect_parser.add_argument("--pyproject", type=Path)
    detect_parser.add_argument("--github-output", type=Path)
    args = parser.parse_args(argv)
    try:
        token = os.environ.get("GITHUB_TOKEN") or os.environ.get("GH_TOKEN")
        result = detect(args.pin, args.version_file, args.candidate, pyproject=args.pyproject, token=token)
    except (FfmpegReleaseError, OSError) as e:
        print(f"error: {e}", file=sys.stderr)
        if isinstance(e, network.ConnectError) or isinstance(getattr(e, "reason", None), network.ConnectError):
            return EXIT_UNREACHABLE
        return 1
    lines = "".join(f"{key}={value}\n" for key, value in result.items())
    sys.stdout.write(lines)
    if args.github_output:
        with open(args.github_output, "a", encoding="utf-8") as out:
            out.write(lines)
    return 0


if __name__ == "__main__":
    sys.exit(main())
