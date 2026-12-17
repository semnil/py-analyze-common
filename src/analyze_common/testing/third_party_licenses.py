"""The FFmpeg entry of THIRD_PARTY_LICENSES.txt states the license of the build each platform bundles and where the
source of the macOS build is, the libraries the macOS build links have entries of their own, the license texts the
notice names are the files in licenses/, and the spec and the installer ship them next to the notice. When the pin names
the release's NOTICES.txt, the libraries' entries point at the copy the macOS build bundles.

The consumer's tests/test_third_party_licenses.py runs these on its repository (analyze_common.testing)."""

import json
import re
from urllib.parse import urlsplit

from analyze_common import ffmpeg_release, testing

ROOT, _ = testing.app()
# The first two lines of each GNU license text licenses/ may hold.
HEADS = {
    "GPL-2.0.txt": ["GNU GENERAL PUBLIC LICENSE", "Version 2, June 1991"],
    "GPL-3.0.txt": ["GNU GENERAL PUBLIC LICENSE", "Version 3, 29 June 2007"],
    "LGPL-2.1.txt": ["GNU LESSER GENERAL PUBLIC LICENSE", "Version 2.1, February 1999"],
}
WINDOWS = ("GNU General Public License v3.0", "GPL-3.0-or-later", "GPL version 3", "GPL-3.0.txt")
# For the host each pin names: the license of the macOS build (name, SPDX id, how the text calls it, its file), the
# address the notice gives for the builds, and the libraries the build links besides FFmpeg (name, file of their
# license text). The notices of the releases that bundle the osxexperts.net builds name GPL 2 and no libraries.
MACOS_BUILDS = {
    urlsplit(ffmpeg_release.MACOS_BUILD_URL).hostname: (
        ("GNU Lesser General Public License v2.1", "LGPL-2.1-or-later", "LGPL version 2.1", "LGPL-2.1.txt"),
        ffmpeg_release.MACOS_BUILD_URL, (("libopus", "opus.txt"), ("dav1d", "dav1d.txt"))),
    ffmpeg_release.OSXEXPERTS_HOST: (
        ("GNU General Public License v2.0", "GPL-2.0-or-later", "GPL version 2", "GPL-2.0.txt"),
        f"https://{ffmpeg_release.OSXEXPERTS_HOST}/", ()),
}


def _notice() -> str:
    return (ROOT / "THIRD_PARTY_LICENSES.txt").read_text(encoding="utf-8")


def _entry(name: str) -> str:
    """The text of the notice's entry whose title line starts with ``name``, up to the next entry, with each run of
    white space as one space."""
    match = re.search(rf"^-{{70}}\n{re.escape(name)}[^\n]*\n-{{70}}\n(.*?)(?=^-{{70}}$|\Z)", _notice(), re.M | re.S)
    assert match is not None, f"THIRD_PARTY_LICENSES.txt has no entry {name}"
    return " ".join(match.group(1).split())


def _macos_build():
    pin = json.loads((ROOT / "build_assets" / "ffmpeg.json").read_text(encoding="utf-8"))
    macos = ffmpeg_release.validate_pin(pin, released=True)["macos_arm64"]
    (host,) = {urlsplit(macos[tool]["url"]).hostname for tool in ffmpeg_release.TOOLS}
    return MACOS_BUILDS[host]


def test_the_notice_states_the_license_of_each_platform():
    macos, macos_url, _ = _macos_build()
    entry = _entry("FFmpeg / FFprobe")
    for platform, (name, spdx, text, path) in (("Windows", WINDOWS), ("macOS", macos)):
        assert f"{platform}: {name} or later ({spdx})" in entry, platform
        assert re.search(rf"The {platform} build [^.]*{re.escape(text)} or later\. The full text of the "
                         rf"{re.escape(text)} is in licenses/{re.escape(path)} ", entry), platform
    assert re.search(rf"\bmacOS: {re.escape(macos_url)}(?: |$)", entry)


def test_the_notice_says_where_the_source_of_the_macos_build_is():
    _, macos_url, _ = _macos_build()
    if macos_url != ffmpeg_release.MACOS_BUILD_URL:
        return
    entry = _entry("FFmpeg / FFprobe")
    assert (f"The complete corresponding source of the macOS build is the source tarballs of the release of "
            f"{macos_url} it was taken from, together with the build scripts at that release's tag.") in entry
    assert "BUILD-INFO.txt" in entry and '"ffmpeg -version"' in entry


def test_each_library_of_the_macos_build_has_an_entry_with_its_license_text():
    _, _, libraries = _macos_build()
    for name, path in libraries:
        entry = _entry(f"{name} (in the macOS build of FFmpeg)")
        assert f"is in licenses/{path} next to this file" in entry, name
        text = (ROOT / "licenses" / path).read_text(encoding="utf-8")
        assert text.startswith("Copyright") and "Redistributions in binary form must reproduce" in text, name


def test_the_notices_of_the_macos_build_are_pointed_at_and_bundled():
    """When the pin names the release's NOTICES.txt (the copyright notices of the libopus and dav1d code in the
    binaries), each library's entry points at the copy the build downloads, and the spec bundles it on macOS."""
    pin = json.loads((ROOT / "build_assets" / "ffmpeg.json").read_text(encoding="utf-8"))
    if "notices" not in ffmpeg_release.validate_pin(pin, released=True)["macos_arm64"]:
        return
    _, _, libraries = _macos_build()
    for name, _ in libraries:
        entry = _entry(f"{name} (in the macOS build of FFmpeg)")
        assert f"{ffmpeg_release.MACOS_NOTICES} next to this file" in entry, name
    (spec,) = ROOT.glob("*.spec")
    assert f'(os.path.join(ROOT, "build_assets/bin/{ffmpeg_release.MACOS_NOTICES}"), ".")' in spec.read_text(
        encoding="utf-8")


def test_licenses_holds_the_texts_the_notice_names():
    named = set(re.findall(r"\blicenses/([A-Za-z0-9.-]+\.txt)\b", _notice()))
    assert sorted(path.name for path in (ROOT / "licenses").iterdir()) == sorted(named)
    for name in named & set(HEADS):
        head = (ROOT / "licenses" / name).read_text(encoding="utf-8").splitlines()[:2]
        assert [line.strip() for line in head] == HEADS[name], name


def test_the_bundle_puts_the_texts_next_to_the_notice():
    (spec,) = ROOT.glob("*.spec")
    text = spec.read_text(encoding="utf-8")
    assert '(os.path.join(ROOT, "THIRD_PARTY_LICENSES.txt"), "."),' in text
    assert '(os.path.join(ROOT, "licenses"), "licenses"),' in text
    collect = re.search(r'^coll = COLLECT\(.*?^\s+name="([^"]+)"', text, re.M | re.S).group(1)
    installer = (ROOT / "installer.iss").read_text(encoding="utf-8")
    assert re.search(rf'^Source: "dist\\{re.escape(collect)}\\\*";.*\brecursesubdirs\b', installer, re.M)
