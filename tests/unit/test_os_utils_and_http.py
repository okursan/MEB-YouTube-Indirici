"""os_utils ve http_client birim testleri."""

from __future__ import annotations

import contextlib
import hashlib
import http.server
import os
import socketserver
import ssl
import subprocess
import sys
import tempfile
import threading
import unittest
from pathlib import Path
from unittest import mock

from meb_ytd.domain.exceptions import DownloadCancelledError, NetworkError
from meb_ytd.infra.http_client import HttpClient, configure_global_ssl
from meb_ytd.infra.logging_cfg import setup_logging
from meb_ytd.infra.os_utils import (
    atomic_replace_file,
    clear_ffmpeg_probe_cache,
    format_bytes,
    format_windows_exit_code_hint,
    is_legacy_windows_for_ffmpeg,
    open_file_default,
    probe_ffmpeg_binary,
    reveal_in_explorer,
    sanitize_filename,
    strip_ansi,
)


class _SilentHandler(http.server.BaseHTTPRequestHandler):
    PAYLOAD = b"MEB-FATIH-TEST-PAYLOAD-" * 128

    def do_GET(self):
        if self.path == "/releases/latest":
            self.send_response(302)
            self.send_header("Location", "/releases/tag/v2.9.12")
            self.end_headers()
            return
        self.send_response(200)
        self.send_header("Content-Length", str(len(self.PAYLOAD)))
        self.send_header("Last-Modified", "Sat, 26 Dec 2026 12:00:00 GMT")
        self.end_headers()
        self.wfile.write(self.PAYLOAD)

    def do_HEAD(self):
        if self.path == "/releases/latest":
            self.send_response(302)
            self.send_header("Location", "/releases/tag/v2.9.12")
            self.end_headers()
            return
        if self.path == "/no-head":
            self.send_response(405)
            self.end_headers()
            return
        self.send_response(200)
        self.send_header("Last-Modified", "Sat, 26 Dec 2026 12:00:00 GMT")
        self.end_headers()

    def log_message(self, *_args):
        return


