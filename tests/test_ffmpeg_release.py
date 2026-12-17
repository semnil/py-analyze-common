"""Tests for analyze_common.ffmpeg_release (pin file, semnil/ffmpeg-macos-build release, BtbN, detect)."""

import hashlib
import http.client
import io
import json
import os
import re
import subprocess
import urllib.error
import zipfile
from email.utils import formatdate

import pytest

from analyze_common import ffmpeg_release as fr

DIGEST_FFMPEG = "591260c945d0eef150e3bf82b0ef988bd36a9cecc18ff05d6679617159f0a95e"
DIGEST_FFPROBE = "e11c17e8200b3ee4c4c186d245e2b4053f01d56957336c1817fca0b997469106"
DIGESTS = {"ffmpeg": DIGEST_FFMPEG, "ffprobe": DIGEST_FFPROBE}
REPO_URL = "https://github.com/semnil/ffmpeg-macos-build"


def _url(tool, version, n=1):
    return f"{REPO_URL}/releases/download/v{version}-{n}/{tool}.zip"


def _asset(tag, name):
    return {"name": name, "browser_download_url": f"{REPO_URL}/releases/download/{tag}/{name}"}


def _release(version="9.0", n=1, tools=("ffmpeg", "ffprobe")):
    """The release object the GitHub API returns for the release v{version}-{n}, with the assets the release holds."""
    tag = f"v{version}-{n}"
    names = [f"{tool}.{kind}" for tool in tools for kind in ("zip", "zip.sha256")]
    names += ["BUILD-INFO.txt", f"ffmpeg-{version}.tar.xz", "opus-1.6.1.tar.gz", "dav1d-1.5.5.tar.xz"]
    return {"tag_name": tag, "name": tag, "draft": False, "prerelease": False,
            "assets": [_asset(tag, name) for name in names]}


def _offered(version="9.0", n=1):
    series = ".".join(version.split(".")[:2])
    return {"series": series, "ffmpeg": _url("ffmpeg", version, n), "ffprobe": _url("ffprobe", version, n)}


def _macos(series="8.1", version=None, ffmpeg="a" * 64, ffprobe="b" * 64, n=1):
    version = version or series
    return {
        "series": series,
        "ffmpeg": {"url": _url("ffmpeg", version, n), "sha256": ffmpeg},
        "ffprobe": {"url": _url("ffprobe", version, n), "sha256": ffprobe},
    }


def _pin(series="8.1", version=None, ffmpeg="a" * 64, ffprobe="b" * 64, windows=None, n=1):
    return {"macos_arm64": _macos(series, version, ffmpeg, ffprobe, n), "windows_x64": {"series": windows or series}}


def _earlier_pin(series="8.1", version=None, ffmpeg="a" * 64, ffprobe="b" * 64):
    macos = _macos(series, version, ffmpeg, ffprobe)
    del macos["series"]
    return {"series": series, "macos_arm64": macos}


def _osxexperts_pin(series="8.1", stem="81", windows=None):
    """A pin of the osxexperts.net builds, as release tags before semnil/ffmpeg-macos-build hold."""
    return {
        "macos_arm64": {
            "series": series,
            "ffmpeg": {"url": f"https://www.osxexperts.net/ffmpeg{stem}arm.zip", "sha256": "c" * 64},
            "ffprobe": {"url": f"https://www.osxexperts.net/ffprobe{stem}arm.zip", "sha256": "d" * 64},
        },
        "windows_x64": {"series": windows or series},
    }


OFFER_90 = _pin("9.0", "9.0", DIGEST_FFMPEG, DIGEST_FFPROBE)


class TestParseMacosRelease:
    def test_reads_the_zips_of_ffmpeg_and_ffprobe(self):
        assert fr.parse_macos_release(_release()) == _offered()

    def test_reads_a_patch_release_as_its_major_minor_series(self):
        assert fr.parse_macos_release(_release("9.0.2", 3)) == _offered("9.0.2", 3)

    @pytest.mark.parametrize("n", [0, 2, "02", 10])
    def test_takes_every_build_number_the_release_workflow_accepts(self, n):
        assert fr.parse_macos_release(_release(n=n)) == _offered(n=n)
        pin = _pin("9.0", n=n)
        assert fr.validate_pin(pin) == pin

    @pytest.mark.parametrize("tag", [None, 91, "latest", "9.0-1", "v9-1", "v9.0", "v9.0-", "v9.0-1a", "v9.0.2.1-1",
                                     "v9.0-1-rc1"])
    def test_a_tag_that_is_not_a_version_and_a_build_number_fails(self, tag):
        release = _release()
        release["tag_name"] = tag
        with pytest.raises(fr.FfmpegReleaseError, match="is not v<FFmpeg version>-<build number>"):
            fr.parse_macos_release(release)

    @pytest.mark.parametrize("field", ["draft", "prerelease"])
    def test_a_draft_or_a_prerelease_fails(self, field):
        release = _release()
        release[field] = True
        with pytest.raises(fr.FfmpegReleaseError, match="v9.0-1 is a draft or a prerelease"):
            fr.parse_macos_release(release)

    def test_a_release_without_the_flags_fails(self):
        release = _release()
        del release["draft"]
        with pytest.raises(fr.FfmpegReleaseError, match="is a draft or a prerelease"):
            fr.parse_macos_release(release)

    def test_missing_tool_fails(self):
        with pytest.raises(fr.FfmpegReleaseError, match=f"has no ffprobe.zip at {_url('ffprobe', '9.0')}"):
            fr.parse_macos_release(_release(tools=("ffmpeg",)))

    @pytest.mark.parametrize("url", [
        "https://github.com/someone/ffmpeg-macos-build/releases/download/v9.0-1/ffmpeg.zip",
        "http://github.com/semnil/ffmpeg-macos-build/releases/download/v9.0-1/ffmpeg.zip",
        _url("ffmpeg", "9.0", 2),
        _url("ffmpeg", "9.0") + "?mirror=1",
        None,
    ])
    def test_a_zip_somewhere_else_fails(self, url):
        release = _release()
        release["assets"][0]["browser_download_url"] = url
        with pytest.raises(fr.FfmpegReleaseError, match="v9.0-1 has no ffmpeg.zip at"):
            fr.parse_macos_release(release)

    def test_two_zips_of_one_tool_fail(self):
        release = _release()
        release["assets"].append(_asset("v9.0-1", "ffmpeg.zip"))
        with pytest.raises(fr.FfmpegReleaseError, match="has no ffmpeg.zip at"):
            fr.parse_macos_release(release)

    @pytest.mark.parametrize("assets", [None, {}, ["ffmpeg.zip"]])
    def test_malformed_assets_fail(self, assets):
        release = _release()
        release["assets"] = assets
        with pytest.raises(fr.FfmpegReleaseError, match="has no ffmpeg.zip at"):
            fr.parse_macos_release(release)

    def test_non_object_release_fails(self):
        with pytest.raises(fr.FfmpegReleaseError, match="release is not a JSON object"):
            fr.parse_macos_release([_release()])


