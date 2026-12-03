"""Tests for analyze_common.ffmpeg_release (pin file, osxexperts.net page, BtbN, detect)."""

import hashlib
import http.client
import io
import json
import os
import subprocess
import urllib.error
import zipfile
from email.utils import formatdate

import pytest

from analyze_common import ffmpeg_release as fr

DIGEST_FFMPEG = "591260c945d0eef150e3bf82b0ef988bd36a9cecc18ff05d6679617159f0a95e"
DIGEST_FFPROBE = "e11c17e8200b3ee4c4c186d245e2b4053f01d56957336c1817fca0b997469106"


def _entry(tool, version, platform, url, digest):
    return (
        '<div class="col-md-6 text-left">\n'
        f'\t<a href="{url}" class="btn btn-c-5861" target="_blank">Download {tool} {version} ({platform})</a>\n'
        '\t<p class="p-bloc-1-style">\n'
        f'\t\t<br>SHA256 checksum of {tool.capitalize()} file : {digest}<br>Source used to compile : '
        '<a href="https://github.com/FFmpeg/FFmpeg" target="_blank">here</a><br>\n'
        '\t</p>\n'
        '</div>\n'
    )


def _page(*entries):
    return "<html><body>\n" + "".join(entries) + "</body></html>\n"


def _site_page(version="9.0", stem="9"):
    return _page(
        _entry("ffmpeg", version, "Apple Silicon", f"https://www.osxexperts.net/ffmpeg{stem}arm.zip", DIGEST_FFMPEG),
        _entry("ffmpeg", "8.0", "Intel", "https://www.osxexperts.net/ffmpeg80intel.zip", "d" * 64),
        _entry("ffprobe", version, "Apple Silicon", f"https://www.osxexperts.net/ffprobe{stem}arm.zip",
               DIGEST_FFPROBE.upper()),
        _entry("ffprobe", "8.0", "Intel", "https://www.osxexperts.net/ffprobe80intel.zip", "e" * 64),
        _entry("ffplay", version, "Apple Silicon", f"https://www.osxexperts.net/ffplay{stem}arm.zip", "f" * 64),
    )


def _macos(series="8.1", stem="81", ffmpeg="a" * 64, ffprobe="b" * 64):
    return {
        "series": series,
        "ffmpeg": {"url": f"https://www.osxexperts.net/ffmpeg{stem}arm.zip", "sha256": ffmpeg},
        "ffprobe": {"url": f"https://www.osxexperts.net/ffprobe{stem}arm.zip", "sha256": ffprobe},
    }


def _pin(series="8.1", stem="81", ffmpeg="a" * 64, ffprobe="b" * 64, windows=None):
    return {"macos_arm64": _macos(series, stem, ffmpeg, ffprobe), "windows_x64": {"series": windows or series}}


def _earlier_pin(series="8.1", stem="81", ffmpeg="a" * 64, ffprobe="b" * 64):
    macos = _macos(series, stem, ffmpeg, ffprobe)
    del macos["series"]
    return {"series": series, "macos_arm64": macos}


OFFER_90 = _pin("9.0", "9", DIGEST_FFMPEG, DIGEST_FFPROBE)


