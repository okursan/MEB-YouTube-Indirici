"""EngineManager birim testleri (streaming ZIP çıkarma ve sürüm eşleştirme)."""

from __future__ import annotations

import hashlib
import tempfile
import threading
import unittest
import zipfile
from pathlib import Path

from meb_ytd.config import AppPaths
from meb_ytd.core.engine_manager import (
    EngineManager,
    is_version_newer,
    parse_github_release_tag_from_url,
    parse_http_last_modified_date,
    parse_local_engine_version,
    parse_sha256_sums,
)
from meb_ytd.domain.exceptions import DownloadCancelledError, EngineInstallError, NetworkError


class _FakeHttpClient:
    def __init__(
        self,
        json_payload: dict | None = None,
        zip_entries: dict[str, bytes] | None = None,
        text_payload: str | None = None,
        text_error: Exception | None = None,
        redirect_map: dict[str, str] | None = None,
        headers_map: dict[str, dict[str, str]] | None = None,
    ) -> None:
        self.json_payload = json_payload or {}
        self.zip_entries = zip_entries or {}
        if text_payload is None:
            default_hash = hashlib.sha256(b"FAKE_YTDLP_BINARY").hexdigest()
            self.text_payload = f"{default_hash}  yt-dlp.exe\n"
        else:
            self.text_payload = text_payload
        self.text_error = text_error
        self.redirect_map = redirect_map or {}
        self.headers_map = headers_map or {}
        self.downloaded_urls: list[str] = []
        self.seen_expected_sha256: list[str | None] = []

    def fetch_json(self, url: str, timeout: int = 20) -> dict:
        return self.json_payload

    def fetch_text(self, url: str, timeout: int = 20) -> str:
        if self.text_error is not None:
            raise self.text_error
        return self.text_payload or ""

    def resolve_redirect_url(self, url: str, timeout: int = 12) -> str:
        return self.redirect_map.get(url, url)

    def head_headers(self, url: str, timeout: int = 12) -> dict[str, str]:
        return self.headers_map.get(url, {})

    def download_to_file(
        self,
        url: str,
        destination: Path,
        *,
        timeout: int = 120,
        expected_sha256: str | None = None,
        progress_cb=None,
        cancel_event=None,
        **_kwargs,
    ) -> str:
        if cancel_event and cancel_event.is_set():
            raise DownloadCancelledError("cancelled")
        self.downloaded_urls.append(url)
        self.seen_expected_sha256.append(expected_sha256)
        destination.parent.mkdir(parents=True, exist_ok=True)
        if url.endswith(".zip"):
            with zipfile.ZipFile(destination, "w") as zf:
                for name, data in self.zip_entries.items():
                    zf.writestr(name, data)
        else:
            payload = b"FAKE_YTDLP_BINARY"
            actual = hashlib.sha256(payload).hexdigest()
            if expected_sha256 and actual.lower() != expected_sha256.lower():
                raise NetworkError("SHA-256 uyuşmazlığı")
            destination.write_bytes(payload)
        if progress_cb:
            progress_cb(100.0, 100, 100)
        return hashlib.sha256(destination.read_bytes()).hexdigest()