class TestPin:
    def test_round_trip(self, tmp_path):
        path = tmp_path / "ffmpeg.json"
        path.write_text(fr.dump_pin(OFFER_90), encoding="utf-8")
        assert fr.load_pin(path) == OFFER_90

    @pytest.mark.parametrize("mutate, message", [
        (lambda p: p["macos_arm64"].update(series="9"), "macos_arm64.series is not a MAJOR.MINOR"),
        (lambda p: p["windows_x64"].update(series="9.0.1"), "windows_x64.series is not a MAJOR.MINOR"),
        (lambda p: p["macos_arm64"].pop("series"), "exactly series, ffmpeg, ffprobe"),
        (lambda p: p["macos_arm64"].pop("ffprobe"), "exactly series, ffmpeg, ffprobe"),
        (lambda p: p["macos_arm64"]["ffmpeg"].update(sha256="A" * 64), "64 lowercase hex"),
        (lambda p: p["macos_arm64"]["ffmpeg"].update(url="https://example.com/ffmpeg.zip"),
         "is not the ffmpeg.zip of a semnil/ffmpeg-macos-build release"),
        (lambda p: p["macos_arm64"]["ffmpeg"].update(url=_url("ffprobe", "9.0")), "is not the ffmpeg.zip"),
        (lambda p: p["macos_arm64"]["ffmpeg"].update(url=f"{REPO_URL}/releases/download/latest/ffmpeg.zip"),
         "is not the ffmpeg.zip"),
        (lambda p: p["macos_arm64"]["ffmpeg"].update(url=_url("ffmpeg", "9.0").replace("https:", "http:")),
         "is not the ffmpeg.zip"),
        (lambda p: p["macos_arm64"]["ffmpeg"].update(url=_url("ffmpeg", "9.0") + "#x"), "is not the ffmpeg.zip"),
        (lambda p: p["macos_arm64"]["ffmpeg"].update(url=_url("ffmpeg", "9.0").replace("github.com", "github.com:443")),
         "is not the ffmpeg.zip"),
        (lambda p: p["macos_arm64"]["ffmpeg"].update(url="https://www.osxexperts.net/ffmpeg9arm.zip"),
         "is not the ffmpeg.zip"),
        (lambda p: p["macos_arm64"]["ffmpeg"].update(url=_url("ffmpeg", "9.0", 2)),
         "needs ffmpeg and ffprobe of one semnil/ffmpeg-macos-build release of the series 9.0"),
        (lambda p: p["macos_arm64"].update(series="9.1"), "release of the series 9.1"),
        (lambda p: p["macos_arm64"]["ffmpeg"].update(extra=1), "exactly \"url\" and \"sha256\""),
        (lambda p: p.pop("windows_x64"), "exactly \"macos_arm64\" and \"windows_x64\""),
        (lambda p: p["windows_x64"].update(arch="arm64"), "\"windows_x64\" needs exactly \"series\""),
        (lambda p: p.update(series="9.0"), "top-level \"series\" needs exactly"),
    ])
    def test_malformed_pin_fails(self, mutate, message):
        pin = json.loads(json.dumps(OFFER_90))
        mutate(pin)
        with pytest.raises(fr.FfmpegReleaseError, match=message):
            fr.validate_pin(pin)

    def test_a_released_pin_may_name_the_osxexperts_builds(self, tmp_path):
        assert fr.validate_pin(_osxexperts_pin(), released=True) == _osxexperts_pin()
        path = tmp_path / "ffmpeg.json"
        path.write_text(json.dumps(_osxexperts_pin()), encoding="utf-8")
        with pytest.raises(fr.FfmpegReleaseError, match="osxexperts.net/ffmpeg81arm.zip is not the ffmpeg.zip"):
            fr.load_pin(path)

    @pytest.mark.parametrize("url", ["http://www.osxexperts.net/ffmpeg9arm.zip",
                                     "https://www.osxexperts.net/ffmpeg9arm.dmg"])
    def test_a_released_pin_needs_an_https_osxexperts_zip(self, url):
        pin = _osxexperts_pin()
        pin["macos_arm64"]["ffmpeg"]["url"] = url
        with pytest.raises(fr.FfmpegReleaseError, match="is not the ffmpeg.zip"):
            fr.validate_pin(pin, released=True)

    def test_a_released_pin_does_not_mix_the_osxexperts_builds_with_a_release(self):
        pin = _osxexperts_pin("9.0", "9")
        pin["macos_arm64"]["ffmpeg"]["url"] = _url("ffmpeg", "9.0")
        with pytest.raises(fr.FfmpegReleaseError, match="needs ffmpeg and ffprobe of one"):
            fr.validate_pin(pin, released=True)

    def test_a_pin_of_the_earlier_form_is_its_series_on_both_oses(self, tmp_path):
        path = tmp_path / "ffmpeg.json"
        path.write_text(json.dumps(_earlier_pin("9.0", "9.0", DIGEST_FFMPEG, DIGEST_FFPROBE)), encoding="utf-8")
        assert fr.load_pin(path) == OFFER_90

    def test_a_pin_of_the_earlier_form_is_written_in_the_current_form(self):
        assert json.loads(fr.dump_pin(_earlier_pin())) == _pin()

    @pytest.mark.parametrize("mutate, message", [
        (lambda p: p.update(series="9"), "series is not a MAJOR.MINOR"),
        (lambda p: p["macos_arm64"].update(series="9.0"), "exactly ffmpeg, ffprobe"),
        (lambda p: p["macos_arm64"]["ffprobe"].update(sha256="b" * 63), "64 lowercase hex"),
    ])
    def test_malformed_pin_of_the_earlier_form_fails(self, mutate, message):
        pin = _earlier_pin()
        mutate(pin)
        with pytest.raises(fr.FfmpegReleaseError, match=message):
            fr.validate_pin(pin)

    def test_non_object_pin_fails(self):
        with pytest.raises(fr.FfmpegReleaseError, match="not a JSON object"):
            fr.validate_pin(["9.0"])

    def test_unreadable_pin_fails(self, tmp_path):
        path = tmp_path / "ffmpeg.json"
        path.write_text("{", encoding="utf-8")
        with pytest.raises(fr.FfmpegReleaseError, match="cannot read the pin"):
            fr.load_pin(path)


def _btbn(*names):
    return {"tag_name": "latest", "assets": [
        {"name": name, "browser_download_url": f"https://github.com/BtbN/FFmpeg-Builds/releases/download/latest/{name}"}
        for name in names
    ]}


class TestBtbnAsset:
    def test_takes_the_gpl_build(self):
        release = _btbn("ffmpeg-master-latest-win64-gpl.zip", "ffmpeg-n9.0-latest-win64-lgpl-9.0.zip",
                        "ffmpeg-n9.0-latest-win64-gpl-9.0.zip", "ffmpeg-n8.1-latest-win64-gpl-8.1.zip")
        asset = fr.btbn_asset(release, "9.0")
        assert asset["name"] == "ffmpeg-n9.0-latest-win64-gpl-9.0.zip"
        assert asset["url"].endswith("/ffmpeg-n9.0-latest-win64-gpl-9.0.zip")

    def test_lgpl_build_alone_is_not_taken(self):
        release = _btbn("ffmpeg-n9.0-latest-win64-lgpl-9.0.zip", "ffmpeg-n9.0-latest-win64-gpl-shared-9.0.zip")
        with pytest.raises(fr.FfmpegReleaseError, match="no win64 gpl build of the 9.0 series"):
            fr.btbn_asset(release, "9.0")

    def test_missing_series_fails(self):
        release = _btbn("ffmpeg-master-latest-win64-gpl.zip", "ffmpeg-n9.0-latest-win64-gpl-9.0.zip",
                        "ffmpeg-n9.0-latest-linux64-gpl-9.0.tar.xz")
        with pytest.raises(fr.FfmpegReleaseError, match="no win64 gpl build of the 8.1 series"):
            fr.btbn_asset(release, "8.1")


class TestWindowsSeries:
    def test_takes_the_target_series_btbn_has(self):
        release = _btbn("ffmpeg-n9.0-latest-win64-gpl-9.0.zip", "ffmpeg-n9.1-latest-win64-gpl-9.1.zip")
        assert fr.windows_series(release, "9.1", "9.0") == "9.1"

    def test_keeps_the_current_series_while_btbn_lacks_the_target(self):
        release = _btbn("ffmpeg-n8.1-latest-win64-gpl-8.1.zip", "ffmpeg-n9.0-latest-win64-gpl-9.0.zip",
                        "ffmpeg-n9.1-latest-win64-lgpl-9.1.zip", "ffmpeg-n9.1-latest-linux64-gpl-9.1.tar.xz")
        assert fr.windows_series(release, "9.1", "9.0") == "9.0"

    def test_neither_series_fails(self):
        release = _btbn("ffmpeg-n8.1-latest-win64-gpl-8.1.zip")
        with pytest.raises(fr.FfmpegReleaseError,
                           match="no win64 gpl build of the 9.1 series, nor of a series from 9.0 to 9.1"):
            fr.windows_series(release, "9.1", "9.0")

    def test_takes_the_newest_series_between_the_current_and_the_target(self):
        release = _btbn("ffmpeg-n9.0-latest-win64-gpl-9.0.zip", "ffmpeg-n9.1-latest-win64-gpl-9.1.zip",
                        "ffmpeg-n9.2-latest-win64-lgpl-9.2.zip")
        assert fr.windows_series(release, "9.2", "9.0") == "9.1"

    def test_takes_a_series_between_when_the_current_one_is_gone(self):
        release = _btbn("ffmpeg-n8.1-latest-win64-gpl-8.1.zip", "ffmpeg-n9.1-latest-win64-gpl-9.1.zip")
        assert fr.windows_series(release, "9.2", "9.0") == "9.1"

    def test_series_outside_the_range_are_not_taken(self):
        release = _btbn("ffmpeg-master-latest-win64-gpl.zip", "ffmpeg-n8.1-latest-win64-gpl-8.1.zip",
                        "ffmpeg-n9.3-latest-win64-gpl-9.3.zip", "ffmpeg-n9.1-latest-linux64-gpl-9.1.tar.xz")
        with pytest.raises(fr.FfmpegReleaseError, match="nor of a series from 9.0 to 9.2"):
            fr.windows_series(release, "9.2", "9.0")

    def test_series_are_compared_as_numbers(self):
        release = _btbn("ffmpeg-n9.9-latest-win64-gpl-9.9.zip", "ffmpeg-n9.10-latest-win64-gpl-9.10.zip")
        assert fr.windows_series(release, "10.0", "9.8") == "9.10"

    def test_a_target_behind_the_current_series_keeps_the_current_one(self):
        release = _btbn("ffmpeg-n9.1-latest-win64-gpl-9.1.zip")
        assert fr.windows_series(release, "9.0", "9.1") == "9.1"

    def test_the_target_alone_missing_fails(self):
        release = _btbn("ffmpeg-n8.1-latest-win64-gpl-8.1.zip")
        with pytest.raises(fr.FfmpegReleaseError, match="no win64 gpl build of the 9.0 series"):
            fr.windows_series(release, "9.0", "9.0")


