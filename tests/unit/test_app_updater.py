"""AppUpdater (GitHub Releases otomatik uygulama güncelleyici) birim testleri."""

from __future__ import annotations

import hashlib
import tempfile
import threading
import unittest
from pathlib import Path, PureWindowsPath
from unittest import mock

from meb_ytd.config import AppPaths
from meb_ytd.core.app_updater import (
    AppUpdater,
    build_clean_relaunch_env,
    build_release_asset_urls,
    build_windows_updater_script,
    extract_raw_release_tag,
    resolve_update_target_exe,
)
from meb_ytd.domain.exceptions import DownloadCancelledError, NetworkError


class _FakeUpdaterHttp:
    def __init__(
        self,
        *,
        redirect_url: str = "https://github.com/okursan/MEB-YouTube-Indirici/releases/tag/v2.1.4",
        payload: bytes = b"FAKE_NEW_EXE_BYTES",
        sums_text: str | None = None,
        sums_error: Exception | None = None,
    ) -> None:
        self.redirect_url = redirect_url
        self.payload = payload
        self.sums_text = sums_text
        self.sums_error = sums_error
        self.seen_expected_sha256: list[str | None] = []
        self.downloaded_urls: list[str] = []
        self.fetch_text_calls = 0

    def resolve_redirect_url(self, url: str, timeout: int = 12) -> str:
        return self.redirect_url

    def fetch_text(self, url: str, timeout: int = 15) -> str:
        self.fetch_text_calls += 1
        if self.sums_error is not None:
            raise self.sums_error
        return self.sums_text or ""

    def download_to_file(
        self,
        url: str,
        destination: Path,
        *,
        timeout: int = 180,
        expected_sha256: str | None = None,
        progress_cb=None,
        cancel_event=None,
        **_kwargs,
    ) -> str:
        if cancel_event and cancel_event.is_set():
            raise DownloadCancelledError("cancelled")
        self.downloaded_urls.append(url)
        self.seen_expected_sha256.append(expected_sha256)
        actual = hashlib.sha256(self.payload).hexdigest()
        if expected_sha256 and actual.lower() != expected_sha256.lower():
            raise NetworkError("SHA-256 uyuşmazlığı")
        destination.parent.mkdir(parents=True, exist_ok=True)
        destination.write_bytes(self.payload)
        if progress_cb:
            progress_cb(100.0, len(self.payload), len(self.payload))
        return actual