class TestParseOsxexperts:
    def test_reads_the_apple_silicon_ffmpeg_and_ffprobe(self):
        assert fr.parse_osxexperts(_site_page()) == OFFER_90["macos_arm64"]

    def test_reads_a_patch_release_as_its_major_minor_series(self):
        offer = fr.parse_osxexperts(_site_page(version="9.0.2", stem="902"))
        assert offer == _macos("9.0", "902", DIGEST_FFMPEG, DIGEST_FFPROBE)

    def test_lowercases_the_page_digest(self):
        offer = fr.parse_osxexperts(_site_page())
        assert offer["ffprobe"]["sha256"] == DIGEST_FFPROBE

    def test_missing_tool_fails(self):
        html = _page(_entry("ffmpeg", "9.0", "Apple Silicon", "https://www.osxexperts.net/ffmpeg9arm.zip", "a" * 64))
        with pytest.raises(fr.FfmpegReleaseError, match="no Apple Silicon ffprobe"):
            fr.parse_osxexperts(html)

    def test_only_intel_builds_fail(self):
        html = _page(
            _entry("ffmpeg", "8.0", "Intel", "https://www.osxexperts.net/ffmpeg80intel.zip", "a" * 64),
            _entry("ffprobe", "8.0", "Intel", "https://www.osxexperts.net/ffprobe80intel.zip", "b" * 64),
        )
        with pytest.raises(fr.FfmpegReleaseError, match="no Apple Silicon ffmpeg, ffprobe"):
            fr.parse_osxexperts(html)

    def test_two_apple_silicon_builds_of_one_tool_fail(self):
        html = _site_page() + _entry("ffmpeg", "8.1", "Apple Silicon",
                                     "https://www.osxexperts.net/ffmpeg81arm.zip", "c" * 64)
        with pytest.raises(fr.FfmpegReleaseError, match="more than one Apple Silicon ffmpeg"):
            fr.parse_osxexperts(html)

    @pytest.mark.parametrize("ffmpeg_version, ffprobe_version", [
        ("9.0", "8.1"), ("9.0.1", "9.0.2"), ("9.0", "9.0.0"),
    ])
    def test_different_versions_fail(self, ffmpeg_version, ffprobe_version):
        html = _page(
            _entry("ffmpeg", ffmpeg_version, "Apple Silicon", "https://www.osxexperts.net/ffmpeg9arm.zip", "a" * 64),
            _entry("ffprobe", ffprobe_version, "Apple Silicon", "https://www.osxexperts.net/ffprobe81arm.zip", "b" * 64),
        )
        with pytest.raises(fr.FfmpegReleaseError, match="different versions"):
            fr.parse_osxexperts(html)

    @pytest.mark.parametrize("version", ["9", "9.", "9..0", "9.0.", "9.0..2", "9.0.2.1"])
    def test_malformed_version_fails(self, version):
        with pytest.raises(fr.FfmpegReleaseError, match="not MAJOR.MINOR or MAJOR.MINOR.PATCH"):
            fr.parse_osxexperts(_site_page(version=version))

    def test_digest_is_read_before_the_next_download_only(self):
        html = _page(
            '<a href="https://www.osxexperts.net/ffmpeg9arm.zip" class="btn">Download ffmpeg 9.0 (Apple Silicon)</a>\n',
            _entry("ffprobe", "9.0", "Apple Silicon", "https://www.osxexperts.net/ffprobe9arm.zip", DIGEST_FFPROBE),
        )
        with pytest.raises(fr.FfmpegReleaseError, match="no SHA256 for the Apple Silicon ffmpeg"):
            fr.parse_osxexperts(html)

    @pytest.mark.parametrize("url", [
        "http://www.osxexperts.net/ffmpeg9arm.zip",
        "https://osxexperts.example/ffmpeg9arm.zip",
        "https://www.osxexperts.net/ffmpeg9arm.dmg",
    ])
    def test_download_outside_osxexperts_zip_fails(self, url):
        html = _site_page().replace("https://www.osxexperts.net/ffmpeg9arm.zip", url)
        with pytest.raises(fr.FfmpegReleaseError, match="is not an https://www.osxexperts.net/ zip"):
            fr.parse_osxexperts(html)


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
        (lambda p: p["macos_arm64"]["ffmpeg"].update(url="https://example.com/ffmpeg.zip"), "not an https://"),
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

    def test_a_pin_of_the_earlier_form_is_its_series_on_both_oses(self, tmp_path):
        path = tmp_path / "ffmpeg.json"
        path.write_text(json.dumps(_earlier_pin("9.0", "9", DIGEST_FFMPEG, DIGEST_FFPROBE)), encoding="utf-8")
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
        http_server.add("/ffmpeg9arm.zip", _zip(**{"__MACOSX/._ffmpeg": b"x", "ffmpeg": binary, "ffprobe": b"other"}))
        entry = {"url": http_server.base + "/ffmpeg9arm.zip", "sha256": hashlib.sha256(binary).hexdigest()}
        assert fr.fetch_macos_binary(entry, "ffmpeg") == binary

    def test_zip_with_two_files_of_the_name_fails(self, http_server):
        http_server.add("/ffmpeg9arm.zip", _zip(**{"a/ffmpeg": b"1", "b/ffmpeg": b"2"}))
        entry = {"url": http_server.base + "/ffmpeg9arm.zip", "sha256": "0" * 64}
        with pytest.raises(fr.FfmpegReleaseError, match="2 files named ffmpeg"):
            fr.fetch_macos_binary(entry, "ffmpeg")

    def test_digest_mismatch_fails(self, http_server):
        http_server.add("/ffprobe9arm.zip", _zip(ffprobe=b"changed"))
        entry = {"url": http_server.base + "/ffprobe9arm.zip", "sha256": "0" * 64}
        with pytest.raises(fr.FfmpegReleaseError, match="expected 0{64}"):
            fr.fetch_macos_binary(entry, "ffprobe")