class TestEngineManager(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        self.paths = AppPaths.resolve(base_dir=self.root, force_portable=True)
        self.paths.ensure_directories()

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def test_download_and_extract_zip_places_binaries_atomically(self) -> None:
        http = _FakeHttpClient(
            zip_entries={
                "ffmpeg-master/bin/ffmpeg.exe": b"FFMPEG_BIN",
                "ffmpeg-master/bin/ffprobe.exe": b"FFPROBE_BIN",
            }
        )
        manager = EngineManager(
            self.paths,
            http,  # type: ignore[arg-type]
            binary_verifier=lambda _p: (True, "ok"),
            windows_build_provider=lambda: 19045,
        )
        placed = manager.update_ffmpeg()
        self.assertEqual(len(placed), 2)
        self.assertEqual((self.paths.bin_dir / "ffmpeg.exe").read_bytes(), b"FFMPEG_BIN")
        self.assertEqual((self.paths.bin_dir / "ffprobe.exe").read_bytes(), b"FFPROBE_BIN")

    def test_missing_entry_in_zip_raises_engine_install_error(self) -> None:
        http = _FakeHttpClient(zip_entries={"wrong.txt": b"nope"})
        manager = EngineManager(self.paths, http)  # type: ignore[arg-type]
        with self.assertRaises(EngineInstallError):
            manager.update_deno()

    def test_update_chromedriver_matches_installed_chrome_major(self) -> None:
        http = _FakeHttpClient(
            json_payload={
                "versions": [
                    {"version": "136.0.7103.49"},
                    {"version": "135.0.7049.84"},
                    {"version": "134.0.6998.165"},
                ]
            },
            zip_entries={"chromedriver-win64/chromedriver.exe": b"DRIVER_135"},
        )
        manager = EngineManager(self.paths, http)  # type: ignore[arg-type]
        version = manager.update_chromedriver(chrome_major_override="135")
        self.assertEqual(version, "135.0.7049.84")
        self.assertIn("135.0.7049.84", http.downloaded_urls[0])
        self.assertEqual(self.paths.chromedriver_path.read_bytes(), b"DRIVER_135")

    def test_update_ytdlp_binary_and_cancellation(self) -> None:
        http = _FakeHttpClient()
        manager = EngineManager(self.paths, http)  # type: ignore[arg-type]
        path = manager.update_ytdlp_binary()
        self.assertEqual(path.read_bytes(), b"FAKE_YTDLP_BINARY")

        cancel = threading.Event()
        cancel.set()
        with self.assertRaises(DownloadCancelledError):
            manager.update_ytdlp_binary(cancel_event=cancel)

    def test_install_missing_engines_includes_ytdlp_exe(self) -> None:
        # Sadece yt-dlp.exe eksik olacak şekilde diğer motorları yerleştir
        for name in ("chromedriver.exe", "deno.exe", "ffmpeg.exe", "ffprobe.exe"):
            (self.paths.bin_dir / name).write_bytes(b"OK")

        http = _FakeHttpClient()
        manager = EngineManager(
            self.paths,
            http,  # type: ignore[arg-type]
            binary_verifier=lambda _p: (True, "ok"),
            windows_build_provider=lambda: 19045,
        )
        self.assertEqual(manager.get_missing_required(), ["yt-dlp.exe"])

        results = manager.install_missing_engines()
        self.assertEqual(results, {"yt-dlp.exe": True})
        self.assertEqual(manager.get_missing_required(), [])
        self.assertTrue(self.paths.ytdlp_exe_path.exists())

    def test_update_ytdlp_binary_verifies_sha256_and_handles_missing_sums(self) -> None:
        good_hash = hashlib.sha256(b"FAKE_YTDLP_BINARY").hexdigest()
        sums_text = f"{'a' * 64}  yt-dlp_linux\n{good_hash}  yt-dlp.exe\n"
        self.assertEqual(parse_sha256_sums(sums_text, "yt-dlp.exe"), good_hash)

        http_ok = _FakeHttpClient(text_payload=sums_text)
        manager_ok = EngineManager(self.paths, http_ok)  # type: ignore[arg-type]
        manager_ok.update_ytdlp_binary()
        self.assertEqual(http_ok.seen_expected_sha256, [good_hash])

        # Yanlış özet NetworkError fırlatmalı
        bad_sums = f"{'0' * 64}  yt-dlp.exe\n"
        http_bad = _FakeHttpClient(text_payload=bad_sums)
        manager_bad = EngineManager(self.paths, http_bad)  # type: ignore[arg-type]
        with self.assertRaises(NetworkError):
            manager_bad.update_ytdlp_binary()

        # SHA2-256SUMS erişilemezse veya boşsa varsayılan olarak fail-closed reddedilmeli
        http_fallback = _FakeHttpClient(text_error=NetworkError("blocked"))
        manager_fb = EngineManager(self.paths, http_fallback)  # type: ignore[arg-type]
        with self.assertRaises(NetworkError):
            manager_fb.update_ytdlp_binary()
        self.assertEqual(http_fallback.seen_expected_sha256, [])

        # Açık allow_unverified=True ile devam edebilmeli
        path = manager_fb.update_ytdlp_binary(allow_unverified=True)
        self.assertTrue(path.exists())
        self.assertEqual(http_fallback.seen_expected_sha256, [None])

    def test_version_parsers_and_comparison(self) -> None:
        self.assertEqual(
            parse_local_engine_version(
                "chromedriver.exe", "ChromeDriver 159.0.8154.113 (abc)"
            ),
            "159.0.8154.113",
        )
        self.assertEqual(
            parse_local_engine_version(
                "deno.exe", "deno 2.9.10 (stable, release, x86_64-pc-windows-msvc)"
            ),
            "2.9.10",
        )
        self.assertEqual(
            parse_local_engine_version(
                "ffmpeg.exe",
                "ffmpeg version N-130956-g65a7c554fe-20261220 Copyright (c) 2000-2026",
            ),
            "2026-12-20",
        )
        self.assertEqual(
            parse_local_engine_version(
                "ffmpeg.exe",
                "ffmpeg version 7.1.1-essentials_build-www.gyan.dev Copyright (c) 2000-2025",
            ),
            "7.1.1",
        )
        self.assertEqual(
            parse_local_engine_version(
                "ffmpeg.exe",
                "ffmpeg version 2025-03-12-git-abc123 Copyright (c) 2000-2025",
            ),
            "2025-03-12",
        )
        self.assertEqual(
            parse_local_engine_version("yt-dlp.exe", "2026.12.12\n"),
            "2026.12.12",
        )
        self.assertEqual(
            parse_github_release_tag_from_url("https://github.com/denoland/deno/releases/tag/v2.9.12"),
            "2.9.12",
        )
        self.assertEqual(
            parse_github_release_tag_from_url("https://github.com/yt-dlp/yt-dlp/releases/tag/2026.12.25"),
            "2026.12.25",
        )
        self.assertEqual(
            parse_http_last_modified_date("Sat, 26 Dec 2026 10:15:00 GMT"),
            "2026-12-26",
        )

        self.assertTrue(is_version_newer("2026.12.12", "2026.12.25"))
        self.assertFalse(is_version_newer("2026.12.25", "2026.12.25"))
        self.assertFalse(is_version_newer("2.10.0", "2.9.10"))
        self.assertTrue(is_version_newer("2.9.10", "2.10.0"))
        self.assertTrue(is_version_newer("2026-12-20", "2026-12-26"))
        self.assertFalse(is_version_newer("", "2026.12.25"))

    def test_check_all_versions_and_update_outdated_engines(self) -> None:
        from meb_ytd.config import (
            DENO_RELEASES_LATEST_URL,
            FFMPEG_WINDOWS_ZIP_URL,
            YTDLP_RELEASES_LATEST_URL,
        )

        # Tüm motorları mevcut yapalım
        for name in ("chromedriver.exe", "deno.exe", "ffmpeg.exe", "ffprobe.exe", "yt-dlp.exe"):
            (self.paths.bin_dir / name).write_bytes(b"OLD")

        fake_outputs = {
            "chromedriver.exe": "ChromeDriver 135.0.7049.84 (rev)",
            "deno.exe": "deno 2.9.10 (stable)",
            "ffmpeg.exe": "ffmpeg version N-130956-g111-20261220 Copyright",
            "ffprobe.exe": "ffprobe version N-130956-g111-20261220 Copyright",
            "yt-dlp.exe": "2026.12.12",
        }
        http = _FakeHttpClient(
            json_payload={"versions": [{"version": "135.0.7049.84"}]},
            zip_entries={"deno.exe": b"NEW_DENO"},
            redirect_map={
                DENO_RELEASES_LATEST_URL: "https://github.com/denoland/deno/releases/tag/v2.9.12",
                YTDLP_RELEASES_LATEST_URL: "https://github.com/yt-dlp/yt-dlp/releases/tag/2026.12.25",
            },
            headers_map={
                FFMPEG_WINDOWS_ZIP_URL: {"last-modified": "Sun, 20 Dec 2026 08:00:00 GMT"},
            },
        )
        manager = EngineManager(
            self.paths,
            http,  # type: ignore[arg-type]
            version_runner=lambda cmd: fake_outputs[Path(cmd[0]).name],
            binary_verifier=lambda _p: (True, "ok"),
            windows_build_provider=lambda: 19045,
        )
        statuses = manager.check_all_versions(include_online=True, chrome_major_override="135")
        by_name = {s.name: s for s in statuses}

        self.assertFalse(by_name["chromedriver.exe"].update_available)
        self.assertFalse(by_name["ffmpeg.exe"].update_available)
        self.assertTrue(by_name["deno.exe"].update_available)
        self.assertEqual(by_name["deno.exe"].installed_version, "2.9.10")
        self.assertEqual(by_name["deno.exe"].latest_version, "2.9.12")
        self.assertTrue(by_name["yt-dlp.exe"].update_available)

        # Sadece güncel olmayan deno.exe ve yt-dlp.exe güncellenmeli
        results = manager.update_outdated_engines(statuses)
        self.assertEqual(results, {"deno.exe": True, "yt-dlp.exe": True})
        self.assertEqual((self.paths.bin_dir / "deno.exe").read_bytes(), b"NEW_DENO")
        self.assertEqual((self.paths.bin_dir / "yt-dlp.exe").read_bytes(), b"FAKE_YTDLP_BINARY")

    def test_zero_byte_binary_treated_as_missing_and_empty_zip_entry_rejected(self) -> None:
        zero_ffmpeg = self.paths.bin_dir / "ffmpeg.exe"
        zero_ffmpeg.write_bytes(b"")

        manager = EngineManager(
            self.paths,
            _FakeHttpClient(),  # type: ignore[arg-type]
            binary_verifier=lambda _p: (True, "ok"),
            windows_build_provider=lambda: 19045,
        )
        self.assertIn("ffmpeg.exe", manager.get_missing_required())
        statuses = {st.name: st for st in manager.list_statuses()}
        self.assertFalse(statuses["ffmpeg.exe"].exists)
        self.assertEqual(statuses["ffmpeg.exe"].size_bytes, 0)

        empty_http = _FakeHttpClient(zip_entries={"ffmpeg-master/bin/ffmpeg.exe": b""})
        empty_mgr = EngineManager(
            self.paths,
            empty_http,  # type: ignore[arg-type]
            binary_verifier=lambda _p: (True, "ok"),
            windows_build_provider=lambda: 19045,
        )
        with self.assertRaises(EngineInstallError):
            empty_mgr.update_ffmpeg(("ffmpeg.exe",))
        self.assertFalse(zero_ffmpeg.with_suffix(".exe.tmp").exists())

    def test_legacy_windows_uses_compatible_ffmpeg_and_skips_btbn_update(self) -> None:
        from meb_ytd.config import (
            FFMPEG_LEGACY_WINDOWS_VERSION,
            FFMPEG_LEGACY_WINDOWS_ZIP_URL,
            FFMPEG_WINDOWS_ZIP_URL,
        )

        http = _FakeHttpClient(
            zip_entries={
                "ffmpeg-7.1.1-essentials_build/bin/ffmpeg.exe": b"FFMPEG_711",
                "ffmpeg-7.1.1-essentials_build/bin/ffprobe.exe": b"FFPROBE_711",
            },
            headers_map={
                FFMPEG_WINDOWS_ZIP_URL: {"last-modified": "Tue, 29 Dec 2026 08:00:00 GMT"},
            },
        )
        manager = EngineManager(
            self.paths,
            http,  # type: ignore[arg-type]
            version_runner=lambda cmd: (
                "ffmpeg version 7.1.1-essentials_build-www.gyan.dev Copyright"
                if Path(cmd[0]).name == "ffmpeg.exe"
                else "ffprobe version 7.1.1-essentials_build-www.gyan.dev Copyright"
            ),
            binary_verifier=lambda _p: (True, "ok"),
            windows_build_provider=lambda: 14393,
        )
        self.assertTrue(manager.should_use_legacy_ffmpeg())
        manager.update_ffmpeg()
        self.assertEqual(http.downloaded_urls, [FFMPEG_LEGACY_WINDOWS_ZIP_URL])
        self.assertEqual((self.paths.bin_dir / "ffmpeg.exe").read_bytes(), b"FFMPEG_711")

        latest = manager.fetch_latest_versions()
        self.assertEqual(latest["ffmpeg.exe"], FFMPEG_LEGACY_WINDOWS_VERSION)
        self.assertEqual(latest["ffprobe.exe"], FFMPEG_LEGACY_WINDOWS_VERSION)

        statuses = {st.name: st for st in manager.check_all_versions(include_online=True)}
        self.assertEqual(statuses["ffmpeg.exe"].installed_version, "7.1.1")
        self.assertFalse(statuses["ffmpeg.exe"].update_available)
        self.assertTrue(statuses["ffmpeg.exe"].runnable)

    def test_unrunnable_latest_ffmpeg_falls_back_to_legacy_and_latches(self) -> None:
        from meb_ytd.config import (
            FFMPEG_LEGACY_WINDOWS_ZIP_URL,
            FFMPEG_WINDOWS_ZIP_URL,
        )

        http = _FakeHttpClient(
            zip_entries={
                "ffmpeg-master/bin/ffmpeg.exe": b"FFMPEG_BIN",
                "ffmpeg-master/bin/ffprobe.exe": b"FFPROBE_BIN",
            }
        )
        calls: list[str] = []

        def _verify_once(path: Path) -> tuple[bool, str]:
            calls.append(path.name)
            # İlk denemede (BtbN) başarısız, yedek 7.1.1 denemesinde başarılı
            if len(calls) == 1:
                return (False, "Giriş noktası bulunamadı (0xC0000139)")
            return (True, "ok")

        manager = EngineManager(
            self.paths,
            http,  # type: ignore[arg-type]
            binary_verifier=_verify_once,
            windows_build_provider=lambda: 19045,
        )
        manager.update_ffmpeg()
        self.assertEqual(
            http.downloaded_urls,
            [FFMPEG_WINDOWS_ZIP_URL, FFMPEG_LEGACY_WINDOWS_ZIP_URL],
        )
        self.assertTrue(manager.should_use_legacy_ffmpeg())

        # Hem güncel hem uyumlu sürüm başarısız olursa EngineInstallError fırlatmalı
        http_fail = _FakeHttpClient(
            zip_entries={
                "ffmpeg-master/bin/ffmpeg.exe": b"BAD",
                "ffmpeg-master/bin/ffprobe.exe": b"BAD",
            }
        )
        manager_fail = EngineManager(
            self.paths,
            http_fail,  # type: ignore[arg-type]
            binary_verifier=lambda _p: (False, "Giriş noktası bulunamadı (0xC0000139)"),
            windows_build_provider=lambda: 19045,
        )
        with self.assertRaises(EngineInstallError) as ctx:
            manager_fail.update_ffmpeg()
        self.assertIn("7.1.1", str(ctx.exception))

    def test_unrunnable_existing_ffmpeg_is_repaired_by_missing_and_outdated_checks(self) -> None:
        from meb_ytd.config import FFMPEG_LEGACY_WINDOWS_ZIP_URL

        for name in ("chromedriver.exe", "deno.exe", "ffmpeg.exe", "ffprobe.exe", "yt-dlp.exe"):
            (self.paths.bin_dir / name).write_bytes(b"BAD_OLD")

        state = {"fixed": False}

        def _verifier(_path: Path) -> tuple[bool, str]:
            if state["fixed"]:
                return (True, "ok")
            return (False, "Giriş noktası bulunamadı (0xC0000139)")

        class _RepairHttp(_FakeHttpClient):
            def download_to_file(self, url: str, destination: Path, **kwargs) -> str:
                res = super().download_to_file(url, destination, **kwargs)
                state["fixed"] = True
                return res

        http = _RepairHttp(
            zip_entries={
                "ffmpeg-7.1.1/bin/ffmpeg.exe": b"GOOD_FFMPEG",
                "ffmpeg-7.1.1/bin/ffprobe.exe": b"GOOD_FFPROBE",
            }
        )
        manager = EngineManager(
            self.paths,
            http,  # type: ignore[arg-type]
            binary_verifier=_verifier,
            windows_build_provider=lambda: 14393,
        )
        missing = manager.get_missing_required(check_runnable=True)
        self.assertEqual(missing, ["ffmpeg.exe", "ffprobe.exe"])
        self.assertEqual(manager.get_missing_required(check_runnable=False), [])

        results = manager.install_missing_engines()
        self.assertEqual(results, {"ffmpeg.exe": True, "ffprobe.exe": True})
        self.assertEqual(http.downloaded_urls, [FFMPEG_LEGACY_WINDOWS_ZIP_URL])
        self.assertEqual(manager.get_missing_required(check_runnable=True), [])

        # update_outdated_engines da runnable=False olan ikiliyi onarmalı
        state["fixed"] = False
        http.downloaded_urls.clear()
        statuses = manager.check_all_versions(include_online=True)
        by_name = {s.name: s for s in statuses}
        self.assertFalse(by_name["ffmpeg.exe"].runnable)
        self.assertIn("0xC0000139", by_name["ffmpeg.exe"].error_detail)
        repair_results = manager.update_outdated_engines(statuses)
        self.assertEqual(repair_results, {"ffmpeg.exe": True, "ffprobe.exe": True})
        self.assertEqual(http.downloaded_urls, [FFMPEG_LEGACY_WINDOWS_ZIP_URL])


if __name__ == "__main__":
    unittest.main()