def _zip(**files):
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        for name, data in files.items():
            archive.writestr(name, data)
    return buffer.getvalue()


class TestFetchMacosBinary:
    def test_returns_the_binary_that_matches(self, http_server):
        binary = b"\xcf\xfa\xed\xfe arm64 ffmpeg"
        http_server.add("/ffmpeg.zip", _zip(**{"__MACOSX/._ffmpeg": b"x", "ffmpeg": binary, "ffprobe": b"other"}))
        entry = {"url": http_server.base + "/ffmpeg.zip", "sha256": hashlib.sha256(binary).hexdigest()}
        assert fr.fetch_macos_binary(entry, "ffmpeg") == binary

    def test_zip_with_two_files_of_the_name_fails(self, http_server):
        http_server.add("/ffmpeg.zip", _zip(**{"a/ffmpeg": b"1", "b/ffmpeg": b"2"}))
        entry = {"url": http_server.base + "/ffmpeg.zip", "sha256": "0" * 64}
        with pytest.raises(fr.FfmpegReleaseError, match="2 files named ffmpeg"):
            fr.fetch_macos_binary(entry, "ffmpeg")

    def test_digest_mismatch_fails(self, http_server):
        http_server.add("/ffprobe.zip", _zip(ffprobe=b"changed"))
        entry = {"url": http_server.base + "/ffprobe.zip", "sha256": "0" * 64}
        with pytest.raises(fr.FfmpegReleaseError, match="expected 0{64}"):
            fr.fetch_macos_binary(entry, "ffprobe")


class TestFetchMacosBuild:
    def _serve(self, http_server, tool, data, line):
        http_server.add(f"/{tool}.zip", data)
        http_server.add(f"/{tool}.zip.sha256", line)
        return f"{http_server.base}/{tool}.zip"

    @pytest.mark.parametrize("form", ["{digest}  {name}\n", "{upper} *{name}\r\n", "{digest}\t{name}"])
    def test_pins_the_binary_of_a_zip_that_matches(self, http_server, form):
        binary = b"\xcf\xfa\xed\xfe arm64 ffprobe"
        data = _zip(ffprobe=binary)
        digest = hashlib.sha256(data).hexdigest()
        line = form.format(digest=digest, upper=digest.upper(), name="ffprobe.zip").encode()
        url = self._serve(http_server, "ffprobe", data, line)
        assert fr.fetch_macos_build(url, "ffprobe") == {"url": url, "sha256": hashlib.sha256(binary).hexdigest()}

    def test_zip_that_differs_from_the_published_digest_fails(self, http_server):
        url = self._serve(http_server, "ffmpeg", _zip(ffmpeg=b"changed"), f"{'0' * 64}  ffmpeg.zip\n".encode())
        with pytest.raises(fr.FfmpegReleaseError, match="ffmpeg.zip: SHA256 [0-9a-f]{64}, published 0{64}"):
            fr.fetch_macos_build(url, "ffmpeg")

    @pytest.mark.parametrize("line", [b"", b"not a digest\n", ("0" * 63 + "  ffmpeg.zip\n").encode(),
                                      ("0" * 64 + "  ffprobe.zip\n").encode(),
                                      ("0" * 64 + "  ffmpeg.zip\n" + "1" * 64 + "  ffmpeg.zip\n").encode()])
    def test_a_digest_file_that_is_not_one_line_for_the_zip_fails(self, http_server, line):
        url = self._serve(http_server, "ffmpeg", _zip(ffmpeg=b"x"), line)
        with pytest.raises(fr.FfmpegReleaseError, match="is not one SHA256 line for ffmpeg.zip"):
            fr.fetch_macos_build(url, "ffmpeg")
        assert http_server.hits.get("/ffmpeg.zip") is None


class TestConnectionError:
    def test_names_every_address_with_its_error(self, unreachable_host):
        with pytest.raises(urllib.error.URLError) as raised:
            fr.fetch_macos_release(url="https://pin.invalid/")
        assert str(raised.value.reason) == unreachable_host