class TestConnectionError:
    def test_names_every_address_with_its_error(self, unreachable_host):
        with pytest.raises(urllib.error.URLError) as raised:
            fr.fetch_osxexperts("https://pin.invalid/")
        assert str(raised.value.reason) == unreachable_host


class TestHttpRateLimit:
    @pytest.mark.parametrize("fetch", ["page", "listing", "ffmpeg", "ffprobe"])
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
        error = urllib.error.HTTPError(fr.OSXEXPERTS_URL, 429, "busy", headers, io.BytesIO())
        calls, waits = [], []
        binary = b"binary"
        payload = _zip(**{fetch: binary}) if fetch in fr.TOOLS else b"{}"

        def open_request(request, timeout):
            calls.append((request.full_url, timeout))
            if len(calls) == 1:
                raise error
            assert error.closed
            return io.BytesIO(payload)

        def run():
            if fetch == "page":
                return fr.fetch_osxexperts()
            if fetch == "listing":
                return fr.fetch_btbn_latest()
            return fr.fetch_macos_binary({"url": f"https://www.osxexperts.net/{fetch}.zip",
                                          "sha256": hashlib.sha256(binary).hexdigest()}, fetch)

        monkeypatch.setattr(fr.network, "urlopen", open_request)
        monkeypatch.setattr("time.time", lambda: 1000)
        monkeypatch.setattr("time.sleep", waits.append)
        if delay is None:
            with pytest.raises(fr.FfmpegReleaseError, match="HTTP 429"):
                run()
            assert len(calls) == 1 and waits == []
        else:
            assert run() == (binary if fetch in fr.TOOLS else "{}" if fetch == "page" else {})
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
        error = urllib.error.HTTPError(fr.OSXEXPERTS_URL, 429, "Too Many Requests",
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
        assert fr._read(fr.OSXEXPERTS_URL, 60, "test-token") == b"page"
        assert waits == [delay]
        assert calls == [(fr.OSXEXPERTS_URL, 60, "Bearer test-token")] * 2
        log = capsys.readouterr().err
        assert fr.OSXEXPERTS_URL in log and "429" in log and "retry" in log
        assert "test-token" not in log

    @pytest.mark.parametrize("retry_after", [None, "", "bad", "-1", "1.5", "61",
                                              pytest.param("9" * 5000, id="oversized-number"),
                                              "Thu, 01 Jan 1970 00:16:45",
                                              formatdate(1061, usegmt=True)])
    def test_invalid_or_long_delay_fails_without_retry(self, monkeypatch, retry_after):
        headers = {} if retry_after is None else {"Retry-After": retry_after}
        error = urllib.error.HTTPError(fr.OSXEXPERTS_URL, 429, "Too Many Requests", headers, io.BytesIO())
        calls = []

        def fail(request, timeout):
            calls.append(request.full_url)
            raise error

        monkeypatch.setattr(fr.network, "urlopen", fail)
        monkeypatch.setattr("time.time", lambda: 1000)
        monkeypatch.setattr("time.sleep", lambda delay: pytest.fail("must not wait"))
        with pytest.raises(fr.FfmpegReleaseError, match="https://www.osxexperts.net/.*429"):
            fr._read(fr.OSXEXPERTS_URL, 60)
        assert calls == [fr.OSXEXPERTS_URL]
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
        with pytest.raises(fr.FfmpegReleaseError, match=f"https://www.osxexperts.net/.*{status}.*Retry-After"):
            fr._read(fr.OSXEXPERTS_URL, 60)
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
            http_server.add("/page", b"recovered")
            return b"busy"

        http_server.add("/page", recover, status=429, headers={"Retry-After": "5"})
        waits = []
        monkeypatch.setattr("time.sleep", waits.append)
        assert fr.fetch_osxexperts(http_server.base + "/page") == "recovered"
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
            "next_version": "1.4.2",
        }

    def test_same_build_does_nothing(self):
        assert fr.plan(OFFER_90, OFFER_90, "1.4.1", "v1.4.1", OFFER_90) == {
            "pin_update": "false", "bump": "false", "series": "9.0", "windows_series": "9.0", "version": "1.4.1",
            "next_version": "",
        }

    def test_the_series_of_each_os(self):
        offer = _pin("9.1", "91", windows="9.0")
        result = fr.plan(OFFER_90, offer, "1.4.1", "v1.4.1", None)
        assert (result["pin_update"], result["bump"], result["series"], result["windows_series"]) == (
            "true", "true", "9.1", "9.0")

    def test_windows_catching_up_is_an_update(self):
        pin = _pin("9.1", "91", windows="9.0")
        result = fr.plan(pin, _pin("9.1", "91"), "1.4.2", "v1.4.2", pin)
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