class TestAppUpdater(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        self.paths = AppPaths.resolve(base_dir=self.root, force_portable=True)
        self.paths.ensure_directories()

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def test_build_release_asset_urls_and_raw_tag(self) -> None:
        self.assertEqual(
            extract_raw_release_tag("https://github.com/okursan/MEB-YouTube-Indirici/releases/tag/v2.1.4"),
            "v2.1.4",
        )
        exe_name, exe_url, sums_url = build_release_asset_urls("v2.1.4")
        self.assertEqual(exe_name, "MEB-YouTube-Indirici-v2.1.4.exe")
        self.assertTrue(exe_url.endswith("/v2.1.4/MEB-YouTube-Indirici-v2.1.4.exe"))
        self.assertTrue(sums_url.endswith("/v2.1.4/SHA256SUMS.txt"))

        exe_name2, _, _ = build_release_asset_urls("v2.2.0")
        self.assertEqual(exe_name2, "MEB-YouTube-Indirici-v2.2.exe")

    def test_check_for_update_detects_newer_and_up_to_date(self) -> None:
        http = _FakeUpdaterHttp(
            redirect_url="https://github.com/okursan/MEB-YouTube-Indirici/releases/tag/v2.1.4"
        )
        updater_old = AppUpdater(self.paths, http, current_version="2.1.3")  # type: ignore[arg-type]
        info = updater_old.check_for_update()
        self.assertTrue(info.update_available)
        self.assertEqual(info.latest_version, "2.1.4")
        self.assertEqual(info.tag_name, "v2.1.4")

        updater_same = AppUpdater(self.paths, http, current_version="2.1.4")  # type: ignore[arg-type]
        self.assertFalse(updater_same.check_for_update().update_available)

        http_bad = _FakeUpdaterHttp(
            redirect_url="https://github.com/okursan/MEB-YouTube-Indirici/releases"
        )
        updater_bad = AppUpdater(self.paths, http_bad, current_version="2.1.3")  # type: ignore[arg-type]
        with self.assertRaises(NetworkError):
            updater_bad.check_for_update()

    def test_download_update_verifies_sha256_in_frozen_and_source_modes(self) -> None:
        payload = b"MEB_YTD_NEW_RELEASE_EXE"
        good_sha = hashlib.sha256(payload).hexdigest()
        sums = f"{good_sha}  MEB-YouTube-Indirici-v2.1.4.exe\n"

        # 1) Frozen (tek-dosya EXE) + yazılabilir klasör -> yeni sürüm adıyla .exe.update indirilir ve self-replace=True
        fake_exe = self.root / "MEB-YouTube-Indirici-v2.1.3.exe"
        fake_exe.write_bytes(b"OLD_EXE")
        http_ok = _FakeUpdaterHttp(payload=payload, sums_text=sums)
        updater_frozen = AppUpdater(
            self.paths,
            http_ok,  # type: ignore[arg-type]
            current_version="2.1.3",
            is_frozen=True,
            executable_path=fake_exe,
        )
        info = updater_frozen.check_for_update()
        dest, will_replace = updater_frozen.download_update(info)
        self.assertTrue(will_replace)
        self.assertEqual(dest, self.root / "MEB-YouTube-Indirici-v2.1.4.exe.update")
        self.assertEqual(dest.read_bytes(), payload)
        self.assertEqual(http_ok.seen_expected_sha256, [good_sha])

        # 2) Kaynak kod (run.bat) modu -> default_downloads_dir altına indirilir ve self-replace=False
        updater_src = AppUpdater(
            self.paths,
            http_ok,  # type: ignore[arg-type]
            current_version="2.1.3",
            is_frozen=False,
            executable_path=Path("python.exe"),
        )
        dest_src, will_replace_src = updater_src.download_update(info)
        self.assertFalse(will_replace_src)
        self.assertEqual(dest_src, self.paths.default_downloads_dir / info.exe_filename)
        self.assertTrue(dest_src.exists())

        # 3) Yanlış SHA-256 reddedilmeli
        bad_sums = f"{'0' * 64}  MEB-YouTube-Indirici-v2.1.4.exe\n"
        http_bad = _FakeUpdaterHttp(payload=payload, sums_text=bad_sums)
        updater_bad = AppUpdater(
            self.paths,
            http_bad,  # type: ignore[arg-type]
            current_version="2.1.3",
            is_frozen=False,
        )
        with self.assertRaises(NetworkError):
            updater_bad.download_update(info)

        # 4) SHA256SUMS.txt erişilemezse varsayılan olarak fail-closed reddedilmeli
        http_nosums = _FakeUpdaterHttp(payload=payload, sums_error=NetworkError("blocked"))
        updater_fb = AppUpdater(
            self.paths,
            http_nosums,  # type: ignore[arg-type]
            current_version="2.1.3",
            is_frozen=False,
        )
        with self.assertRaises(NetworkError):
            updater_fb.download_update(info)
        self.assertEqual(http_nosums.seen_expected_sha256, [])

        # Açıkça allow_unverified=True verilirse devam edebilmeli
        dest_fb, _ = updater_fb.download_update(info, allow_unverified=True)
        self.assertTrue(dest_fb.exists())
        self.assertEqual(http_nosums.seen_expected_sha256, [None])

        # 5) İptal kontrolü SHA256SUMS.txt indirilmeden önce tetiklenmeli
        http_cancel = _FakeUpdaterHttp(payload=payload, sums_text=sums)
        updater_cancel = AppUpdater(
            self.paths,
            http_cancel,  # type: ignore[arg-type]
            current_version="2.1.3",
            is_frozen=False,
        )
        cancel = threading.Event()
        cancel.set()
        with self.assertRaises(DownloadCancelledError):
            updater_cancel.download_update(info, cancel_event=cancel)
        self.assertEqual(http_cancel.fetch_text_calls, 0)

    def test_resolve_target_exe_and_clean_relaunch_env(self) -> None:
        # Standart sürüm numaralı EXE -> yeni sürüm dosya adına yükseltilmeli
        old_ver = PureWindowsPath(r"C:\Masaüstü\MEB-YouTube-Indirici-v2.1.3.exe")
        self.assertEqual(
            resolve_update_target_exe(old_ver, "MEB-YouTube-Indirici-v2.1.6.exe"),
            PureWindowsPath(r"C:\Masaüstü\MEB-YouTube-Indirici-v2.1.6.exe"),
        )
        old_two_part = PureWindowsPath(r"C:\Masaüstü\MEB-YouTube-Indirici-v2.1.exe")
        self.assertEqual(
            resolve_update_target_exe(old_two_part, "MEB-YouTube-Indirici-v2.1.6.exe"),
            PureWindowsPath(r"C:\Masaüstü\MEB-YouTube-Indirici-v2.1.6.exe"),
        )
        # Kullanıcının özel adlandırdığı EXE -> sabit adı korunmalı
        custom_exe = PureWindowsPath(r"C:\Masaüstü\OkulYouTube.exe")
        self.assertEqual(
            resolve_update_target_exe(custom_exe, "MEB-YouTube-Indirici-v2.1.6.exe"),
            custom_exe,
        )

        # PyInstaller geçici ortam değişkenleri ve _MEI PATH girdileri temizlenmeli
        dirty_env = {
            "SYSTEMROOT": r"C:\Windows",
            "_MEIPASS2": r"C:\Users\x\AppData\Local\Temp\_MEI99999",
            "_PYI_APPLICATION_HOME_DIR": r"C:\Users\x\AppData\Local\Temp\_MEI99999",
            "_PYI_ARCHIVE_FILE": r"C:\Masaüstü\MEB-YouTube-Indirici-v2.1.3.exe",
            "_PYI_PARENT_PROCESS_LEVEL": "1",
            "TCL_LIBRARY": r"C:\Users\x\AppData\Local\Temp\_MEI99999\_tcl_data",
            "TK_LIBRARY": r"C:\Users\x\AppData\Local\Temp\_MEI99999\_tk_data",
            "PYTHONPATH": r"C:\old",
            "PATH": r"C:\Users\x\AppData\Local\Temp\_MEI99999;C:\Windows\System32",
        }
        cleaned = build_clean_relaunch_env(dirty_env)
        self.assertEqual(cleaned["SYSTEMROOT"], r"C:\Windows")
        self.assertEqual(cleaned["PATH"], r"C:\Windows\System32")
        for forbidden in (
            "_MEIPASS2",
            "_PYI_APPLICATION_HOME_DIR",
            "_PYI_ARCHIVE_FILE",
            "_PYI_PARENT_PROCESS_LEVEL",
            "TCL_LIBRARY",
            "TK_LIBRARY",
            "PYTHONPATH",
        ):
            self.assertNotIn(forbidden, cleaned)

    def test_windows_updater_script_uses_crlf_cleans_old_exe_and_spawns_clean_env(self) -> None:
        old_exe = Path(r"C:\Okul Klasörü\MEB-YouTube-Indirici-v2.1.3.exe")
        staged = Path(r"C:\Okul Klasörü\MEB-YouTube-Indirici-v2.1.6.exe.update")
        target = Path(r"C:\Okul Klasörü\MEB-YouTube-Indirici-v2.1.6.exe")
        script = build_windows_updater_script(
            pid=12345, staged_exe=staged, target_exe=target, old_exe=old_exe
        )
        self.assertIn("\r\n", script)
        self.assertNotIn("\n", script.replace("\r\n", ""))
        self.assertIn("setlocal DisableDelayedExpansion", script)
        self.assertNotIn("timeout /t", script)
        self.assertIn("ping -n 2 127.0.0.1 >nul", script)
        self.assertIn("ping -n 3 127.0.0.1 >nul", script)
        self.assertIn('/FO CSV /NH 2>nul | find "\\"12345\\""', script)
        self.assertIn('set "_MEIPASS2="', script)
        self.assertIn('set "TCL_LIBRARY="', script)
        self.assertIn(str(staged), script)
        self.assertIn(str(target), script)
        self.assertIn(str(old_exe), script)
        self.assertIn('move /Y "%STAGED%" "%TARGET%"', script)
        self.assertIn('del /f /q "%OLD_EXE%"', script)
        self.assertIn('start "" /D "%TARGET_DIR%" "%TARGET%"', script)
        self.assertIn('del /f /q "%~f0"', script)

        # Yüzde işareti kaçırılmalı; tırnak/satır sonu enjeksiyonu reddedilmeli
        pct_script = build_windows_updater_script(
            pid=99,
            staged_exe=Path(r"C:\100% Ders\app.exe.update"),
            target_exe=Path(r"C:\100% Ders\app.exe"),
        )
        self.assertIn("100%% Ders", pct_script)
        with self.assertRaises(ValueError):
            build_windows_updater_script(
                pid=99,
                staged_exe=Path('C:\\bad"path\\app.exe.update'),
                target_exe=Path(r"C:\ok\app.exe"),
            )
        with self.assertRaises(ValueError):
            build_windows_updater_script(
                pid=99,
                staged_exe=Path("C:\\bad\npath\\app.exe.update"),
                target_exe=Path(r"C:\ok\app.exe"),
            )

        fake_old = self.root / "MEB-YouTube-Indirici-v2.1.3.exe"
        staged_real = self.root / "MEB-YouTube-Indirici-v2.1.6.exe.update"
        fake_old.write_bytes(b"OLD")
        staged_real.write_bytes(b"NEW")
        updater = AppUpdater(
            self.paths,
            _FakeUpdaterHttp(),  # type: ignore[arg-type]
            current_version="2.1.3",
            is_frozen=True,
            executable_path=fake_old,
        )
        with mock.patch.dict(
            "os.environ",
            {"_MEIPASS2": r"C:\Temp\_MEI123", "TCL_LIBRARY": r"C:\Temp\_MEI123\tcl"},
        ), mock.patch("subprocess.Popen") as popen_mock:
            bat_path = updater.launch_windows_self_replace(
                staged_real, new_exe_filename="MEB-YouTube-Indirici-v2.1.6.exe"
            )
            try:
                self.assertTrue(bat_path.exists())
                bat_text = bat_path.read_text(encoding="utf-8")
                self.assertIn("MEB-YouTube-Indirici-v2.1.6.exe", bat_text)
                self.assertIn("MEB-YouTube-Indirici-v2.1.3.exe", bat_text)
                popen_mock.assert_called_once()
                args = popen_mock.call_args[0][0]
                kwargs = popen_mock.call_args[1]
                self.assertEqual(args[0], "cmd.exe")
                self.assertEqual(args[2], str(bat_path))
                self.assertTrue(kwargs.get("close_fds"))
                self.assertNotIn("_MEIPASS2", kwargs["env"])
                self.assertNotIn("TCL_LIBRARY", kwargs["env"])
            finally:
                bat_path.unlink(missing_ok=True)


if __name__ == "__main__":
    unittest.main()