class TestHttpRateLimit:
    @pytest.mark.parametrize("fetch", ["release", "listing", "digest", "ffmpeg", "ffprobe", "notices"])
    @pytest.mark.parametrize("header, delay", [
        (b"Retry-After: 5 \t", 5),
        (b"Retry-After: Thu, 01 Jan 1970 00:16:45 GMT", 5),
        (b"Retry-After: Thursday, 01-Jan-70 00:16:45 GMT", 5),
        (b"Retry-After: Thu Jan  1 00:16:45 1970", 5),
        (b"Retry-After: Thu, 01 Jan 1970 00:16:45 GMT junk", None),
        (b"Retry-After: Thu, 01 Jan 1970 00:16:45 +0000", None),
        (b"Retry-After: 5\r\nRetry-After: 300", None),
        (b"Retry-After: 5\r\nRetry-After: 5", None),
        (b"Retry-After: 5, 300", None),
    ])
    def test_header_forms_in_every_fetch(self, monkeypatch, fetch, header, delay):
        headers = http.client.parse_headers(io.BytesIO(header + b"\r\n\r\n"))
        error = urllib.error.HTTPError(fr.MACOS_LATEST_URL, 429, "busy", headers, io.BytesIO())
        calls, waits = [], []
        binary = b"binary"
        payloads = {"digest": f"{'0' * 64}  ffmpeg.zip\n".encode(), "notices": b"notices"}
        payload = _zip(**{fetch: binary}) if fetch in fr.TOOLS else payloads.get(fetch, b"{}")

        def open_request(request, timeout):
            calls.append((request.full_url, timeout))
            if len(calls) == 1:
                raise error
            assert error.closed
            return io.BytesIO(payload)

        def run():
            if fetch == "release":
                return fr.fetch_macos_release()
            if fetch == "listing":
                return fr.fetch_btbn_latest()
            if fetch == "digest":
                return fr.fetch_zip_digest(_url("ffmpeg", "9.0"), "ffmpeg")
            if fetch == "notices":
                digest = hashlib.sha256(b"notices").hexdigest()
                return fr.fetch_macos_notices_text({"url": _notices_url(), "sha256": digest})
            return fr.fetch_macos_binary({"url": _url(fetch, "9.0"), "sha256": hashlib.sha256(binary).hexdigest()},
                                         fetch)

        monkeypatch.setattr(fr.network, "urlopen", open_request)
        monkeypatch.setattr("time.time", lambda: 1000)
        monkeypatch.setattr("time.sleep", waits.append)
        if delay is None:
            with pytest.raises(fr.FfmpegReleaseError, match="HTTP 429"):
                run()
            assert len(calls) == 1 and waits == []
        else:
            expected = {"release": {}, "listing": {}, "digest": "0" * 64, "notices": b"notices"}
            assert run() == (binary if fetch in fr.TOOLS else expected[fetch])
            assert len(calls) == 2 and calls[0] == calls[1] and waits == [delay]
        assert error.closed

    @pytest.mark.parametrize("now, value, expected", [
        ("2050-01-01T00:00:00+00:00", "Saturday, 01-Jan-50 00:00:05 GMT", 5),
        ("2070-01-01T00:00:00+00:00", "Wednesday, 01-Jan-70 00:00:05 GMT", 5),
        ("2099-12-31T23:59:55+00:00", "Friday, 01-Jan-00 00:00:00 GMT", 5),
        ("2026-01-01T00:00:00+00:00", "Wednesday, 01-Jan-76 00:00:01 GMT", 0),
    ])
    def test_rfc850_year_is_relative_to_the_current_time(self, monkeypatch, now, value, expected):
        from datetime import datetime

        monkeypatch.setattr("time.time", lambda: datetime.fromisoformat(now).timestamp())
        assert fr._retry_after(value, 60) == expected

    @pytest.mark.parametrize("retry_after, delay", [("5", 5), ("0", 0), ("60", 60),
                                                   (formatdate(1005, usegmt=True), 5),
                                                   (formatdate(999, usegmt=True), 0)])
    def test_waits_once_then_returns_the_response(self, monkeypatch, capsys, retry_after, delay):
        error = urllib.error.HTTPError(fr.MACOS_LATEST_URL, 429, "Too Many Requests",
                                       {"Retry-After": retry_after}, io.BytesIO(b"busy"))
        calls, waits = [], []

        def open_request(request, timeout):
            calls.append((request.full_url, timeout, request.get_header("Authorization")))
            if len(calls) == 1:
                raise error
            assert error.closed
            return io.BytesIO(b"page")

        monkeypatch.setattr(fr.network, "urlopen", open_request)
        monkeypatch.setattr("time.time", lambda: 1000)
        monkeypatch.setattr("time.sleep", waits.append)
        assert fr._read(fr.MACOS_LATEST_URL, 60, "test-token") == b"page"
        assert waits == [delay]
        assert calls == [(fr.MACOS_LATEST_URL, 60, "Bearer test-token")] * 2
        log = capsys.readouterr().err
        assert fr.MACOS_LATEST_URL in log and "429" in log and "retry" in log
        assert "test-token" not in log

    @pytest.mark.parametrize("retry_after", [None, "", "bad", "-1", "1.5", "61",
                                              pytest.param("9" * 5000, id="oversized-number"),
                                              "Thu, 01 Jan 1970 00:16:45",
                                              formatdate(1061, usegmt=True)])
    def test_invalid_or_long_delay_fails_without_retry(self, monkeypatch, retry_after):
        headers = {} if retry_after is None else {"Retry-After": retry_after}
        error = urllib.error.HTTPError(fr.MACOS_LATEST_URL, 429, "Too Many Requests", headers, io.BytesIO())
        calls = []

        def fail(request, timeout):
            calls.append(request.full_url)
            raise error

        monkeypatch.setattr(fr.network, "urlopen", fail)
        monkeypatch.setattr("time.time", lambda: 1000)
        monkeypatch.setattr("time.sleep", lambda delay: pytest.fail("must not wait"))
        with pytest.raises(fr.FfmpegReleaseError, match=f"{re.escape(fr.MACOS_LATEST_URL)}.*429"):
            fr._read(fr.MACOS_LATEST_URL, 60)
        assert calls == [fr.MACOS_LATEST_URL]
        assert error.closed

    @pytest.mark.parametrize("status, attempts", [(429, 2), (403, 1), (404, 1), (503, 1)])
    def test_persistent_http_error_stops_and_names_the_url(self, monkeypatch, status, attempts):
        errors, waits = [], []

        def fail(request, timeout):
            error = urllib.error.HTTPError(request.full_url, status, "busy", {"Retry-After": "5"}, io.BytesIO())
            errors.append(error)
            raise error

        monkeypatch.setattr(fr.network, "urlopen", fail)
        monkeypatch.setattr("time.sleep", waits.append)
        with pytest.raises(fr.FfmpegReleaseError, match=f"{re.escape(fr.MACOS_LATEST_URL)}.*{status}.*Retry-After"):
            fr._read(fr.MACOS_LATEST_URL, 60)
        assert len(errors) == attempts
        assert waits == ([5] if status == 429 else [])
        assert all(error.closed for error in errors)

    def test_the_token_is_not_carried_to_a_redirect(self, http_server):
        seen = {}

        def record(path):
            def body(handler):
                seen[path] = handler.headers.get("Authorization")
                return b"{}" if path == "/new" else b""
            return body

        http_server.add("/old", record("/old"), status=302, headers={"Location": http_server.base + "/new"})
        http_server.add("/new", record("/new"))
        assert fr._read(http_server.base + "/old", 60, "test-token") == b"{}"
        assert seen == {"/old": "Bearer test-token", "/new": None}

    def test_real_http_response_is_retried(self, http_server, monkeypatch):
        def recover(handler):
            http_server.add("/page", b'{"tag_name": "recovered"}')
            return b"busy"

        http_server.add("/page", recover, status=429, headers={"Retry-After": "5"})
        waits = []
        monkeypatch.setattr("time.sleep", waits.append)
        assert fr.fetch_macos_release(url=http_server.base + "/page") == {"tag_name": "recovered"}
        assert http_server.hits["/page"] == 2
        assert waits == [5]


class TestVersion:
    def test_read_version(self, tmp_path):
        path = tmp_path / "__init__.py"
        path.write_text('"""pkg"""\n\n__version__ = "1.4.1"\nSCHEMA_VERSION = 3\n', encoding="utf-8")
        assert fr.read_version(path) == "1.4.1"

    def test_missing_version_fails(self, tmp_path):
        path = tmp_path / "__init__.py"
        path.write_text("VERSION = '1.0.0'\n", encoding="utf-8")
        with pytest.raises(fr.FfmpegReleaseError, match="no __version__"):
            fr.read_version(path)

    @pytest.mark.parametrize("version, expected", [("1.4.1", "1.4.2"), ("2.0.9", "2.0.10")])
    def test_next_patch(self, version, expected):
        assert fr.next_patch(version) == expected

    def test_next_patch_of_prerelease_fails(self):
        with pytest.raises(fr.FfmpegReleaseError, match="not MAJOR.MINOR.PATCH"):
            fr.next_patch("1.5.0-rc1")


class TestPlan:
    def test_new_build_on_a_released_version_bumps(self):
        assert fr.plan(_pin(), OFFER_90, "1.4.1", "v1.4.1", None) == {
            "pin_update": "true", "bump": "true", "series": "9.0", "windows_series": "9.0", "version": "1.4.1",
            "next_version": "1.4.2", "yt_dlp_version": "", "released_yt_dlp_version": "",
        }

    def test_same_build_does_nothing(self):
        assert fr.plan(OFFER_90, OFFER_90, "1.4.1", "v1.4.1", OFFER_90) == {
            "pin_update": "false", "bump": "false", "series": "9.0", "windows_series": "9.0", "version": "1.4.1",
            "next_version": "", "yt_dlp_version": "", "released_yt_dlp_version": "",
        }

    def test_the_series_of_each_os(self):
        offer = _pin("9.1", windows="9.0")
        result = fr.plan(OFFER_90, offer, "1.4.1", "v1.4.1", None)
        assert (result["pin_update"], result["bump"], result["series"], result["windows_series"]) == (
            "true", "true", "9.1", "9.0")

    def test_windows_catching_up_is_an_update(self):
        pin = _pin("9.1", windows="9.0")
        result = fr.plan(pin, _pin("9.1"), "1.4.2", "v1.4.2", pin)
        assert (result["pin_update"], result["bump"], result["windows_series"]) == ("true", "true", "9.1")

    def test_pin_landed_after_the_release_bumps(self):
        result = fr.plan(OFFER_90, OFFER_90, "1.4.1", "v1.4.1", _pin())
        assert (result["pin_update"], result["bump"], result["next_version"]) == ("false", "true", "1.4.2")

    def test_release_without_a_pin_file_does_not_bump_by_itself(self):
        result = fr.plan(OFFER_90, OFFER_90, "1.4.1", "v1.4.1", None)
        assert (result["pin_update"], result["bump"]) == ("false", "false")

    def test_unreleased_version_updates_the_pin_without_a_bump(self):
        result = fr.plan(_pin(), OFFER_90, "1.4.2", "v1.4.1", None)
        assert (result["pin_update"], result["bump"], result["next_version"]) == ("true", "false", "")

    def test_no_release_tag_does_not_bump(self):
        result = fr.plan(_pin(), OFFER_90, "1.4.1", None, None)
        assert (result["pin_update"], result["bump"]) == ("true", "false")

    def test_changed_digest_in_the_same_series_is_an_update(self):
        offer = _pin(ffmpeg="c" * 64)
        result = fr.plan(_pin(), offer, "1.4.1", "v1.4.1", None)
        assert (result["pin_update"], result["bump"], result["series"]) == ("true", "true", "8.1")


def _git(repo, *args):
    env = dict(os.environ, GIT_AUTHOR_NAME="t", GIT_AUTHOR_EMAIL="t@example.com",
               GIT_COMMITTER_NAME="t", GIT_COMMITTER_EMAIL="t@example.com", GIT_CONFIG_GLOBAL=os.devnull,
               GIT_CONFIG_NOSYSTEM="1")
    subprocess.run(["git", "-C", str(repo), *args], check=True, capture_output=True, env=env)


