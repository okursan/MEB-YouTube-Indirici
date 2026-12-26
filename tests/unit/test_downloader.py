"""DownloaderService birim testleri."""

from __future__ import annotations

import sys
import tempfile
import threading
import unittest
from pathlib import Path

from meb_ytd.config import AppPaths
from meb_ytd.core.cookie_providers import AuthContext
from meb_ytd.core.downloader import (
    DownloaderService,
    _default_external_runner,
    build_local_trim_command,
    classify_ytdlp_error,
)
from meb_ytd.domain.exceptions import (
    AuthRequiredError,
    DiskWriteError,
    DownloadCancelledError,
    FormatNotFoundError,
    SubtitleDownloadError,
)
from meb_ytd.domain.models import (
    ClipCutMode,
    ClipRange,
    DownloadMode,
    DownloadRequest,
    VideoProfile,
)
from tests.fixtures.sample_info import SAMPLE_PLAYLIST_INFO, SAMPLE_VIDEO_INFO


class _FakeStrategy:
    def __init__(self, name: str, cookiefile: Path | None = None) -> None:
        self.name = name
        self.cookiefile = cookiefile
        self.calls = 0

    def is_available(self) -> bool:
        return True

    def acquire(self, url: str, ignore_ssl_errors: bool = True, cancel_event=None) -> AuthContext:
        self.calls += 1
        return AuthContext(name=self.name, cookiefile=self.cookiefile)


class _FakeYdl:
    def __init__(self, options: dict, behavior) -> None:
        self.options = options
        self.behavior = behavior

    def __enter__(self):
        return self

    def __exit__(self, *_args):
        return False

    def extract_info(self, url: str, download: bool = False):
        return self.behavior(self.options, url, download)