class TestOsUtilsAndHttp(unittest.TestCase):
    def test_strip_ansi_and_sanitize_filename(self) -> None:
        self.assertEqual(strip_ansi("\x1b[31mHata\x1b[0m "), "Hata")
        self.assertEqual(sanitize_filename('Ders: 1 / "Python"?*'), "Ders_ 1 _ _Python___")
        self.assertEqual(sanitize_filename("   "), "video")

    def test_format_bytes(self) -> None:
        self.assertEqual(format_bytes(512), "512 B")
        self.assertEqual(format_bytes(1024 * 1024 * 5), "5.0 MB")
        self.assertEqual(format_bytes(None), "")

    def test_atomic_replace_file_updates_cleanly(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            target = root / "tool.exe"
            tmp_file = root / "tool.exe.tmp"
            target.write_bytes(b"OLD")
            tmp_file.write_bytes(b"NEW")

            atomic_replace_file(tmp_file, target)
            self.assertEqual(target.read_bytes(), b"NEW")
            self.assertFalse(tmp_file.exists())
            self.assertFalse((root / "tool.exe.old").exists())

    def test_configure_global_ssl_restores_context_when_disabled(self) -> None:
        original_ctx = ssl._create_default_https_context
        try:
            desc_on = configure_global_ssl(True)
            self.assertIn("kapalı", desc_on)
            self.assertIs(ssl._create_default_https_context, ssl._create_unverified_context)

            configure_global_ssl(False)
            self.assertIsNot(ssl._create_default_https_context, ssl._create_unverified_context)
        finally:
            ssl._create_default_https_context = original_ctx
            with contextlib.suppress(Exception):
                import truststore

                truststore.extract_from_ssl()

    def test_http_client_streaming_download_and_sha256_verification(self) -> None:
        with mock.patch.dict(
            os.environ,
            {"NO_PROXY": "127.0.0.1,localhost", "no_proxy": "127.0.0.1,localhost"},
        ), socketserver.TCPServer(("127.0.0.1", 0), _SilentHandler) as httpd:
            port = httpd.server_address[1]
            thread = threading.Thread(target=httpd.serve_forever, daemon=True)
            thread.start()
            try:
                url = f"http://127.0.0.1:{port}/file.bin"
                client = HttpClient(ignore_ssl_errors=True)
                expected = hashlib.sha256(_SilentHandler.PAYLOAD).hexdigest()

                # http/https dışındaki şemalar reddedilmeli
                with self.assertRaises(NetworkError):
                    client.fetch_text("file:///etc/passwd")
                with self.assertRaises(NetworkError):
                    client.fetch_json(url, max_bytes=32)

                with tempfile.TemporaryDirectory() as tmp:
                    dest = Path(tmp) / "out.bin"
                    actual = client.download_to_file(url, dest, expected_sha256=expected)
                    self.assertEqual(actual, expected)
                    self.assertEqual(dest.read_bytes(), _SilentHandler.PAYLOAD)

                    # fetch_text doğrulaması
                    text_data = client.fetch_text(url)
                    self.assertTrue(text_data.startswith("MEB-FATIH-TEST-PAYLOAD-"))

                    # Yanlış SHA-256 reddedilmeli ve bozuk dosya silinmeli
                    bad_dest = Path(tmp) / "bad.bin"
                    with self.assertRaises(NetworkError):
                        client.download_to_file(url, bad_dest, expected_sha256="0" * 64)
                    self.assertFalse(bad_dest.exists())

                    # İptal testi
                    cancel = threading.Event()
                    cancel.set()
                    with self.assertRaises(DownloadCancelledError):
                        client.download_to_file(url, Path(tmp) / "c.bin", cancel_event=cancel)

                    ok, status = client.head_check(url)
                    self.assertTrue(ok)
                    self.assertIn("200", status)

                    # HEAD 405 döndüğünde hafif GET fallback çalışmalı
                    ok_fallback, status_fallback = client.head_check(
                        f"http://127.0.0.1:{port}/no-head"
                    )
                    self.assertTrue(ok_fallback)
                    self.assertIn("200", status_fallback)

                    # Redirect ve HEAD header çözümleme testleri
                    final_url = client.resolve_redirect_url(
                        f"http://127.0.0.1:{port}/releases/latest"
                    )
                    self.assertTrue(final_url.endswith("/releases/tag/v2.9.12"))
                    hdrs = client.head_headers(url)
                    self.assertIn("last-modified", hdrs)
            finally:
                httpd.shutdown()

    def test_open_file_default_and_reveal_in_explorer(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            missing = Path(tmp) / "yok.mp4"
            self.assertFalse(open_file_default(missing))
            self.assertFalse(reveal_in_explorer(missing))

            existing = Path(tmp) / "ders.mp4"
            existing.write_bytes(b"MP4")
            with mock.patch("os.startfile", create=True) as start_mock, mock.patch(
                "subprocess.Popen"
            ) as popen_mock:
                self.assertTrue(open_file_default(existing))
                self.assertTrue(reveal_in_explorer(existing))
                self.assertTrue(start_mock.called or popen_mock.called)
                self.assertTrue(popen_mock.called)

            comma_file = Path(tmp) / "Fen, Kimya ve Fizik.mp4"
            comma_file.write_bytes(b"MP4")
            with mock.patch.object(sys, "platform", "win32"), mock.patch(
                "subprocess.Popen"
            ) as win_popen:
                self.assertTrue(reveal_in_explorer(comma_file))
                cmd_arg = win_popen.call_args[0][0]
                self.assertIsInstance(cmd_arg, str)
                self.assertTrue(cmd_arg.startswith('explorer.exe /select,"'))
                self.assertIn("Fen, Kimya ve Fizik.mp4", cmd_arg)
                self.assertFalse(win_popen.call_args[1].get("shell", False))

    def test_setup_logging_writes_file_and_strips_ansi_for_ui_sink(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            logs_dir = Path(tmp) / "logs"
            captured: list[str] = []
            logger = setup_logging(logs_dir, ui_sink=captured.append)
            try:
                logger.info("\x1b[32mMerhaba\x1b[0m MEB")
                self.assertEqual(captured, ["Merhaba MEB"])
                log_file = logs_dir / "meb_ytd.log"
                self.assertTrue(log_file.exists())
                self.assertIn("Merhaba", log_file.read_text(encoding="utf-8"))
            finally:
                for handler in list(logger.handlers):
                    handler.close()
                logger.handlers.clear()

    def test_legacy_windows_build_and_exit_code_hints(self) -> None:
        self.assertTrue(is_legacy_windows_for_ffmpeg(14393))
        self.assertTrue(is_legacy_windows_for_ffmpeg(10240))
        self.assertFalse(is_legacy_windows_for_ffmpeg(15063))
        self.assertFalse(is_legacy_windows_for_ffmpeg(19045))
        self.assertFalse(is_legacy_windows_for_ffmpeg(None))

        # Hem işaretsiz (3221225785) hem işaretli (-1073741511) 0xC0000139
        hint_unsigned = format_windows_exit_code_hint(0xC0000139)
        hint_signed = format_windows_exit_code_hint(0xC0000139 - 0x100000000)
        self.assertIn("0xC0000139", hint_unsigned)
        self.assertIn("Giriş noktası bulunamadı", hint_unsigned)
        self.assertEqual(hint_unsigned, hint_signed)
        self.assertIn("0xC0000135", format_windows_exit_code_hint(0xC0000135))

    def test_probe_ffmpeg_binary_caches_and_reports_errors(self) -> None:
        clear_ffmpeg_probe_cache()
        try:
            with tempfile.TemporaryDirectory() as tmp:
                ffmpeg = Path(tmp) / "ffmpeg.exe"
                ok_empty, reason_empty = probe_ffmpeg_binary(ffmpeg)
                self.assertFalse(ok_empty)
                self.assertIn("eksik", reason_empty)

                ffmpeg.write_bytes(b"FAKE_BIN")
                good_proc = subprocess.CompletedProcess(
                    args=[str(ffmpeg), "-version"],
                    returncode=0,
                    stdout="ffmpeg version 7.1.1-essentials_build-www.gyan.dev Copyright\n",
                    stderr="",
                )
                with mock.patch("subprocess.run", return_value=good_proc) as run_mock:
                    self.assertTrue(probe_ffmpeg_binary(ffmpeg)[0])
                    # İkinci çağrı önbellekten dönmeli
                    self.assertTrue(probe_ffmpeg_binary(ffmpeg)[0])
                    self.assertEqual(run_mock.call_count, 1)

                clear_ffmpeg_probe_cache()
                crash_proc = subprocess.CompletedProcess(
                    args=[str(ffmpeg), "-version"],
                    returncode=0xC0000139,
                    stdout="",
                    stderr="",
                )
                with mock.patch("subprocess.run", return_value=crash_proc):
                    ok_crash, reason_crash = probe_ffmpeg_binary(ffmpeg)
                    self.assertFalse(ok_crash)
                    self.assertIn("0xC0000139", reason_crash)

                clear_ffmpeg_probe_cache()
                with mock.patch(
                    "subprocess.run",
                    side_effect=subprocess.TimeoutExpired(cmd=[str(ffmpeg)], timeout=6),
                ):
                    ok_to, reason_to = probe_ffmpeg_binary(ffmpeg)
                    self.assertFalse(ok_to)
                    self.assertIn("zaman aşımı", reason_to)
        finally:
            clear_ffmpeg_probe_cache()


if __name__ == "__main__":
    unittest.main()