@pytest.fixture
def repo(tmp_path):
    root = tmp_path / "app"
    (root / "build_assets").mkdir(parents=True)
    (root / "src").mkdir()
    _git(root, "init", "-q", "-b", "master")
    return root


def _pyproject(*dependencies):
    lines = "".join(f'    "{dependency}",  # a comment\n' for dependency in dependencies)
    return f'[project]\nname = "app"\ndependencies = [\n{lines}]\n'


def _commit(repo, version, pin=None, tag=None, yt_dlp=None):
    (repo / "src" / "__init__.py").write_text(f'__version__ = "{version}"\n', encoding="utf-8")
    paths = ["src/__init__.py"]
    if pin is not None:
        (repo / "build_assets" / "ffmpeg.json").write_text(json.dumps(pin), encoding="utf-8")
        paths.append("build_assets/ffmpeg.json")
    if yt_dlp is not None:
        (repo / "pyproject.toml").write_text(_pyproject("numpy", f"yt-dlp=={yt_dlp}", "yt-dlp-ejs==0.9.0"),
                                             encoding="utf-8")
        paths.append("pyproject.toml")
    _git(repo, "add", *paths)
    _git(repo, "commit", "-q", "-m", f"v{version}")
    if tag:
        _git(repo, "tag", tag)


class TestReleaseTag:
    def test_highest_release_tag_by_version(self, repo):
        _commit(repo, "1.9.0", tag="v1.9.0")
        _commit(repo, "1.10.0", tag="v1.10.0")
        _commit(repo, "1.11.0-rc1", tag="v1.11.0-rc1")
        assert fr.latest_release_tag(repo) == "v1.10.0"

    def test_no_release_tag(self, repo):
        _commit(repo, "0.1.0")
        assert fr.latest_release_tag(repo) is None

    @pytest.mark.parametrize("where", [".", "build_assets"])
    def test_pin_at_a_tag(self, repo, where):
        _commit(repo, "1.4.0", tag="v1.4.0")
        _commit(repo, "1.4.1", pin=_pin(), tag="v1.4.1")
        _commit(repo, "1.4.1", pin=OFFER_90)
        pin_path = repo / "build_assets" / "ffmpeg.json"
        assert fr.pin_at(repo / where, "v1.4.0", pin_path) is None
        assert fr.pin_at(repo / where, "v1.4.1", pin_path) == _pin()


class TestReleasedPin:
    def test_the_osxexperts_pin_at_the_tag(self, repo):
        _commit(repo, "1.4.1", pin=_osxexperts_pin(), tag="v1.4.1")
        _commit(repo, "1.4.1", pin=OFFER_90)
        assert fr.released_pin(repo, "v1.4.1", repo / "build_assets" / "ffmpeg.json") == _osxexperts_pin()

    def test_the_pin_at_the_tag(self, repo):
        _commit(repo, "1.4.1", pin=_pin(), tag="v1.4.1")
        _commit(repo, "1.4.1", pin=OFFER_90)
        assert fr.released_pin(repo / "build_assets", "v1.4.1", repo / "build_assets" / "ffmpeg.json") == _pin()

    def test_the_pin_as_first_added_after_a_tag_without_it(self, repo):
        _commit(repo, "1.4.1", tag="v1.4.1")
        _commit(repo, "1.4.1", pin=_pin())
        _commit(repo, "1.4.1", pin=OFFER_90)
        _commit(repo, "1.4.1", pin=_pin("9.0", "9.0", "c" * 64, "d" * 64))
        assert fr.released_pin(repo / "build_assets", "v1.4.1", repo / "build_assets" / "ffmpeg.json") == _pin()

    def test_none_when_the_pin_was_never_added(self, repo):
        _commit(repo, "1.4.1", tag="v1.4.1")
        _commit(repo, "1.4.2")
        assert fr.released_pin(repo, "v1.4.1", repo / "build_assets" / "ffmpeg.json") is None


def _rev(repo, ref="HEAD"):
    env = dict(os.environ, GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_NOSYSTEM="1")
    return subprocess.run(["git", "-C", str(repo), "rev-parse", ref], check=True, capture_output=True,
                          text=True, env=env).stdout.strip()


def _note(repo, text):
    (repo / "note.txt").write_text(text, encoding="utf-8")
    _git(repo, "add", "note.txt")
    _git(repo, "commit", "-q", "-m", text)


class TestPendingRelease:
    def test_the_commit_that_set_an_untagged_version(self, repo):
        _commit(repo, "1.4.1", tag="v1.4.1")
        _commit(repo, "1.4.2")
        bump = _rev(repo)
        _note(repo, "a merge after the bump")
        assert fr.pending_release(repo / "src", repo / "src" / "__init__.py", "1.4.2") == bump

    def test_the_merge_commit_of_a_bump_on_a_branch(self, repo):
        _commit(repo, "1.4.1", tag="v1.4.1")
        _git(repo, "switch", "-q", "-c", "bump")
        _commit(repo, "1.4.2")
        _git(repo, "switch", "-q", "master")
        _note(repo, "master moved")
        _git(repo, "merge", "-q", "--no-ff", "-m", "Merge bump", "bump")
        merge = _rev(repo)
        _note(repo, "a merge after the bump")
        assert fr.pending_release(repo, repo / "src" / "__init__.py", "1.4.2") == merge

    def test_nothing_for_a_tagged_version(self, repo):
        _commit(repo, "1.4.1", tag="v1.4.1")
        _note(repo, "later")
        assert fr.pending_release(repo, repo / "src" / "__init__.py", "1.4.1") == ""

    def test_nothing_for_a_prerelease_version(self, repo):
        _commit(repo, "1.4.1", tag="v1.4.1")
        _commit(repo, "1.5.0-rc1")
        assert fr.pending_release(repo, repo / "src" / "__init__.py", "1.5.0-rc1") == ""


def _detect(repo, tmp_path, offered, btbn=None, fetched=None, pyproject=None):
    """detect on the files of ``repo``: its result and the candidate's path. ``fetched`` collects what it downloads."""
    candidate = tmp_path / "candidate.json"
    fetched = [] if fetched is None else fetched
    result = fr.detect(
        repo / "build_assets" / "ffmpeg.json", repo / "src" / "__init__.py", candidate, pyproject=pyproject,
        fetch_macos=lambda token: offered,
        fetch_btbn=lambda token: btbn or _btbn("ffmpeg-n9.0-latest-win64-gpl-9.0.zip"),
        fetch_build=lambda url, tool: fetched.append((tool, url)) or {"url": url, "sha256": DIGESTS[tool]},
        fetch_notices=lambda url: fetched.append(("notices", url)) or {"url": url, "sha256": DIGEST_NOTICES},
    )
    return result, candidate