class TestDownloaderService(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        self.paths = AppPaths.resolve(base_dir=self.root, force_portable=True)
        self.paths.ensure_directories()

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def test_classify_ytdlp_error(self) -> None:
        self.assertIsInstance(classify_ytdlp_error(PermissionError("denied")), DiskWriteError)
        self.assertIsInstance(
            classify_ytdlp_error(RuntimeError("Requested format is not available")),
            FormatNotFoundError,
        )
        self.assertIsInstance(
            classify_ytdlp_error(RuntimeError("Sign in to confirm you're not a bot")),
            AuthRequiredError,
        )
        self.assertIsInstance(
            classify_ytdlp_error(
                RuntimeError("ERROR: Unable to download video subtitles for 'tr': HTTP Error 429: Too Many Requests")
            ),
            SubtitleDownloadError,
        )
        # 'robot' gibi kelimeler yanlışlıkla 'bot' (AuthRequiredError) olarak sınıflandırılmamalı
        generic_err = RuntimeError("Robotik Kodlama dersi işlenirken beklenmeyen hata")
        self.assertIs(classify_ytdlp_error(generic_err), generic_err)

    def test_build_ytdlp_options_includes_subtitles_clip_and_mp3(self) -> None:
        service = DownloaderService(self.paths)
        req = DownloadRequest(
            url="https://www.youtube.com/watch?v=dQw4w9WgXcQ",
            output_dir=self.paths.default_downloads_dir,
            mode=DownloadMode.MP4,
            profile=VideoProfile.SMARTBOARD_H264,
            download_subtitles=True,
            embed_subtitles=True,
            subtitle_langs=("tr", "en"),
            include_auto_subtitles=True,
            clip_range=ClipRange(start_seconds=30, end_seconds=90),
            ignore_ssl_errors=False,
        )
        opts = service.build_ytdlp_options(req, "bv*+ba/b", None, AuthContext(name="test"))
        self.assertFalse(opts["nocheckcertificate"])
        self.assertTrue(opts["writesubtitles"])
        self.assertTrue(opts["writeautomaticsub"])
        self.assertEqual(opts["subtitleslangs"], ["tr", "en"])
        self.assertTrue(opts["force_keyframes_at_cuts"])
        self.assertEqual(opts["postprocessors"][0]["key"], "FFmpegEmbedSubtitle")
        ranges = opts["download_ranges"]({}, None)
        self.assertEqual(ranges, [{"start_time": 30, "end_time": 90}])

        # Manuel altyazı seçildiğinde writeautomaticsub kapalı ve özel dil kodu desteklenmeli
        manual_req = DownloadRequest(
            url="https://www.youtube.com/watch?v=dQw4w9WgXcQ",
            output_dir=self.paths.default_downloads_dir,
            download_subtitles=True,
            embed_subtitles=False,
            subtitle_langs=("de",),
            include_auto_subtitles=False,
        )
        manual_opts = service.build_ytdlp_options(manual_req, "bv*+ba/b", None, AuthContext(name="test"))
        self.assertTrue(manual_opts["writesubtitles"])
        self.assertFalse(manual_opts["writeautomaticsub"])
        self.assertEqual(manual_opts["subtitleslangs"], ["de"])

    def test_subtitle_429_error_retries_without_subtitles_on_same_strategy(self) -> None:
        s1 = _FakeStrategy("Çerezsiz")
        s2 = _FakeStrategy("Selenium")
        attempts: list[dict] = []

        def _behavior(opts, url, download):
            attempts.append(opts)
            if opts.get("writesubtitles"):
                raise RuntimeError(
                    "ERROR: Unable to download video subtitles for 'tr': HTTP Error 429: Too Many Requests"
                )
            return {"title": "Meadow Adjusts To Life"}

        service = DownloaderService(
            self.paths,
            ydl_factory=lambda opts: _FakeYdl(opts, _behavior),
            strategies_factory=lambda _pref: [s1, s2],
        )
        req = DownloadRequest(
            url="https://www.youtube.com/watch?v=duVJhoWP4EQ",
            output_dir=self.paths.default_downloads_dir,
            download_subtitles=True,
            embed_subtitles=True,
            subtitle_langs=("tr",),
            include_auto_subtitles=True,
        )
        result = service.download(req)

        self.assertEqual(result.title, "Meadow Adjusts To Life")
        self.assertEqual(result.strategy_used, "Çerezsiz")
        self.assertTrue(result.subtitle_warning)
        self.assertEqual(s1.calls, 1)
        self.assertEqual(s2.calls, 0)
        self.assertEqual(len(attempts), 2)
        self.assertTrue(attempts[0].get("writesubtitles"))
        self.assertFalse(attempts[1].get("writesubtitles", False))

    def test_disk_write_error_stops_immediately_without_running_next_strategy(self) -> None:
        s1 = _FakeStrategy("Birinci")
        s2 = _FakeStrategy("Selenium")

        def _behavior(opts, url, download):
            raise PermissionError("Permission denied: C:\\Program Files")

        service = DownloaderService(
            self.paths,
            ydl_factory=lambda opts: _FakeYdl(opts, _behavior),
            strategies_factory=lambda _pref: [s1, s2],
        )
        req = DownloadRequest(
            url="https://www.youtube.com/watch?v=dQw4w9WgXcQ",
            output_dir=self.paths.default_downloads_dir,
        )
        with self.assertRaises(DiskWriteError):
            service.download(req)

        self.assertEqual(s1.calls, 1)
        self.assertEqual(s2.calls, 0)

    def test_format_not_found_falls_back_to_secondary_selector_before_next_strategy(self) -> None:
        s1 = _FakeStrategy("Çerezsiz")
        seen_formats: list[str] = []

        def _behavior(opts, url, download):
            seen_formats.append(opts["format"])
            if len(seen_formats) == 1:
                raise RuntimeError("Requested format is not available")
            return {"title": "Test Video"}

        service = DownloaderService(
            self.paths,
            ydl_factory=lambda opts: _FakeYdl(opts, _behavior),
            strategies_factory=lambda _pref: [s1],
        )
        req = DownloadRequest(
            url="https://www.youtube.com/watch?v=dQw4w9WgXcQ",
            output_dir=self.paths.default_downloads_dir,
            selected_label="MP4 - 1080p (Varsa)",
        )
        result = service.download(req)
        self.assertEqual(result.title, "Test Video")
        self.assertEqual(seen_formats, ["bv*[height<=1080]+ba/b[height<=1080]", "bv*+ba/b"])

    def test_auth_error_advances_to_second_strategy(self) -> None:
        s1 = _FakeStrategy("Çerezsiz")
        s2 = _FakeStrategy("Tarayıcı Çerezleri")
        attempt = [0]

        def _behavior(opts, url, download):
            attempt[0] += 1
            if attempt[0] == 1:
                raise RuntimeError("Sign in to confirm you're not a bot")
            return {"title": "Başarılı Video"}

        service = DownloaderService(
            self.paths,
            ydl_factory=lambda opts: _FakeYdl(opts, _behavior),
            strategies_factory=lambda _pref: [s1, s2],
        )
        req = DownloadRequest(
            url="https://www.youtube.com/watch?v=dQw4w9WgXcQ",
            output_dir=self.paths.default_downloads_dir,
        )
        result = service.download(req)
        self.assertEqual(result.strategy_used, "Tarayıcı Çerezleri")
        self.assertEqual(s1.calls, 1)
        self.assertEqual(s2.calls, 1)

    def test_cancellation_aborts_download(self) -> None:
        cancel = threading.Event()
        cancel.set()
        service = DownloaderService(
            self.paths,
            strategies_factory=lambda _pref: [_FakeStrategy("Çerezsiz")],
        )
        req = DownloadRequest(
            url="https://www.youtube.com/watch?v=dQw4w9WgXcQ",
            output_dir=self.paths.default_downloads_dir,
        )
        with self.assertRaises(DownloadCancelledError):
            service.download(req, cancel_event=cancel)

    def test_fetch_preview_and_playlist(self) -> None:
        service = DownloaderService(
            self.paths,
            ydl_factory=lambda opts: _FakeYdl(
                opts,
                lambda o, u, d: SAMPLE_PLAYLIST_INFO if o.get("extract_flat") else SAMPLE_VIDEO_INFO,
            ),
            strategies_factory=lambda _pref: [_FakeStrategy("Çerezsiz")],
        )
        preview = service.fetch_preview("https://www.youtube.com/watch?v=dQw4w9WgXcQ")
        self.assertEqual(preview.title, SAMPLE_VIDEO_INFO["title"])
        self.assertEqual(len(preview.video_formats), 4)
        self.assertGreaterEqual(len(preview.subtitle_options), 3)

        entries = service.fetch_playlist_entries("https://www.youtube.com/playlist?list=PL123456")
        self.assertEqual(len(entries), 3)
        self.assertEqual(entries[0].url, "https://www.youtube.com/watch?v=abc11111111")

    def test_selenium_cookie_cached_and_dpapi_strategy_skipped_across_queue(self) -> None:
        cookie_counter = [0]

        class _FakeSeleniumStrategy(_FakeStrategy):
            def __init__(self, root_dir: Path) -> None:
                super().__init__("Selenium taze oturum çerezi")
                self.root_dir = root_dir

            def acquire(self, url: str, ignore_ssl_errors: bool = True, cancel_event=None) -> AuthContext:
                self.calls += 1
                cookie_counter[0] += 1
                cfile = self.root_dir / f"sel_cookie_{cookie_counter[0]}.txt"
                cfile.write_text("# Netscape HTTP Cookie File\n", encoding="utf-8")
                return AuthContext(name=self.name, cookiefile=cfile, cleanup_file=cfile)

        edge = _FakeStrategy("Tarayıcı çerezleri (Edge)")
        selenium = _FakeSeleniumStrategy(self.root)

        def _behavior(opts, url, download):
            if not opts.get("cookiefile"):
                raise RuntimeError("ERROR: Failed to decrypt with DPAPI")
            return {"title": f"Video {url[-3:]}"}

        service = DownloaderService(
            self.paths,
            ydl_factory=lambda opts: _FakeYdl(opts, _behavior),
            strategies_factory=lambda _pref: [edge, selenium],
            retry_delay_seconds=0.0,
        )
        try:
            r1 = service.download(
                DownloadRequest(
                    url="https://www.youtube.com/watch?v=vid111",
                    output_dir=self.paths.default_downloads_dir,
                )
            )
            r2 = service.download(
                DownloadRequest(
                    url="https://www.youtube.com/watch?v=vid222",
                    output_dir=self.paths.default_downloads_dir,
                )
            )
            self.assertEqual(r1.title, "Video 111")
            self.assertEqual(r2.title, "Video 222")
            # Edge DPAPI hatası sonrası 2. videoda hiç çağrılmamalı; Selenium çerezi önbellekten kullanılmalı
            self.assertEqual(edge.calls, 1)
            self.assertEqual(selenium.calls, 1)
            self.assertIn("önbelleği", r2.strategy_used)
        finally:
            service.close()

    def test_transient_http_403_retries_with_fresh_selenium_cookie(self) -> None:
        attempts = [0]

        class _FakeSeleniumStrategy(_FakeStrategy):
            def __init__(self, root_dir: Path) -> None:
                super().__init__("Selenium taze oturum çerezi")
                self.root_dir = root_dir

            def acquire(self, url: str, ignore_ssl_errors: bool = True, cancel_event=None) -> AuthContext:
                self.calls += 1
                cfile = self.root_dir / f"sel_403_{self.calls}.txt"
                cfile.write_text("# Netscape HTTP Cookie File\n", encoding="utf-8")
                return AuthContext(name=self.name, cookiefile=cfile, cleanup_file=cfile)

        selenium = _FakeSeleniumStrategy(self.root)

        def _behavior(opts, url, download):
            attempts[0] += 1
            if attempts[0] == 1:
                raise RuntimeError("ERROR: unable to download video data: HTTP Error 403: Forbidden")
            return {"title": "Kurtarılan Video"}

        service = DownloaderService(
            self.paths,
            ydl_factory=lambda opts: _FakeYdl(opts, _behavior),
            strategies_factory=lambda _pref: [selenium],
            retry_delay_seconds=0.0,
        )
        try:
            result = service.download(
                DownloadRequest(
                    url="https://www.youtube.com/watch?v=GA__jXqfE8I",
                    output_dir=self.paths.default_downloads_dir,
                )
            )
            self.assertEqual(result.title, "Kurtarılan Video")
            self.assertEqual(attempts[0], 2)
            self.assertEqual(selenium.calls, 2)
        finally:
            service.close()

    def test_external_ytdlp_exe_fallback_used_when_embedded_strategies_fail(self) -> None:
        self.paths.ytdlp_exe_path.write_bytes(b"FAKE_EXE")
        captured_cmds: list[list[str]] = []

        def _always_fail(opts, url, download):
            raise RuntimeError("ERROR: unable to download video data: HTTP Error 403: Forbidden")

        def _fake_runner(cmd, progress_cb, cancel_event):
            captured_cmds.append(cmd)
            return (0, "[download] 100% of 10.00MiB")

        service = DownloaderService(
            self.paths,
            ydl_factory=lambda opts: _FakeYdl(opts, _always_fail),
            strategies_factory=lambda _pref: [_FakeStrategy("Çerezsiz")],
            external_runner=_fake_runner,
            retry_delay_seconds=0.0,
        )
        req = DownloadRequest(
            url="https://www.youtube.com/watch?v=OMwQ_i9GJbI",
            output_dir=self.paths.default_downloads_dir,
            selected_label="MP4 - 720p (Varsa)",
        )
        result = service.download(req)
        self.assertEqual(result.strategy_used, "Harici yt-dlp.exe motoru")
        self.assertEqual(len(captured_cmds), 1)
        self.assertEqual(captured_cmds[0][0], str(self.paths.ytdlp_exe_path))
        self.assertIn("--no-check-certificates", captured_cmds[0])

    def test_clip_range_uses_local_ffmpeg_trimming_in_meb_ssl_mode(self) -> None:
        self.paths.ffmpeg_path.write_bytes(b"FAKE_FFMPEG")
        ydl_calls: list[dict] = []
        trim_cmds: list[list[str]] = []

        def _behavior(opts, url, download):
            ydl_calls.append(opts)
            out_dir = Path(opts["outtmpl"]).parent
            fake_video = out_dir / "Alper Kul Cast.mp4"
            fake_video.write_bytes(b"FULL_VIDEO_BYTES")
            return {"title": "Alper Kul Cast"}

        def _fake_trimmer(cmd, cancel_event):
            trim_cmds.append(cmd)
            dest = Path(cmd[-1])
            dest.write_bytes(b"TRIMMED_CLIP_BYTES")
            return (0, "")

        service = DownloaderService(
            self.paths,
            ydl_factory=lambda opts: _FakeYdl(opts, _behavior),
            strategies_factory=lambda _pref: [_FakeStrategy("Selenium taze oturum çerezi")],
            clip_trimmer=_fake_trimmer,
            retry_delay_seconds=0.0,
        )
        req = DownloadRequest(
            url="https://www.youtube.com/watch?v=4BpWsO0uas0",
            output_dir=self.paths.default_downloads_dir,
            mode=DownloadMode.MP4,
            selected_label="480p (mp4, 24fps, AV1) · ~3.2 MB [397]",
            clip_range=ClipRange(start_seconds=30, end_seconds=60),
            ignore_ssl_errors=True,
        )
        result = service.download(req)

        self.assertEqual(len(ydl_calls), 1)
        self.assertNotIn("download_ranges", ydl_calls[0])
        self.assertEqual(len(trim_cmds), 1)
        self.assertIn("-ss", trim_cmds[0])
        self.assertIn("30", trim_cmds[0])
        self.assertIn("-t", trim_cmds[0])
        self.assertIn("libx264", trim_cmds[0])
        self.assertIsNotNone(result.output_file)
        assert result.output_file is not None
        self.assertEqual(result.output_file.name, "Alper Kul Cast [00-30_01-00].mp4")
        self.assertTrue(result.output_file.exists())
        self.assertIn("Yerel FFmpeg Klip", result.strategy_used)
        # Geçici klasör temizlenmiş olmalı
        leftover_tmps = list(self.paths.default_downloads_dir.glob(".meb_clip_*"))
        self.assertEqual(leftover_tmps, [])

    def test_clip_range_falls_back_to_local_ffmpeg_when_remote_ranges_fail(self) -> None:
        self.paths.ffmpeg_path.write_bytes(b"FAKE_FFMPEG")
        saw_remote_attempt = [False]
        trim_cmds: list[list[str]] = []

        def _behavior(opts, url, download):
            if "download_ranges" in opts:
                saw_remote_attempt[0] = True
                raise RuntimeError(
                    "ERROR: [youtube] 4BpWsO0uas0: Requested format is not available. Use --list-formats for a list of available formats"
                )
            out_dir = Path(opts["outtmpl"]).parent
            fake_audio = out_dir / "Ders Kaydi.mp3"
            fake_audio.write_bytes(b"FULL_MP3_BYTES")
            return {"title": "Ders Kaydi"}

        def _fake_trimmer(cmd, cancel_event):
            trim_cmds.append(cmd)
            Path(cmd[-1]).write_bytes(b"TRIMMED_MP3")
            return (0, "")

        service = DownloaderService(
            self.paths,
            ydl_factory=lambda opts: _FakeYdl(opts, _behavior),
            strategies_factory=lambda _pref: [_FakeStrategy("Çerezsiz")],
            clip_trimmer=_fake_trimmer,
            retry_delay_seconds=0.0,
        )
        req = DownloadRequest(
            url="https://www.youtube.com/watch?v=4BpWsO0uas0",
            output_dir=self.paths.default_downloads_dir,
            mode=DownloadMode.MP3,
            selected_label="MP3 - 192 kbps (Standart)",
            clip_range=ClipRange(start_seconds=15, end_seconds=45),
            ignore_ssl_errors=False,
        )
        result = service.download(req)

        self.assertTrue(saw_remote_attempt[0])
        self.assertEqual(len(trim_cmds), 1)
        self.assertIn("libmp3lame", trim_cmds[0])
        self.assertIsNotNone(result.output_file)
        assert result.output_file is not None
        self.assertEqual(result.output_file.name, "Ders Kaydi [00-15_00-45].mp3")
        self.assertTrue(result.output_file.exists())

    def test_external_ytdlp_exe_receives_selenium_cookie_when_embedded_fails(self) -> None:
        self.paths.ytdlp_exe_path.write_bytes(b"FAKE_EXE")
        captured_cmds: list[list[str]] = []

        class _FakeSeleniumStrategy(_FakeStrategy):
            def __init__(self, root_dir: Path) -> None:
                super().__init__("Selenium taze oturum çerezi")
                self.root_dir = root_dir

            def acquire(self, url: str, ignore_ssl_errors: bool = True, cancel_event=None) -> AuthContext:
                self.calls += 1
                cfile = self.root_dir / f"sel_ext_{self.calls}.txt"
                cfile.write_text("# Netscape HTTP Cookie File\n", encoding="utf-8")
                return AuthContext(name=self.name, cookiefile=cfile, cleanup_file=cfile)

        def _always_fail(opts, url, download):
            raise RuntimeError("ERROR: [youtube] 4BpWsO0uas0: Requested format is not available")

        def _fake_runner(cmd, progress_cb, cancel_event):
            captured_cmds.append(cmd)
            self.assertIn("--cookies", cmd)
            cookie_arg = Path(cmd[cmd.index("--cookies") + 1])
            self.assertTrue(cookie_arg.exists())
            return (0, "[download] 100% of 3.20MiB")

        service = DownloaderService(
            self.paths,
            ydl_factory=lambda opts: _FakeYdl(opts, _always_fail),
            strategies_factory=lambda _pref: [_FakeSeleniumStrategy(self.root)],
            external_runner=_fake_runner,
            retry_delay_seconds=0.0,
        )
        result = service.download(
            DownloadRequest(
                url="https://www.youtube.com/watch?v=4BpWsO0uas0",
                output_dir=self.paths.default_downloads_dir,
            )
        )
        self.assertEqual(result.strategy_used, "Harici yt-dlp.exe motoru")
        self.assertEqual(len(captured_cmds), 1)
        # İş bitiminde geçici Selenium çerezi temizlenmiş olmalı
        cookie_arg = Path(captured_cmds[0][captured_cmds[0].index("--cookies") + 1])
        self.assertFalse(cookie_arg.exists())

    def test_postprocessor_hook_and_requested_downloads_capture_final_filepath(self) -> None:
        final_mp4 = self.paths.default_downloads_dir / "Nihai Ders.mp4"

        def _behavior(opts, url, download):
            for hook in opts.get("progress_hooks") or []:
                hook({"status": "finished", "filename": str(self.paths.default_downloads_dir / "Nihai Ders.f299.mp4")})
            for pp_hook in opts.get("postprocessor_hooks") or []:
                pp_hook({"status": "finished", "info_dict": {"filepath": str(final_mp4)}})
            return {"title": "Nihai Ders"}

        service = DownloaderService(
            self.paths,
            ydl_factory=lambda opts: _FakeYdl(opts, _behavior),
            strategies_factory=lambda _pref: [_FakeStrategy("Çerezsiz")],
        )
        result = service.download(
            DownloadRequest(
                url="https://www.youtube.com/watch?v=dQw4w9WgXcQ",
                output_dir=self.paths.default_downloads_dir,
            )
        )
        self.assertEqual(result.output_file, final_mp4)

    def test_fetch_playlist_caches_and_refreshes_stale_selenium_cookie(self) -> None:
        calls = [0]

        class _FakeSeleniumStrategy(_FakeStrategy):
            def __init__(self, root_dir: Path) -> None:
                super().__init__("Selenium taze oturum çerezi")
                self.root_dir = root_dir

            def acquire(self, url: str, ignore_ssl_errors: bool = True, cancel_event=None) -> AuthContext:
                self.calls += 1
                cfile = self.root_dir / f"pl_cookie_{self.calls}.txt"
                cfile.write_text("# Netscape HTTP Cookie File\n", encoding="utf-8")
                return AuthContext(name=self.name, cookiefile=cfile, cleanup_file=cfile)

        selenium = _FakeSeleniumStrategy(self.root)

        def _behavior(opts, url, download):
            calls[0] += 1
            if calls[0] == 2:
                # 2. çağrıda önbellekteki çerez geçersiz düşsün -> taze çerez alınmalı
                raise RuntimeError("Sign in to confirm you're not a bot")
            return SAMPLE_PLAYLIST_INFO

        service = DownloaderService(
            self.paths,
            ydl_factory=lambda opts: _FakeYdl(opts, _behavior),
            strategies_factory=lambda _pref: [selenium],
        )
        try:
            entries1 = service.fetch_playlist_entries("https://www.youtube.com/playlist?list=PL1")
            self.assertEqual(len(entries1), 3)
            self.assertEqual(selenium.calls, 1)

            entries2 = service.fetch_playlist_entries("https://www.youtube.com/playlist?list=PL2")
            self.assertEqual(len(entries2), 3)
            # Önbellek başarısız olunca taze çerez aldı -> toplam 2 acquire çağrısı
            self.assertEqual(selenium.calls, 2)
        finally:
            service.close()

    def test_external_ytdlp_parses_title_and_filepath_and_handles_silent_cancel(self) -> None:
        self.paths.ytdlp_exe_path.write_bytes(b"FAKE_EXE")
        expected_file = self.paths.default_downloads_dir / "Fizik Dersi.mp4"

        def _always_fail(opts, url, download):
            raise RuntimeError("HTTP Error 403: Forbidden")

        def _fake_runner(cmd, progress_cb, cancel_event):
            self.assertIn("--no-simulate", cmd)
            out = (
                "[download] 100% of 10.00MiB\n"
                f"__MEB_YTD_FILEPATH__:{expected_file}\n"
                "__MEB_YTD_TITLE__:Fizik Dersi\n"
            )
            return (0, out)

        service = DownloaderService(
            self.paths,
            ydl_factory=lambda opts: _FakeYdl(opts, _always_fail),
            strategies_factory=lambda _pref: [_FakeStrategy("Çerezsiz")],
            external_runner=_fake_runner,
            retry_delay_seconds=0.0,
        )
        result = service.download(
            DownloadRequest(
                url="https://www.youtube.com/watch?v=OMwQ_i9GJbI",
                output_dir=self.paths.default_downloads_dir,
            )
        )
        self.assertEqual(result.title, "Fizik Dersi")
        self.assertEqual(result.output_file, expected_file)

        # Sessiz bekleyen bir alt süreç cancel_event ile bloke olmadan iptal edilebilmeli
        cancel = threading.Event()
        timer = threading.Timer(0.2, cancel.set)
        timer.start()
        try:
            with self.assertRaises(DownloadCancelledError):
                _default_external_runner(
                    [sys.executable, "-c", "import time; time.sleep(10)"],
                    None,
                    cancel,
                )
        finally:
            timer.cancel()

    def test_local_clip_trimming_trims_and_renames_external_subtitles(self) -> None:
        self.paths.ffmpeg_path.write_bytes(b"FAKE_FFMPEG")
        trim_cmds: list[list[str]] = []

        def _behavior(opts, url, download):
            out_dir = Path(opts["outtmpl"]).parent
            (out_dir / "Kimya Dersi.mp4").write_bytes(b"FULL_VIDEO")
            (out_dir / "Kimya Dersi.tr.srt").write_text(
                "1\n00:00:35,000 --> 00:00:40,000\nMerhaba\n", encoding="utf-8"
            )
            return {"title": "Kimya Dersi"}

        def _fake_trimmer(cmd, cancel_event):
            trim_cmds.append(cmd)
            Path(cmd[-1]).write_bytes(b"TRIMMED")
            return (0, "")

        service = DownloaderService(
            self.paths,
            ydl_factory=lambda opts: _FakeYdl(opts, _behavior),
            strategies_factory=lambda _pref: [_FakeStrategy("Çerezsiz")],
            clip_trimmer=_fake_trimmer,
            retry_delay_seconds=0.0,
        )
        req = DownloadRequest(
            url="https://www.youtube.com/watch?v=4BpWsO0uas0",
            output_dir=self.paths.default_downloads_dir,
            download_subtitles=True,
            subtitle_langs=("tr",),
            clip_range=ClipRange(start_seconds=30, end_seconds=60),
            ignore_ssl_errors=True,
        )
        service.download(req)

        # 1. çağrı video kesme, 2. çağrı altyazı kesme olmalı
        self.assertEqual(len(trim_cmds), 2)
        trimmed_sub = self.paths.default_downloads_dir / "Kimya Dersi [00-30_01-00].tr.srt"
        self.assertTrue(trimmed_sub.exists())

    def test_proxy_rate_limit_and_fast_copy_clip_command(self) -> None:
        service = DownloaderService(self.paths)
        req = DownloadRequest(
            url="https://www.youtube.com/watch?v=dQw4w9WgXcQ",
            output_dir=self.paths.default_downloads_dir,
            proxy_url="http://10.0.0.1:8080",
            rate_limit_kbps=2048,
        )
        opts = service.build_ytdlp_options(req, "bv*+ba/b", None, AuthContext(name="test"))
        self.assertEqual(opts["proxy"], "http://10.0.0.1:8080")
        self.assertEqual(opts["ratelimit"], 2048 * 1024)

        cmd = service.build_ytdlp_exe_command(req, "bv*+ba/b", None)
        self.assertIn("--proxy", cmd)
        self.assertIn("http://10.0.0.1:8080", cmd)
        self.assertIn("--limit-rate", cmd)
        self.assertIn("2048K", cmd)

        fast_cmd = build_local_trim_command(
            Path("ffmpeg.exe"),
            Path("in.mp4"),
            Path("out.mp4"),
            ClipRange(10, 30),
            DownloadMode.MP4,
            cut_mode=ClipCutMode.FAST_COPY,
        )
        self.assertIn("-c", fast_cmd)
        self.assertIn("copy", fast_cmd)
        self.assertNotIn("libx264", fast_cmd)

        accurate_cmd = build_local_trim_command(
            Path("ffmpeg.exe"),
            Path("in.mp4"),
            Path("out.mp4"),
            ClipRange(10, 30),
            DownloadMode.MP4,
            cut_mode=ClipCutMode.ACCURATE_H264,
        )
        self.assertIn("libx264", accurate_cmd)
        # Çoklu ses izlerinin klip kesiminde korunması için 0:a? kullanılmalı
        self.assertIn("0:a?", fast_cmd)
        self.assertIn("0:a?", accurate_cmd)

    def test_multi_audio_and_single_dub_options_and_external_exe_args(self) -> None:
        service = DownloaderService(self.paths)

        dual_req = DownloadRequest(
            url="https://www.youtube.com/watch?v=dQw4w9WgXcQ",
            output_dir=self.paths.default_downloads_dir,
            mode=DownloadMode.MP4,
            selected_label="MP4 - 1080p (Varsa)",
            profile=VideoProfile.SMARTBOARD_H264,
            audio_langs=("tr", "en"),
            multi_audio=True,
        )
        opts = service.build_ytdlp_options(dual_req, "bv*+ba[language^=tr]+ba[language^=en]", None, AuthContext(name="test"))
        self.assertTrue(opts.get("allow_multiple_audio_streams"))
        self.assertIn("[tr+en]", opts["outtmpl"])

        exe_cmd = service.build_ytdlp_exe_command(dual_req, "bv*+ba[language^=tr]+ba[language^=en]", None)
        self.assertIn("--audio-multistreams", exe_cmd)
        self.assertTrue(any("[tr+en]" in arg for arg in exe_cmd))

        # Tekli dublajda --audio-multistreams olmamalı ancak [tr] etiketi eklenmeli
        single_dub_req = DownloadRequest(
            url="https://www.youtube.com/watch?v=dQw4w9WgXcQ",
            output_dir=self.paths.default_downloads_dir,
            mode=DownloadMode.MP4,
            audio_langs=("tr",),
            multi_audio=False,
        )
        single_opts = service.build_ytdlp_options(single_dub_req, "bv*+ba[language^=tr]", None, AuthContext(name="test"))
        self.assertNotIn("allow_multiple_audio_streams", single_opts)
        self.assertIn("[tr]", single_opts["outtmpl"])

        single_exe = service.build_ytdlp_exe_command(single_dub_req, "bv*+ba[language^=tr]", None)
        self.assertNotIn("--audio-multistreams", single_exe)
        self.assertTrue(any("[tr]" in arg for arg in single_exe))

        # İndirme akışının çoklu dublaj bayrağını ve format seçicisini motorla buluşturması
        captured_opts: list[dict] = []

        class _CaptureYdl:
            def __init__(self, options: dict) -> None:
                captured_opts.append(options)

            def __enter__(self):
                return self

            def __exit__(self, *_a) -> None:
                return None

            def extract_info(self, _url: str, download: bool = True) -> dict:
                return {"title": "Çoklu Dublaj Dersi", "filepath": str(self.paths.default_downloads_dir / "out.mp4")}

        class _SimpleStrategy:
            name = "Çerezsiz test"

            def acquire(self, *_a, **_kw) -> AuthContext:
                return AuthContext(name="Çerezsiz test")

        _CaptureYdl.paths = self.paths  # type: ignore[attr-defined]
        dl_service = DownloaderService(
            self.paths,
            ydl_factory=_CaptureYdl,
            strategies_factory=lambda _pref: [_SimpleStrategy()],
        )
        res = dl_service.download(dual_req)
        self.assertEqual(res.title, "Çoklu Dublaj Dersi")
        self.assertTrue(captured_opts)
        self.assertTrue(captured_opts[0].get("allow_multiple_audio_streams"))
        self.assertIn("language^=tr", captured_opts[0]["format"])
        self.assertIn("language^=en", captured_opts[0]["format"])


if __name__ == "__main__":
    unittest.main()
