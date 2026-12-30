"""SystemDiagnostics birim testleri."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from meb_ytd.config import REQUIRED_ENGINES, AppPaths
from meb_ytd.core.diagnostics import SystemDiagnostics


class _StubHttp:
    def __init__(self, ok: bool, ignore_ssl_errors: bool = False) -> None:
        self.ok = ok
        self.ignore_ssl_errors = ignore_ssl_errors

    def head_check(self, url: str, timeout: int = 8) -> tuple[bool, str]:
        return (self.ok, "HTTP 200" if self.ok else "SSL Hatası")


class TestDiagnostics(unittest.TestCase):
    def test_diagnostics_reports_missing_then_ready_engines(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            paths = AppPaths.resolve(base_dir=Path(tmp), force_portable=True)
            paths.ensure_directories()

            diag = SystemDiagnostics(paths, _StubHttp(ok=True))  # type: ignore[arg-type]
            checks = {c.name: c for c in diag.run_all()}
            self.assertFalse(checks["Yardımcı Motorlar (FFmpeg / Deno / ChromeDriver)"].ok)
            self.assertTrue(checks["YouTube Bağlantısı"].ok)

            for exe in REQUIRED_ENGINES:
                (paths.bin_dir / exe).write_bytes(b"bin")

            checks2 = {c.name: c for c in diag.run_all()}
            self.assertTrue(checks2["Yardımcı Motorlar (FFmpeg / Deno / ChromeDriver)"].ok)

            # 0 baytlık bozuk ffmpeg.exe eksik sayılmalı
            (paths.bin_dir / "ffmpeg.exe").write_bytes(b"")
            checks3 = {c.name: c for c in diag.run_all()}
            self.assertFalse(checks3["Yardımcı Motorlar (FFmpeg / Deno / ChromeDriver)"].ok)
            self.assertIn("ffmpeg.exe", checks3["Yardımcı Motorlar (FFmpeg / Deno / ChromeDriver)"].detail)

    def test_diagnostics_warns_when_meb_ssl_bypass_is_enabled(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            paths = AppPaths.resolve(base_dir=Path(tmp), force_portable=True)
            paths.ensure_directories()
            diag = SystemDiagnostics(paths, _StubHttp(ok=True, ignore_ssl_errors=True))  # type: ignore[arg-type]
            checks = {c.name: c for c in diag.run_all()}
            ssl_check = checks["Windows Sertifika Deposu (truststore)"]
            self.assertFalse(ssl_check.ok)
            self.assertIn("devre dışı", ssl_check.detail)


if __name__ == "__main__":
    unittest.main()