class TestDetect:
    @pytest.mark.parametrize("version", ["9.0", "9.0.2"])
    def test_new_build_writes_the_candidate(self, repo, tmp_path, capsys, version):
        _commit(repo, "1.4.1", pin=_pin(), tag="v1.4.1")
        fetched = []
        result, candidate = _detect(repo, tmp_path, _release(version), fetched=fetched)
        assert (result["pin_update"], result["bump"], result["next_version"]) == ("true", "true", "1.4.2")
        assert result["series"] == "9.0"
        assert fr.load_pin(candidate) == _pin("9.0", version, DIGEST_FFMPEG, DIGEST_FFPROBE)
        assert fetched == [("ffmpeg", _url("ffmpeg", version)), ("ffprobe", _url("ffprobe", version))]
        assert f"{_url('ffprobe', version)}: the zip matches its published SHA256" in capsys.readouterr().err

    def test_a_new_build_of_the_same_version_is_an_update(self, repo, tmp_path):
        _commit(repo, "1.4.1", pin=OFFER_90, tag="v1.4.1")
        fetched = []
        result, candidate = _detect(repo, tmp_path, _release(n=2), fetched=fetched)
        assert (result["pin_update"], result["bump"]) == ("true", "true")
        assert fr.load_pin(candidate) == _pin("9.0", "9.0", DIGEST_FFMPEG, DIGEST_FFPROBE, n=2)
        assert [tool for tool, _ in fetched] == ["ffmpeg", "ffprobe"]

    def test_the_first_pin_after_osxexperts_resumes_the_bump(self, repo, tmp_path):
        _commit(repo, "1.4.1", pin=_osxexperts_pin("9.0", "9"), tag="v1.4.1")
        _commit(repo, "1.4.1", pin=OFFER_90)
        fetched = []
        result, candidate = _detect(repo, tmp_path, _release(), fetched=fetched)
        assert (result["pin_update"], result["bump"], result["next_version"]) == ("false", "true", "1.4.2")
        assert not candidate.exists()
        assert fetched == []

    def test_a_pin_of_the_osxexperts_builds_fails_without_a_candidate(self, repo, tmp_path):
        _commit(repo, "1.4.1", pin=_osxexperts_pin("9.0", "9"), tag="v1.4.1")
        fetched = []
        with pytest.raises(fr.FfmpegReleaseError, match="osxexperts.net/ffmpeg9arm.zip is not the ffmpeg.zip"):
            _detect(repo, tmp_path, _release(), fetched=fetched)
        assert not (tmp_path / "candidate.json").exists()
        assert fetched == []

    def test_macos_goes_ahead_while_btbn_lacks_the_series(self, repo, tmp_path, capsys):
        _commit(repo, "1.4.1", pin=_pin(), tag="v1.4.1")
        fetched = []
        result, candidate = _detect(repo, tmp_path, _release(), btbn=_btbn("ffmpeg-n8.1-latest-win64-gpl-8.1.zip"),
                                    fetched=fetched)
        assert (result["pin_update"], result["bump"], result["series"], result["windows_series"]) == (
            "true", "true", "9.0", "8.1")
        assert fr.load_pin(candidate) == _pin("9.0", "9.0", DIGEST_FFMPEG, DIGEST_FFPROBE, windows="8.1")
        assert [tool for tool, _ in fetched] == ["ffmpeg", "ffprobe"]
        assert "no win64 gpl build of the 9.0 series; Windows bundles 8.1" in capsys.readouterr().err

    def test_windows_catches_up_without_fetching_macos(self, repo, tmp_path):
        behind = _pin("9.0", "9.0", DIGEST_FFMPEG, DIGEST_FFPROBE, windows="8.1")
        _commit(repo, "1.4.2", pin=behind, tag="v1.4.2")
        fetched = []
        result, candidate = _detect(repo, tmp_path, _release(), fetched=fetched)
        assert (result["pin_update"], result["bump"], result["next_version"]) == ("true", "true", "1.4.3")
        assert result["windows_series"] == "9.0"
        assert fr.load_pin(candidate) == OFFER_90
        assert fetched == []

    def test_windows_keeps_lagging_without_an_update(self, repo, tmp_path):
        behind = _pin("9.0", "9.0", DIGEST_FFMPEG, DIGEST_FFPROBE, windows="8.1")
        _commit(repo, "1.4.2", pin=behind, tag="v1.4.2")
        result, candidate = _detect(repo, tmp_path, _release(), btbn=_btbn("ffmpeg-n8.1-latest-win64-gpl-8.1.zip"))
        assert (result["pin_update"], result["bump"], result["windows_series"]) == ("false", "false", "8.1")
        assert not candidate.exists()

    def test_windows_moves_to_a_series_between(self, repo, tmp_path, capsys):
        behind = _pin("9.0", "9.0", DIGEST_FFMPEG, DIGEST_FFPROBE, windows="8.1")
        _commit(repo, "1.4.2", pin=behind, tag="v1.4.2")
        release = _btbn("ffmpeg-n8.1-latest-win64-gpl-8.1.zip", "ffmpeg-n9.0-latest-win64-gpl-9.0.zip")
        result, candidate = _detect(repo, tmp_path, _release("9.1"), btbn=release)
        assert (result["pin_update"], result["series"], result["windows_series"]) == ("true", "9.1", "9.0")
        assert fr.load_pin(candidate) == _pin("9.1", "9.1", DIGEST_FFMPEG, DIGEST_FFPROBE, windows="9.0")
        assert "no win64 gpl build of the 9.1 series; Windows bundles 9.0" in capsys.readouterr().err

    def test_btbn_without_either_series_fails_without_a_candidate(self, repo, tmp_path):
        _commit(repo, "1.4.1", pin=_pin(), tag="v1.4.1")
        with pytest.raises(fr.FfmpegReleaseError,
                           match="no win64 gpl build of the 9.0 series, nor of a series from 8.1 to 9.0"):
            _detect(repo, tmp_path, _release(), btbn=_btbn("ffmpeg-n7.1-latest-win64-gpl-7.1.zip"))
        assert not (tmp_path / "candidate.json").exists()

    def test_a_pin_of_the_earlier_form_with_the_releases_build_is_unchanged(self, repo, tmp_path):
        earlier = _earlier_pin("9.0", "9.0", DIGEST_FFMPEG, DIGEST_FFPROBE)
        _commit(repo, "1.4.1", pin=earlier, tag="v1.4.1")
        _commit(repo, "1.4.1", pin=OFFER_90)
        fetched = []
        result, candidate = _detect(repo, tmp_path, _release(), fetched=fetched)
        assert (result["pin_update"], result["bump"]) == ("false", "false")
        assert not candidate.exists()
        assert fetched == []

    def test_pin_landed_after_the_release_resumes_the_bump(self, repo, tmp_path):
        _commit(repo, "1.4.1", pin=_pin(), tag="v1.4.1")
        _commit(repo, "1.4.1", pin=OFFER_90)
        fetched = []
        result, candidate = _detect(repo, tmp_path, _release(), fetched=fetched)
        assert (result["pin_update"], result["bump"], result["next_version"]) == ("false", "true", "1.4.2")
        assert not candidate.exists()
        assert fetched == []

    def test_pin_updated_after_its_introduction_resumes_the_bump(self, repo, tmp_path):
        _commit(repo, "1.4.1", tag="v1.4.1")
        _commit(repo, "1.4.1", pin=_pin())
        _commit(repo, "1.4.1", pin=OFFER_90)
        fetched = []
        result, candidate = _detect(repo, tmp_path, _release(), fetched=fetched)
        assert (result["pin_update"], result["bump"], result["next_version"]) == ("false", "true", "1.4.2")
        assert not candidate.exists()
        assert fetched == []

    def test_introduced_pin_alone_does_not_bump(self, repo, tmp_path):
        _commit(repo, "1.4.1", tag="v1.4.1")
        _commit(repo, "1.4.1", pin=OFFER_90)
        result, _ = _detect(repo, tmp_path, _release())
        assert (result["pin_update"], result["bump"], result["next_version"]) == ("false", "false", "")

    def test_new_build_after_the_introduction_bumps(self, repo, tmp_path):
        _commit(repo, "1.4.1", tag="v1.4.1")
        _commit(repo, "1.4.1", pin=_pin())
        result, candidate = _detect(repo, tmp_path, _release())
        assert (result["pin_update"], result["bump"], result["next_version"]) == ("true", "true", "1.4.2")
        assert fr.load_pin(candidate) == OFFER_90

    def test_pin_landed_with_the_bump_pending_does_not_bump_again(self, repo, tmp_path):
        _commit(repo, "1.4.1", pin=_pin(), tag="v1.4.1")
        _commit(repo, "1.4.1", pin=OFFER_90)
        _commit(repo, "1.4.2")
        bump = _rev(repo)
        result, _ = _detect(repo, tmp_path, _release())
        assert (result["pin_update"], result["bump"], result["next_version"]) == ("false", "false", "")
        assert result["release_sha"] == bump

    def test_bump_that_never_got_its_tag_is_released_after_later_merges(self, repo, tmp_path):
        _commit(repo, "1.4.1", pin=OFFER_90, tag="v1.4.1")
        _commit(repo, "1.4.2")
        bump = _rev(repo)
        _note(repo, "a merge after the bump")
        result, _ = _detect(repo, tmp_path, _release())
        assert (result["pin_update"], result["bump"], result["release_sha"]) == ("false", "false", bump)

    def test_released_version_has_no_pending_release(self, repo, tmp_path):
        _commit(repo, "1.4.1", pin=OFFER_90, tag="v1.4.1")
        _note(repo, "later")
        result, _ = _detect(repo, tmp_path, _release())
        assert result["release_sha"] == ""

    def test_the_token_reaches_both_github_api_fetches(self, repo, tmp_path):
        _commit(repo, "1.4.1", pin=OFFER_90, tag="v1.4.1")
        tokens = []
        fr.detect(repo / "build_assets" / "ffmpeg.json", repo / "src" / "__init__.py", tmp_path / "candidate.json",
                  token="test-token",
                  fetch_macos=lambda token: tokens.append(("macos", token)) or _release(),
                  fetch_btbn=lambda token: tokens.append(("btbn", token)) or _btbn("ffmpeg-n9.0-latest-win64-gpl-9.0.zip"),
                  fetch_build=lambda url, tool: pytest.fail("the pin has the release's builds"))
        assert tokens == [("macos", "test-token"), ("btbn", "test-token")]

    def test_unchanged_release_writes_nothing(self, repo, tmp_path):
        _commit(repo, "1.4.1", pin=OFFER_90, tag="v1.4.1")
        fetched = []
        result, candidate = _detect(repo, tmp_path, _release(), fetched=fetched)
        assert (result["pin_update"], result["bump"]) == ("false", "false")
        assert not candidate.exists()
        assert fetched == []

    def test_main_appends_github_output(self, repo, tmp_path, monkeypatch, capsys):
        _commit(repo, "1.4.1", pin=OFFER_90, tag="v1.4.1")
        monkeypatch.setattr(fr, "fetch_macos_release", lambda token: _release())
        monkeypatch.setattr(fr, "fetch_btbn_latest", lambda token: _btbn("ffmpeg-n9.0-latest-win64-gpl-9.0.zip"))
        output = tmp_path / "github_output"
        output.write_text("earlier=1\n", encoding="utf-8")
        code = fr.main(["detect", "--pin", str(repo / "build_assets" / "ffmpeg.json"),
                        "--version-file", str(repo / "src" / "__init__.py"),
                        "--candidate", str(tmp_path / "candidate.json"), "--github-output", str(output)])
        assert code == 0
        lines = ("pin_update=false\nbump=false\nseries=9.0\nwindows_series=9.0\nversion=1.4.1\nnext_version=\n"
                 "yt_dlp_version=\nreleased_yt_dlp_version=\nrelease_sha=\n")
        assert capsys.readouterr().out == lines
        assert output.read_text(encoding="utf-8") == "earlier=1\n" + lines

    def test_main_reports_errors_with_exit_1(self, repo, tmp_path, monkeypatch, capsys):
        _commit(repo, "1.4.1", pin=OFFER_90, tag="v1.4.1")
        monkeypatch.setattr(fr, "fetch_macos_release", lambda token: {})
        code = fr.main(["detect", "--pin", str(repo / "build_assets" / "ffmpeg.json"),
                        "--version-file", str(repo / "src" / "__init__.py"),
                        "--candidate", str(tmp_path / "candidate.json")])
        assert code == 1
        assert ("error: the semnil/ffmpeg-macos-build release tag None is not v<FFmpeg version>-<build number>"
                in capsys.readouterr().err)

    def test_rate_limit_failure_writes_no_candidate_or_outputs(self, repo, tmp_path, monkeypatch, capsys):
        _commit(repo, "1.4.1", pin=OFFER_90, tag="v1.4.1")
        calls, waits = [], []

        def fail(request, timeout):
            calls.append(request.full_url)
            raise urllib.error.HTTPError(request.full_url, 429, "Too Many Requests",
                                         {"Retry-After": "5"}, io.BytesIO())

        monkeypatch.setattr(fr.network, "urlopen", fail)
        monkeypatch.setattr("time.sleep", waits.append)
        output, candidate = tmp_path / "github_output", tmp_path / "candidate.json"
        output.write_text("earlier=1\n", encoding="utf-8")
        code = fr.main(["detect", "--pin", str(repo / "build_assets" / "ffmpeg.json"),
                        "--version-file", str(repo / "src" / "__init__.py"),
                        "--candidate", str(candidate), "--github-output", str(output)])
        assert code == 1
        assert calls == [fr.MACOS_LATEST_URL] * 2 and waits == [5]
        assert not candidate.exists()
        assert output.read_text(encoding="utf-8") == "earlier=1\n"
        captured = capsys.readouterr()
        assert captured.out == ""
        assert f"error: {fr.MACOS_LATEST_URL}: HTTP 429" in captured.err

    def test_main_reports_a_host_that_accepts_no_connection_with_exit_3(self, repo, tmp_path, monkeypatch, capsys,
                                                                          unreachable_host):
        _commit(repo, "1.4.1", pin=OFFER_90, tag="v1.4.1")
        monkeypatch.setattr(fr, "fetch_macos_release", lambda token: json.loads(fr._read("https://pin.invalid/", 60)))
        code = fr.main(["detect", "--pin", str(repo / "build_assets" / "ffmpeg.json"),
                        "--version-file", str(repo / "src" / "__init__.py"),
                        "--candidate", str(tmp_path / "candidate.json")])
        assert code == fr.EXIT_UNREACHABLE == 3
        assert f"error: <urlopen error {unreachable_host}>" in capsys.readouterr().err

    @pytest.mark.parametrize("error", [urllib.error.URLError(TimeoutError("timed out")), TimeoutError("timed out"),
                                       urllib.error.HTTPError("https://pin.invalid/", 503, "busy", {}, None)])
    def test_main_reports_other_os_errors_with_exit_1(self, repo, tmp_path, monkeypatch, capsys, error):
        _commit(repo, "1.4.1", pin=OFFER_90, tag="v1.4.1")

        def fail(token):
            raise error

        monkeypatch.setattr(fr, "fetch_macos_release", fail)
        code = fr.main(["detect", "--pin", str(repo / "build_assets" / "ffmpeg.json"),
                        "--version-file", str(repo / "src" / "__init__.py"),
                        "--candidate", str(tmp_path / "candidate.json")])
        assert code == 1
        assert "error: " in capsys.readouterr().err