def _commit(repo, version, pin=None, tag=None):
    (repo / "src" / "__init__.py").write_text(f'__version__ = "{version}"\n', encoding="utf-8")
    paths = ["src/__init__.py"]
    if pin is not None:
        (repo / "build_assets" / "ffmpeg.json").write_text(json.dumps(pin), encoding="utf-8")
        paths.append("build_assets/ffmpeg.json")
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
    def test_the_pin_at_the_tag(self, repo):
        _commit(repo, "1.4.1", pin=_pin(), tag="v1.4.1")
        _commit(repo, "1.4.1", pin=OFFER_90)
        assert fr.released_pin(repo / "build_assets", "v1.4.1", repo / "build_assets" / "ffmpeg.json") == _pin()

    def test_the_pin_as_first_added_after_a_tag_without_it(self, repo):
        _commit(repo, "1.4.1", tag="v1.4.1")
        _commit(repo, "1.4.1", pin=_pin())
        _commit(repo, "1.4.1", pin=OFFER_90)
        _commit(repo, "1.4.1", pin=_pin("9.0", "9", "c" * 64, "d" * 64))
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


class TestDetect:
    def _run(self, repo, tmp_path, page, btbn=None, fetched=None):
        candidate = tmp_path / "candidate.json"
        fetched = [] if fetched is None else fetched
        result = fr.detect(
            repo / "build_assets" / "ffmpeg.json", repo / "src" / "__init__.py", candidate,
            fetch_page=lambda: page,
            fetch_btbn=lambda token: btbn or _btbn("ffmpeg-n9.0-latest-win64-gpl-9.0.zip"),
            fetch_binary=lambda entry, tool: fetched.append((tool, entry["url"])),
        )
        return result, candidate

    @pytest.mark.parametrize("version, stem", [("9.0", "9"), ("9.0.2", "902")])
    def test_new_build_writes_the_candidate(self, repo, tmp_path, version, stem):
        _commit(repo, "1.4.1", pin=_pin(), tag="v1.4.1")
        fetched = []
        result, candidate = self._run(repo, tmp_path, _site_page(version, stem), fetched=fetched)
        assert (result["pin_update"], result["bump"], result["next_version"]) == ("true", "true", "1.4.2")
        assert result["series"] == "9.0"
        assert fr.load_pin(candidate) == _pin("9.0", stem, DIGEST_FFMPEG, DIGEST_FFPROBE)
        assert fetched == [("ffmpeg", f"https://www.osxexperts.net/ffmpeg{stem}arm.zip"),
                           ("ffprobe", f"https://www.osxexperts.net/ffprobe{stem}arm.zip")]

    def test_macos_goes_ahead_while_btbn_lacks_the_series(self, repo, tmp_path, capsys):
        _commit(repo, "1.4.1", pin=_pin(), tag="v1.4.1")
        fetched = []
        result, candidate = self._run(repo, tmp_path, _site_page(), btbn=_btbn("ffmpeg-n8.1-latest-win64-gpl-8.1.zip"),
                                      fetched=fetched)
        assert (result["pin_update"], result["bump"], result["series"], result["windows_series"]) == (
            "true", "true", "9.0", "8.1")
        assert fr.load_pin(candidate) == _pin("9.0", "9", DIGEST_FFMPEG, DIGEST_FFPROBE, windows="8.1")
        assert [tool for tool, _ in fetched] == ["ffmpeg", "ffprobe"]
        assert "no win64 gpl build of the 9.0 series; Windows bundles 8.1" in capsys.readouterr().err

    def test_windows_catches_up_without_fetching_macos(self, repo, tmp_path):
        behind = _pin("9.0", "9", DIGEST_FFMPEG, DIGEST_FFPROBE, windows="8.1")
        _commit(repo, "1.4.2", pin=behind, tag="v1.4.2")
        fetched = []
        result, candidate = self._run(repo, tmp_path, _site_page(), fetched=fetched)
        assert (result["pin_update"], result["bump"], result["next_version"]) == ("true", "true", "1.4.3")
        assert result["windows_series"] == "9.0"
        assert fr.load_pin(candidate) == OFFER_90
        assert fetched == []

    def test_windows_keeps_lagging_without_an_update(self, repo, tmp_path):
        behind = _pin("9.0", "9", DIGEST_FFMPEG, DIGEST_FFPROBE, windows="8.1")
        _commit(repo, "1.4.2", pin=behind, tag="v1.4.2")
        result, candidate = self._run(repo, tmp_path, _site_page(), btbn=_btbn("ffmpeg-n8.1-latest-win64-gpl-8.1.zip"))
        assert (result["pin_update"], result["bump"], result["windows_series"]) == ("false", "false", "8.1")
        assert not candidate.exists()

    def test_windows_moves_to_a_series_between(self, repo, tmp_path, capsys):
        behind = _pin("9.0", "9", DIGEST_FFMPEG, DIGEST_FFPROBE, windows="8.1")
        _commit(repo, "1.4.2", pin=behind, tag="v1.4.2")
        release = _btbn("ffmpeg-n8.1-latest-win64-gpl-8.1.zip", "ffmpeg-n9.0-latest-win64-gpl-9.0.zip")
        result, candidate = self._run(repo, tmp_path, _site_page("9.1", "91"), btbn=release)
        assert (result["pin_update"], result["series"], result["windows_series"]) == ("true", "9.1", "9.0")
        assert fr.load_pin(candidate) == _pin("9.1", "91", DIGEST_FFMPEG, DIGEST_FFPROBE, windows="9.0")
        assert "no win64 gpl build of the 9.1 series; Windows bundles 9.0" in capsys.readouterr().err

    def test_btbn_without_either_series_fails_without_a_candidate(self, repo, tmp_path):
        _commit(repo, "1.4.1", pin=_pin(), tag="v1.4.1")
        with pytest.raises(fr.FfmpegReleaseError,
                           match="no win64 gpl build of the 9.0 series, nor of a series from 8.1 to 9.0"):
            self._run(repo, tmp_path, _site_page(), btbn=_btbn("ffmpeg-n7.1-latest-win64-gpl-7.1.zip"))
        assert not (tmp_path / "candidate.json").exists()

    def test_a_pin_of_the_earlier_form_with_the_pages_build_is_unchanged(self, repo, tmp_path):
        earlier = _earlier_pin("9.0", "9", DIGEST_FFMPEG, DIGEST_FFPROBE)
        _commit(repo, "1.4.1", pin=earlier, tag="v1.4.1")
        _commit(repo, "1.4.1", pin=OFFER_90)
        fetched = []
        result, candidate = self._run(repo, tmp_path, _site_page(), fetched=fetched)
        assert (result["pin_update"], result["bump"]) == ("false", "false")
        assert not candidate.exists()
        assert fetched == []

    def test_pin_landed_after_the_release_resumes_the_bump(self, repo, tmp_path):
        _commit(repo, "1.4.1", pin=_pin(), tag="v1.4.1")
        _commit(repo, "1.4.1", pin=OFFER_90)
        fetched = []
        result, candidate = self._run(repo, tmp_path, _site_page(), fetched=fetched)
        assert (result["pin_update"], result["bump"], result["next_version"]) == ("false", "true", "1.4.2")
        assert not candidate.exists()
        assert fetched == []

    def test_pin_updated_after_its_introduction_resumes_the_bump(self, repo, tmp_path):
        _commit(repo, "1.4.1", tag="v1.4.1")
        _commit(repo, "1.4.1", pin=_pin())
        _commit(repo, "1.4.1", pin=OFFER_90)
        fetched = []
        result, candidate = self._run(repo, tmp_path, _site_page(), fetched=fetched)
        assert (result["pin_update"], result["bump"], result["next_version"]) == ("false", "true", "1.4.2")
        assert not candidate.exists()
        assert fetched == []

    def test_introduced_pin_alone_does_not_bump(self, repo, tmp_path):
        _commit(repo, "1.4.1", tag="v1.4.1")
        _commit(repo, "1.4.1", pin=OFFER_90)
        result, _ = self._run(repo, tmp_path, _site_page())
        assert (result["pin_update"], result["bump"], result["next_version"]) == ("false", "false", "")

    def test_new_build_after_the_introduction_bumps(self, repo, tmp_path):
        _commit(repo, "1.4.1", tag="v1.4.1")
        _commit(repo, "1.4.1", pin=_pin())
        result, candidate = self._run(repo, tmp_path, _site_page())
        assert (result["pin_update"], result["bump"], result["next_version"]) == ("true", "true", "1.4.2")
        assert fr.load_pin(candidate) == OFFER_90

    def test_pin_landed_with_the_bump_pending_does_not_bump_again(self, repo, tmp_path):
        _commit(repo, "1.4.1", pin=_pin(), tag="v1.4.1")
        _commit(repo, "1.4.1", pin=OFFER_90)
        _commit(repo, "1.4.2")
        bump = _rev(repo)
        result, _ = self._run(repo, tmp_path, _site_page())
        assert (result["pin_update"], result["bump"], result["next_version"]) == ("false", "false", "")
        assert result["release_sha"] == bump

    def test_bump_that_never_got_its_tag_is_released_after_later_merges(self, repo, tmp_path):
        _commit(repo, "1.4.1", pin=OFFER_90, tag="v1.4.1")
        _commit(repo, "1.4.2")
        bump = _rev(repo)
        _note(repo, "a merge after the bump")
        result, _ = self._run(repo, tmp_path, _site_page())
        assert (result["pin_update"], result["bump"], result["release_sha"]) == ("false", "false", bump)

    def test_released_version_has_no_pending_release(self, repo, tmp_path):
        _commit(repo, "1.4.1", pin=OFFER_90, tag="v1.4.1")
        _note(repo, "later")
        result, _ = self._run(repo, tmp_path, _site_page())
        assert result["release_sha"] == ""

    def test_unchanged_page_writes_nothing(self, repo, tmp_path):
        _commit(repo, "1.4.1", pin=OFFER_90, tag="v1.4.1")
        fetched = []
        result, candidate = self._run(repo, tmp_path, _site_page(), fetched=fetched)
        assert (result["pin_update"], result["bump"]) == ("false", "false")
        assert not candidate.exists()
        assert fetched == []

    def test_main_appends_github_output(self, repo, tmp_path, monkeypatch, capsys):
        _commit(repo, "1.4.1", pin=OFFER_90, tag="v1.4.1")
        monkeypatch.setattr(fr, "fetch_osxexperts", lambda: _site_page())
        monkeypatch.setattr(fr, "fetch_btbn_latest", lambda token: _btbn("ffmpeg-n9.0-latest-win64-gpl-9.0.zip"))
        output = tmp_path / "github_output"
        output.write_text("earlier=1\n", encoding="utf-8")
        code = fr.main(["detect", "--pin", str(repo / "build_assets" / "ffmpeg.json"),
                        "--version-file", str(repo / "src" / "__init__.py"),
                        "--candidate", str(tmp_path / "candidate.json"), "--github-output", str(output)])
        assert code == 0
        lines = ("pin_update=false\nbump=false\nseries=9.0\nwindows_series=9.0\nversion=1.4.1\nnext_version=\n"
                 "release_sha=\n")
        assert capsys.readouterr().out == lines
        assert output.read_text(encoding="utf-8") == "earlier=1\n" + lines

    def test_main_reports_errors_with_exit_1(self, repo, tmp_path, monkeypatch, capsys):
        _commit(repo, "1.4.1", pin=OFFER_90, tag="v1.4.1")
        monkeypatch.setattr(fr, "fetch_osxexperts", lambda: "<html></html>")
        code = fr.main(["detect", "--pin", str(repo / "build_assets" / "ffmpeg.json"),
                        "--version-file", str(repo / "src" / "__init__.py"),
                        "--candidate", str(tmp_path / "candidate.json")])
        assert code == 1
        assert "error: osxexperts.net offers no Apple Silicon ffmpeg, ffprobe" in capsys.readouterr().err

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
        assert calls == [fr.OSXEXPERTS_URL] * 2 and waits == [5]
        assert not candidate.exists()
        assert output.read_text(encoding="utf-8") == "earlier=1\n"
        captured = capsys.readouterr()
        assert captured.out == ""
        assert f"error: {fr.OSXEXPERTS_URL}: HTTP 429" in captured.err

    def test_main_reports_a_host_that_accepts_no_connection_with_exit_3(self, repo, tmp_path, monkeypatch, capsys,
                                                                          unreachable_host):
        _commit(repo, "1.4.1", pin=OFFER_90, tag="v1.4.1")
        monkeypatch.setattr(fr, "fetch_osxexperts", lambda: fr._read("https://pin.invalid/", 60).decode())
        code = fr.main(["detect", "--pin", str(repo / "build_assets" / "ffmpeg.json"),
                        "--version-file", str(repo / "src" / "__init__.py"),
                        "--candidate", str(tmp_path / "candidate.json")])
        assert code == fr.EXIT_UNREACHABLE == 3
        assert f"error: <urlopen error {unreachable_host}>" in capsys.readouterr().err

    @pytest.mark.parametrize("error", [urllib.error.URLError(TimeoutError("timed out")), TimeoutError("timed out"),
                                       urllib.error.HTTPError("https://pin.invalid/", 503, "busy", {}, None)])
    def test_main_reports_other_os_errors_with_exit_1(self, repo, tmp_path, monkeypatch, capsys, error):
        _commit(repo, "1.4.1", pin=OFFER_90, tag="v1.4.1")

        def fail():
            raise error

        monkeypatch.setattr(fr, "fetch_osxexperts", fail)
        code = fr.main(["detect", "--pin", str(repo / "build_assets" / "ffmpeg.json"),
                        "--version-file", str(repo / "src" / "__init__.py"),
                        "--candidate", str(tmp_path / "candidate.json")])
        assert code == 1
        assert "error: " in capsys.readouterr().err