DIGEST_NOTICES = "c0" * 32


def _notices_url(version="9.0", n=1):
    return f"{REPO_URL}/releases/download/v{version}-{n}/NOTICES.txt"


def _with_notices(pin, version="9.0", n=1, digest=DIGEST_NOTICES):
    pin = json.loads(json.dumps(pin))
    pin["macos_arm64"]["notices"] = {"url": _notices_url(version, n), "sha256": digest}
    return pin


def _release_with_notices(version="9.0", n=1):
    release = _release(version, n)
    tag = release["tag_name"]
    release["assets"] += [_asset(tag, "NOTICES.txt"), _asset(tag, "NOTICES.txt.sha256")]
    return release


class TestNotices:
    def test_the_release_offers_its_notices(self):
        assert fr.parse_macos_release(_release_with_notices()) == {**_offered(), "notices": _notices_url()}

    def test_a_release_without_notices_offers_none(self):
        assert "notices" not in fr.parse_macos_release(_release())

    def test_notices_somewhere_else_fail(self):
        release = _release()
        release["assets"].append({"name": "NOTICES.txt", "browser_download_url": "https://example.com/NOTICES.txt"})
        with pytest.raises(fr.FfmpegReleaseError, match="has no NOTICES.txt at"):
            fr.parse_macos_release(release)

    def test_a_pin_with_the_notices_of_its_release_round_trips(self, tmp_path):
        pin = _with_notices(OFFER_90)
        path = tmp_path / "ffmpeg.json"
        path.write_text(fr.dump_pin(pin), encoding="utf-8")
        assert fr.load_pin(path) == pin

    @pytest.mark.parametrize("notices, message", [
        ({"url": _notices_url(n=2), "sha256": DIGEST_NOTICES}, "notices.url is not the NOTICES.txt of the release"),
        ({"url": _url("ffmpeg", "9.0"), "sha256": DIGEST_NOTICES}, "notices.url is not the NOTICES.txt of the release"),
        ({"url": _notices_url(), "sha256": "C0" * 32}, "notices.sha256 is not 64 lowercase hex digits"),
        ({"url": _notices_url()}, "notices needs exactly"),
        ({"url": _notices_url(), "sha256": DIGEST_NOTICES, "extra": 1}, "notices needs exactly"),
        ("NOTICES.txt", "notices needs exactly"),
    ])
    def test_malformed_notices_fail(self, notices, message):
        pin = json.loads(json.dumps(OFFER_90))
        pin["macos_arm64"]["notices"] = notices
        with pytest.raises(fr.FfmpegReleaseError, match=message):
            fr.validate_pin(pin)

    def test_a_pin_of_the_osxexperts_builds_has_no_notices(self):
        pin = _osxexperts_pin("9.0", "9")
        pin["macos_arm64"]["notices"] = {"url": _notices_url(), "sha256": DIGEST_NOTICES}
        with pytest.raises(fr.FfmpegReleaseError, match="notices.url is not the NOTICES.txt of the release"):
            fr.validate_pin(pin, released=True)

    def _serve(self, http_server, data, line):
        http_server.add("/NOTICES.txt", data)
        http_server.add("/NOTICES.txt.sha256", line)
        return f"{http_server.base}/NOTICES.txt"

    def test_pins_notices_that_match_the_published_digest(self, http_server):
        data = b"Copyright (c) 2017 Google Inc.\n"
        digest = hashlib.sha256(data).hexdigest()
        url = self._serve(http_server, data, f"{digest}  NOTICES.txt\n".encode())
        assert fr.fetch_macos_notices(url) == {"url": url, "sha256": digest}
        assert fr.fetch_macos_notices_text({"url": url, "sha256": digest}) == data

    def test_notices_that_differ_from_the_published_digest_fail(self, http_server):
        url = self._serve(http_server, b"changed", f"{'0' * 64}  NOTICES.txt\n".encode())
        with pytest.raises(fr.FfmpegReleaseError, match="NOTICES.txt: SHA256 [0-9a-f]{64}, published 0{64}"):
            fr.fetch_macos_notices(url)

    def test_a_digest_file_for_another_name_fails_before_the_download(self, http_server):
        url = self._serve(http_server, b"x", f"{'0' * 64}  ffmpeg.zip\n".encode())
        with pytest.raises(fr.FfmpegReleaseError, match="is not one SHA256 line for NOTICES.txt"):
            fr.fetch_macos_notices(url)
        assert http_server.hits.get("/NOTICES.txt") is None

    def test_the_build_refuses_notices_that_changed(self, http_server):
        url = self._serve(http_server, b"changed", b"")
        with pytest.raises(fr.FfmpegReleaseError, match="expected 0{64}"):
            fr.fetch_macos_notices_text({"url": url, "sha256": "0" * 64})


class TestDetectNotices:
    def test_a_new_release_with_notices_pins_them(self, repo, tmp_path):
        _commit(repo, "1.4.1", pin=OFFER_90, tag="v1.4.1")
        fetched = []
        result, candidate = _detect(repo, tmp_path, _release_with_notices(n=2), fetched=fetched)
        assert (result["pin_update"], result["bump"]) == ("true", "true")
        assert fr.load_pin(candidate) == _with_notices(_pin("9.0", "9.0", DIGEST_FFMPEG, DIGEST_FFPROBE, n=2), n=2)
        assert fetched == [("ffmpeg", _url("ffmpeg", "9.0", 2)), ("ffprobe", _url("ffprobe", "9.0", 2)),
                           ("notices", _notices_url(n=2))]

    def test_notices_added_to_the_pinned_release_are_an_update(self, repo, tmp_path):
        _commit(repo, "1.4.1", pin=OFFER_90, tag="v1.4.1")
        fetched = []
        result, candidate = _detect(repo, tmp_path, _release_with_notices(), fetched=fetched)
        assert result["pin_update"] == "true"
        assert fr.load_pin(candidate) == _with_notices(OFFER_90)

    def test_a_pin_with_the_release_notices_is_unchanged(self, repo, tmp_path):
        _commit(repo, "1.4.1", pin=_with_notices(OFFER_90), tag="v1.4.1")
        fetched = []
        result, candidate = _detect(repo, tmp_path, _release_with_notices(), fetched=fetched)
        assert (result["pin_update"], result["bump"]) == ("false", "false")
        assert not candidate.exists()
        assert fetched == []


class TestYtDlpPin:
    @pytest.mark.parametrize("version", ["2026.12.12", "2026.12.12.1", "2026.12.12.232940.dev0"])
    def test_reads_the_pinned_version(self, version):
        assert fr.yt_dlp_pin(_pyproject("yt-dlp-ejs==0.9.0", f"yt-dlp=={version}", "numpy"), "x") == version

    @pytest.mark.parametrize("dependencies", [
        (), ("numpy", "yt-dlp-ejs==0.9.0"), ("yt-dlp",), ("yt-dlp>=2026.12.12",),
        ("yt-dlp==2026.12.6", "yt-dlp==2026.12.12"),
    ])
    def test_anything_but_one_exact_pin_fails(self, dependencies):
        with pytest.raises(fr.FfmpegReleaseError, match=r"^app.toml has [02] yt-dlp==<version> dependencies, not 1$"):
            fr.yt_dlp_pin(_pyproject(*dependencies), "app.toml")

    @pytest.mark.parametrize("text", ["[project", "[tool.x]\ny = 1\n", "[project]\nname = 'app'\n"])
    def test_a_file_without_dependencies_fails(self, text):
        with pytest.raises(fr.FfmpegReleaseError, match="^cannot read project.dependencies of app.toml: "):
            fr.yt_dlp_pin(text, "app.toml")


class TestDetectYtDlp:
    """detect with --pyproject, on a pin file that already has the builds the latest release offers."""

    def _run(self, repo, tmp_path):
        result, candidate = _detect(repo, tmp_path, _release(), pyproject=repo / "pyproject.toml")
        assert not candidate.exists()
        return {key: result[key] for key in ("pin_update", "bump", "next_version", "yt_dlp_version",
                                             "released_yt_dlp_version", "release_sha")}

    @pytest.mark.parametrize("pinned", ["2026.12.12", "2026.11.1"])
    def test_a_yt_dlp_pin_that_differs_from_the_released_one_bumps(self, repo, tmp_path, pinned):
        _commit(repo, "1.4.1", pin=OFFER_90, tag="v1.4.1", yt_dlp="2026.11.23")
        _commit(repo, "1.4.1", yt_dlp=pinned)
        assert self._run(repo, tmp_path) == {
            "pin_update": "false", "bump": "true", "next_version": "1.4.2", "yt_dlp_version": pinned,
            "released_yt_dlp_version": "2026.11.23", "release_sha": ""}

    def test_the_pin_of_the_latest_release_does_not_bump(self, repo, tmp_path):
        _commit(repo, "1.4.0", pin=OFFER_90, tag="v1.4.0", yt_dlp="2026.11.23")
        _commit(repo, "1.4.1", tag="v1.4.1", yt_dlp="2026.12.12")
        _note(repo, "a merge after the release")
        assert self._run(repo, tmp_path) == {
            "pin_update": "false", "bump": "false", "next_version": "", "yt_dlp_version": "2026.12.12",
            "released_yt_dlp_version": "2026.12.12", "release_sha": ""}

    def test_a_pending_bump_is_released_without_another_one(self, repo, tmp_path):
        _commit(repo, "1.4.1", pin=OFFER_90, tag="v1.4.1", yt_dlp="2026.11.23")
        _commit(repo, "1.4.2", yt_dlp="2026.12.12")
        result = self._run(repo, tmp_path)
        assert (result["bump"], result["next_version"], result["release_sha"]) == ("false", "", _rev(repo))

    def test_a_repository_without_a_release_does_not_bump(self, repo, tmp_path):
        _commit(repo, "1.4.1", pin=OFFER_90, yt_dlp="2026.12.12")
        result = self._run(repo, tmp_path)
        assert (result["bump"], result["yt_dlp_version"], result["released_yt_dlp_version"]) == (
            "false", "2026.12.12", "")

    def test_without_a_pyproject_the_yt_dlp_pin_is_not_compared(self, repo, tmp_path):
        _commit(repo, "1.4.1", pin=OFFER_90, tag="v1.4.1", yt_dlp="2026.11.23")
        _commit(repo, "1.4.1", yt_dlp="2026.12.12")
        result, _ = _detect(repo, tmp_path, _release())
        assert (result["bump"], result["yt_dlp_version"], result["released_yt_dlp_version"]) == ("false", "", "")

    def test_a_release_without_an_exact_yt_dlp_pin_fails(self, repo, tmp_path):
        (repo / "pyproject.toml").write_text(_pyproject("yt-dlp"), encoding="utf-8")
        _git(repo, "add", "pyproject.toml")
        _commit(repo, "1.4.1", pin=OFFER_90, tag="v1.4.1")
        _commit(repo, "1.4.1", yt_dlp="2026.12.12")
        with pytest.raises(fr.FfmpegReleaseError, match=r"^pyproject.toml at v1.4.1 has 0 yt-dlp==<version>"):
            self._run(repo, tmp_path)

    def test_main_passes_the_pyproject(self, repo, tmp_path, monkeypatch, capsys):
        _commit(repo, "1.4.1", pin=OFFER_90, tag="v1.4.1", yt_dlp="2026.11.23")
        _commit(repo, "1.4.1", yt_dlp="2026.12.12")
        monkeypatch.setattr(fr, "fetch_macos_release", lambda token: _release())
        monkeypatch.setattr(fr, "fetch_btbn_latest", lambda token: _btbn("ffmpeg-n9.0-latest-win64-gpl-9.0.zip"))
        monkeypatch.chdir(repo)
        assert fr.main(["detect", "--pin", "build_assets/ffmpeg.json", "--version-file", "src/__init__.py",
                        "--candidate", str(tmp_path / "candidate.json"), "--pyproject", "pyproject.toml"]) == 0
        assert capsys.readouterr().out == (
            "pin_update=false\nbump=true\nseries=9.0\nwindows_series=9.0\nversion=1.4.1\nnext_version=1.4.2\n"
            "yt_dlp_version=2026.12.12\nreleased_yt_dlp_version=2026.11.23\nrelease_sha=\n")
