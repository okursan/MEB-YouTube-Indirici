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
    build_subtitle_embed_command,
    classify_ytdlp_error,
    expand_subtitle_lang_candidates,
    to_iso639_2,
)
from meb_ytd.domain.exceptions import (
    AuthRequiredError,
    DiskWriteError,
    DownloadCancelledError,
    FfmpegRequiredError,
    FormatNotFoundError,
    SubtitleDownloadError,
)
from meb_ytd.domain.models import (
    ClipCutMode,
    ClipRange,
    DownloadMode,
    DownloadRequest,
    MediaFormat,
    OutputFormat,
    ProgressInfo,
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
        self.assertEqual(
            seen_formats,
            [
                "bv*[height<=1080]+ba[ext=m4a]/bv*[height<=1080]+ba/b[height<=1080]",
                "bv*+ba[ext=m4a]/bv*+ba/b",
            ],
        )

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

    def test_subtitle_429_rescue_downloads_with_alternate_client_and_embeds_via_ffmpeg(self) -> None:
        # Gerçekçi akış: 1. denemede tr altyazısı 429 verir -> video iner -> kurtarma adımı
        # android/çerez istemcisiyle .vtt indirir -> FFmpeg ile MP4'e gömer -> uyarı temizlenir!
        self.paths.ffmpeg_path.parent.mkdir(parents=True, exist_ok=True)
        self.paths.ffmpeg_path.write_bytes(b"fake-ffmpeg")

        video_file = self.paths.default_downloads_dir / "Bitkiler [en+fr].mp4"
        embed_cmds: list[list[str]] = []

        def _fake_trimmer(cmd: list[str], _cancel) -> tuple[int, str]:
            embed_cmds.append(cmd)
            out_path = Path(cmd[-1])
            out_path.write_bytes(b"mp4-with-embedded-turkish-sub")
            return (0, "")

        def _behavior(opts: dict, _url: str, _download: bool) -> dict:
            if opts.get("skip_download") and opts.get("writesubtitles"):
                # Alternatif android istemcisi altyazıyı kurtarsın
                clients = ((opts.get("extractor_args") or {}).get("youtube") or {}).get(
                    "player_client"
                )
                if clients == ["android"]:
                    outtmpl = Path(opts["outtmpl"])
                    sub_out = outtmpl.parent / "rescued.tr.vtt"
                    sub_out.write_text("WEBVTT\n\n00:00:01.000 --> 00:00:03.000\nMerhaba\n", encoding="utf-8")
                    return {"title": "Bitkiler"}
                raise RuntimeError("ERROR: Unable to download video subtitles for 'tr': HTTP Error 429: Too Many Requests")

            if opts.get("writesubtitles"):
                raise RuntimeError("ERROR: Unable to download video subtitles for 'tr': HTTP Error 429: Too Many Requests")

            video_file.parent.mkdir(parents=True, exist_ok=True)
            video_file.write_bytes(b"raw-mp4-video-dual-audio")
            return {"title": "Bitkiler", "filepath": str(video_file)}

        s1 = _FakeStrategy("Çerezsiz varsayılan istemci")
        service = DownloaderService(
            self.paths,
            ydl_factory=lambda opts: _FakeYdl(opts, _behavior),
            strategies_factory=lambda _pref: [s1],
            clip_trimmer=_fake_trimmer,
            subtitle_retry_sleep_seconds=0,
        )
        req = DownloadRequest(
            url="https://www.youtube.com/watch?v=Ts7477HNuoY",
            output_dir=self.paths.default_downloads_dir,
            mode=DownloadMode.MP4,
            audio_langs=("en", "fr"),
            multi_audio=True,
            download_subtitles=True,
            embed_subtitles=True,
            subtitle_langs=("tr",),
            include_auto_subtitles=True,
        )
        res = service.download(req)

        self.assertEqual(res.subtitle_warning, "")
        self.assertEqual(len(embed_cmds), 1)
        self.assertIn("-map", embed_cmds[0])
        self.assertIn("0", embed_cmds[0])
        self.assertIn("-0:s", embed_cmds[0])
        self.assertIn("mov_text", embed_cmds[0])
        self.assertIn("language=tur", embed_cmds[0])
        self.assertEqual(video_file.read_bytes(), b"mp4-with-embedded-turkish-sub")

    def test_subtitle_429_rescue_multi_lang_saves_second_lang_when_first_blocked(self) -> None:
        # tr,en-orig seçildiğinde tr tüm stratejilerde 429 alsa bile en-orig kurtarılıp kaydedilmeli
        video_file = self.paths.default_downloads_dir / "Belgesel.mp4"

        def _behavior(opts: dict, _url: str, _download: bool) -> dict:
            if opts.get("skip_download") and opts.get("writesubtitles"):
                langs = opts.get("subtitleslangs") or []
                if langs == ["en-orig"]:
                    outtmpl = Path(opts["outtmpl"])
                    sub_out = outtmpl.parent / "rescued.en-orig.vtt"
                    sub_out.write_text("WEBVTT\n\n00:00:01.000 --> 00:00:02.000\nHello\n", encoding="utf-8")
                    return {"title": "Belgesel"}
                raise RuntimeError("ERROR: Unable to download video subtitles for 'tr': HTTP Error 429: Too Many Requests")

            if opts.get("writesubtitles"):
                raise RuntimeError("ERROR: Unable to download video subtitles for 'tr': HTTP Error 429: Too Many Requests")

            video_file.parent.mkdir(parents=True, exist_ok=True)
            video_file.write_bytes(b"mp4-data")
            return {"title": "Belgesel", "filepath": str(video_file)}

        service = DownloaderService(
            self.paths,
            ydl_factory=lambda opts: _FakeYdl(opts, _behavior),
            strategies_factory=lambda _pref: [_FakeStrategy("Çerezsiz varsayılan istemci")],
            subtitle_retry_sleep_seconds=0,
        )
        req = DownloadRequest(
            url="https://www.youtube.com/watch?v=Ts7477HNuoY",
            output_dir=self.paths.default_downloads_dir,
            mode=DownloadMode.MP4,
            download_subtitles=True,
            embed_subtitles=False,
            subtitle_langs=("tr", "en-orig"),
            include_auto_subtitles=True,
        )
        res = service.download(req)

        saved_sub = self.paths.default_downloads_dir / "Belgesel.en-orig.vtt"
        self.assertTrue(saved_sub.exists())
        self.assertIn("tr", res.subtitle_warning)
        self.assertIn("en-orig", res.subtitle_warning)

    def test_subtitle_helpers_vtt_format_and_subtitles_only_exe_command(self) -> None:
        self.assertEqual(to_iso639_2("tr"), "tur")
        self.assertEqual(to_iso639_2("en-orig"), "eng")
        self.assertEqual(to_iso639_2("fr-orig"), "fra")
        self.assertEqual(expand_subtitle_lang_candidates("en", include_auto=True), ("en", "en-orig"))
        self.assertEqual(expand_subtitle_lang_candidates("en-orig", include_auto=True), ("en-orig", "en"))
        self.assertEqual(expand_subtitle_lang_candidates("tr", include_auto=False), ("tr",))

        service = DownloaderService(self.paths, subtitle_retry_sleep_seconds=3)
        req = DownloadRequest(
            url="https://www.youtube.com/watch?v=Ts7477HNuoY",
            output_dir=self.paths.default_downloads_dir,
            download_subtitles=True,
            subtitle_langs=("tr",),
            include_auto_subtitles=True,
        )
        opts = service.build_ytdlp_options(
            req, "bv*+ba/b", None, AuthContext(name="test"), subtitles_only=True
        )
        self.assertTrue(opts["skip_download"])
        self.assertEqual(opts["subtitlesformat"], "vtt/srt/best")
        self.assertEqual(opts["sleep_subtitles"], 3)
        self.assertEqual(opts["sleep_interval_requests"], 1)
        self.assertNotIn("postprocessors", opts)

        exe_cmd = service.build_ytdlp_exe_command(
            req, "bv*+ba/b", None, subtitles_only=True
        )
        self.assertIn("--skip-download", exe_cmd)
        self.assertIn("vtt/srt/best", exe_cmd)
        self.assertIn("--sleep-subtitles", exe_cmd)
        self.assertNotIn("-f", exe_cmd)

        embed_cmd = build_subtitle_embed_command(
            Path("ffmpeg.exe"),
            Path("video.mp4"),
            [(Path("a.vtt"), "tr"), (Path("b.vtt"), "en-orig")],
            Path("out.mp4"),
        )
        self.assertIn("language=tur", embed_cmd)
        self.assertIn("language=eng", embed_cmd)
        self.assertIn("1:0", embed_cmd)
        self.assertIn("2:0", embed_cmd)
        self.assertIn("mov_text", embed_cmd)
        self.assertIn("+faststart", embed_cmd)

        # MKV çoklu altyazı gömme komutu: srt kodeği kullanmalı, MP4 faststart olmamalı
        mkv_embed_cmd = build_subtitle_embed_command(
            Path("ffmpeg.exe"),
            Path("video.mkv"),
            [(Path("a.vtt"), "tr"), (Path("b.vtt"), "en-orig")],
            Path("out.mkv"),
        )
        self.assertIn("srt", mkv_embed_cmd)
        self.assertNotIn("mov_text", mkv_embed_cmd)
        self.assertNotIn("+faststart", mkv_embed_cmd)
        self.assertIn("language=tur", mkv_embed_cmd)
        self.assertIn("language=eng", mkv_embed_cmd)

    def test_extended_output_formats_options_exe_and_trim_commands(self) -> None:
        service = DownloaderService(self.paths, subtitle_retry_sleep_seconds=0)

        # MKV + çoklu dublaj + çoklu altyazı gömme
        mkv_req = DownloadRequest(
            url="https://www.youtube.com/watch?v=Ts7477HNuoY",
            output_dir=self.paths.default_downloads_dir,
            mode=DownloadMode.MP4,
            output_format=OutputFormat.MKV,
            audio_langs=("tr", "en"),
            multi_audio=True,
            download_subtitles=True,
            embed_subtitles=True,
            subtitle_langs=("tr", "en"),
        )
        mkv_opts = service.build_ytdlp_options(mkv_req, "bv*+ba", None, AuthContext(name="test"))
        self.assertEqual(mkv_opts["merge_output_format"], "mkv")
        self.assertTrue(mkv_opts.get("allow_multiple_audio_streams"))
        self.assertEqual(mkv_opts["subtitleslangs"], ["tr", "en"])
        self.assertTrue(any(pp["key"] == "FFmpegEmbedSubtitle" for pp in mkv_opts["postprocessors"]))

        mkv_exe = service.build_ytdlp_exe_command(mkv_req, "bv*+ba", None)
        self.assertIn("--merge-output-format", mkv_exe)
        self.assertIn("mkv", mkv_exe)
        self.assertIn("--audio-multistreams", mkv_exe)
        self.assertIn("--embed-subs", mkv_exe)
        self.assertIn("tr,en", mkv_exe)

        # M4A / WAV / FLAC ses formatları
        for fmt, expected_codec in (
            (OutputFormat.M4A, "m4a"),
            (OutputFormat.WAV, "wav"),
            (OutputFormat.FLAC, "flac"),
        ):
            a_req = DownloadRequest(
                url="https://www.youtube.com/watch?v=Ts7477HNuoY",
                output_dir=self.paths.default_downloads_dir,
                mode=DownloadMode.MP3,
                output_format=fmt,
            )
            a_opts = service.build_ytdlp_options(a_req, "ba/b", None, AuthContext(name="test"))
            self.assertEqual(a_opts["postprocessors"][0]["preferredcodec"], expected_codec)
            self.assertEqual(a_opts["postprocessors"][0]["preferredquality"], "0")
            a_exe = service.build_ytdlp_exe_command(a_req, "ba/b", None)
            self.assertIn("--audio-format", a_exe)
            self.assertIn(expected_codec, a_exe)

        # Yerel FFmpeg klip kesimi (MKV / M4A / WAV / FLAC)
        mkv_trim = build_local_trim_command(
            Path("ffmpeg.exe"),
            Path("in.mkv"),
            Path("out.mkv"),
            ClipRange(10, 40),
            DownloadMode.MP4,
            cut_mode=ClipCutMode.ACCURATE_H264,
            output_format=OutputFormat.MKV,
        )
        self.assertIn("srt", mkv_trim)
        self.assertNotIn("+faststart", mkv_trim)

        m4a_fast = build_local_trim_command(
            Path("ffmpeg.exe"),
            Path("in.m4a"),
            Path("out.m4a"),
            ClipRange(10, 40),
            DownloadMode.MP3,
            cut_mode=ClipCutMode.FAST_COPY,
            output_format=OutputFormat.M4A,
        )
        self.assertIn("copy", m4a_fast)

        wav_trim = build_local_trim_command(
            Path("ffmpeg.exe"),
            Path("in.wav"),
            Path("out.wav"),
            ClipRange(10, 40),
            DownloadMode.MP3,
            output_format=OutputFormat.WAV,
        )
        self.assertIn("pcm_s16le", wav_trim)

        flac_trim = build_local_trim_command(
            Path("ffmpeg.exe"),
            Path("in.flac"),
            Path("out.flac"),
            ClipRange(10, 40),
            DownloadMode.MP3,
            output_format=OutputFormat.FLAC,
        )
        self.assertIn("flac", flac_trim)

    def test_mkv_multi_subtitle_429_rescue_embeds_all_rescued_tracks(self) -> None:
        self.paths.ffmpeg_path.parent.mkdir(parents=True, exist_ok=True)
        self.paths.ffmpeg_path.write_bytes(b"fake-ffmpeg")

        mkv_file = self.paths.default_downloads_dir / "Belgesel [tr+en].mkv"
        embed_cmds: list[list[str]] = []

        def _fake_trimmer(cmd: list[str], _cancel) -> tuple[int, str]:
            embed_cmds.append(cmd)
            Path(cmd[-1]).write_bytes(b"mkv-with-multi-subs")
            return (0, "")

        def _behavior(opts: dict, _url: str, _download: bool) -> dict:
            if opts.get("skip_download") and opts.get("writesubtitles"):
                langs = opts.get("subtitleslangs") or []
                if langs:
                    lang = langs[0]
                    outtmpl = Path(opts["outtmpl"])
                    (outtmpl.parent / f"rescued.{lang}.vtt").write_text(
                        f"WEBVTT\n\n00:00:01.000 --> 00:00:02.000\nSub {lang}\n",
                        encoding="utf-8",
                    )
                    return {"title": "Belgesel"}
            if opts.get("writesubtitles"):
                raise RuntimeError("ERROR: Unable to download video subtitles for 'tr': HTTP Error 429: Too Many Requests")
            mkv_file.parent.mkdir(parents=True, exist_ok=True)
            mkv_file.write_bytes(b"raw-mkv")
            return {"title": "Belgesel", "filepath": str(mkv_file)}

        service = DownloaderService(
            self.paths,
            ydl_factory=lambda opts: _FakeYdl(opts, _behavior),
            strategies_factory=lambda _pref: [_FakeStrategy("Çerezsiz varsayılan istemci")],
            clip_trimmer=_fake_trimmer,
            subtitle_retry_sleep_seconds=0,
        )
        req = DownloadRequest(
            url="https://www.youtube.com/watch?v=Ts7477HNuoY",
            output_dir=self.paths.default_downloads_dir,
            mode=DownloadMode.MP4,
            output_format=OutputFormat.MKV,
            audio_langs=("tr", "en"),
            multi_audio=True,
            download_subtitles=True,
            embed_subtitles=True,
            subtitle_langs=("tr", "en-orig"),
            include_auto_subtitles=True,
        )
        res = service.download(req)

        self.assertEqual(res.subtitle_warning, "")
        self.assertEqual(res.effective_output_format, OutputFormat.MKV)
        self.assertEqual(len(embed_cmds), 1)
        self.assertIn("srt", embed_cmds[0])
        self.assertIn("language=tur", embed_cmds[0])
        self.assertIn("language=eng", embed_cmds[0])
        self.assertEqual(mkv_file.read_bytes(), b"mkv-with-multi-subs")

    def test_classify_ffmpeg_missing_error_stops_immediately_without_selenium_or_external_fallback(
        self,
    ) -> None:
        self.paths.ytdlp_exe_path.write_bytes(b"FAKE_EXE")
        err_text = "ERROR: You have requested merging of multiple formats but ffmpeg is not installed. Aborting"
        self.assertIsInstance(classify_ytdlp_error(RuntimeError(err_text)), FfmpegRequiredError)

        s1 = _FakeStrategy("Birinci")
        s2 = _FakeStrategy("Selenium taze oturum çerezi")
        ext_called = [False]

        def _behavior(opts, url, download):
            raise RuntimeError(err_text)

        def _ext_runner(cmd, progress_cb, cancel_event):
            ext_called[0] = True
            return (0, "")

        service = DownloaderService(
            self.paths,
            ydl_factory=lambda opts: _FakeYdl(opts, _behavior),
            strategies_factory=lambda _pref: [s1, s2],
            external_runner=_ext_runner,
            require_ffmpeg_precheck=False,
        )
        req = DownloadRequest(
            url="https://www.youtube.com/watch?v=ci3yjH4NIuc",
            output_dir=self.paths.default_downloads_dir,
        )
        with self.assertRaises(FfmpegRequiredError):
            service.download(req)

        self.assertEqual(s1.calls, 1)
        self.assertEqual(s2.calls, 0)
        self.assertFalse(ext_called[0])

    def test_ffmpeg_precheck_blocks_merge_download_when_missing_or_corrupt_but_allows_muxed_mp4(
        self,
    ) -> None:
        s1 = _FakeStrategy("Çerezsiz")
        vp9_616 = MediaFormat(
            label="1080p (mp4, 30fps, VP9) [616]",
            mode=DownloadMode.MP4,
            format_selector="616+ba[ext=m4a]/616+ba",
            height=1080,
            acodec="none",
            vcodec="vp09.00.40.08",
            format_id="616",
        )
        muxed_18 = MediaFormat(
            label="360p (mp4, H.264) [18]",
            mode=DownloadMode.MP4,
            format_selector="18",
            height=360,
            acodec="mp4a.40.2",
            vcodec="avc1.42001E",
            format_id="18",
        )

        def _ok_behavior(opts, url, download):
            return {"title": "OK Video"}

        service = DownloaderService(
            self.paths,
            ydl_factory=lambda opts: _FakeYdl(opts, _ok_behavior),
            strategies_factory=lambda _pref: [s1],
            require_ffmpeg_precheck=True,
            ffmpeg_verifier=lambda _p: False,
        )
        merge_req = DownloadRequest(
            url="https://www.youtube.com/watch?v=ci3yjH4NIuc",
            output_dir=self.paths.default_downloads_dir,
            selected_label=vp9_616.label,
            selected_format=vp9_616,
        )
        # 1) ffmpeg.exe yok -> strateji çalışmadan hata vermeli
        with self.assertRaises(FfmpegRequiredError):
            service.download(merge_req)
        self.assertEqual(s1.calls, 0)

        # 2) 0 baytlık bozuk ffmpeg.exe -> yine engellemeli
        self.paths.ffmpeg_path.write_bytes(b"")
        with self.assertRaises(FfmpegRequiredError):
            service.download(merge_req)
        self.assertEqual(s1.calls, 0)

        # 3) Dolu ama çalışmayan ffmpeg.exe (verifier=False) -> yine engellemeli
        self.paths.ffmpeg_path.write_bytes(b"CORRUPT")
        with self.assertRaises(FfmpegRequiredError):
            service.download(merge_req)
        self.assertEqual(s1.calls, 0)

        # 4) Sesli tek akış (18, klip/gömülü altyazı yok) -> FFmpeg olmadan da çalışmalı
        muxed_req = DownloadRequest(
            url="https://www.youtube.com/watch?v=ci3yjH4NIuc",
            output_dir=self.paths.default_downloads_dir,
            selected_label=muxed_18.label,
            selected_format=muxed_18,
        )
        res = service.download(muxed_req)
        self.assertEqual(res.title, "OK Video")
        self.assertEqual(s1.calls, 1)

    def test_external_ytdlp_command_enforces_abort_on_error_and_rejects_unmerged_output(self) -> None:
        self.paths.ytdlp_exe_path.write_bytes(b"FAKE_EXE")
        req = DownloadRequest(
            url="https://www.youtube.com/watch?v=ci3yjH4NIuc",
            output_dir=self.paths.default_downloads_dir,
            selected_label="MP4 - 1080p (Varsa)",
        )
        service = DownloaderService(
            self.paths,
            ydl_factory=lambda opts: _FakeYdl(opts, lambda *_: (_ for _ in ()).throw(RuntimeError("HTTP Error 403"))),
            strategies_factory=lambda _pref: [_FakeStrategy("Çerezsiz")],
            require_ffmpeg_precheck=False,
        )
        cmd = service.build_ytdlp_exe_command(req, "616+ba[ext=m4a]/616+ba", None)
        self.assertIn("--abort-on-error", cmd)
        self.assertNotIn("--no-warnings", cmd)

        outputs = [
            (
                0,
                "WARNING: You have requested merging of multiple formats but ffmpeg is not installed. "
                "The formats won't be merged.",
            ),
            (
                0,
                "__MEB_YTD_FILEPATH__:C:\\out\\video.f616.mp4\n"
                "__MEB_YTD_FILEPATH__:C:\\out\\video.f251.webm\n",
            ),
            (
                0,
                "__MEB_YTD_FILEPATH__:C:\\out\\video.f616.mp4\n",
            ),
        ]
        for ret_code, fake_out in outputs:
            ext_service = DownloaderService(
                self.paths,
                ydl_factory=lambda opts: _FakeYdl(
                    opts, lambda *_: (_ for _ in ()).throw(RuntimeError("HTTP Error 403"))
                ),
                strategies_factory=lambda _pref: [_FakeStrategy("Çerezsiz")],
                external_runner=lambda _c, _p, _e, r=(ret_code, fake_out): r,
                require_ffmpeg_precheck=False,
            )
            with self.assertRaises(FfmpegRequiredError):
                ext_service.download(req)

    def test_external_runner_parses_speed_and_eta(self) -> None:
        events: list[ProgressInfo] = []
        line = "[download]  45.2% of ~ 120.50MiB at  3.25MiB/s ETA 00:21"
        rc, _out = _default_external_runner(
            [sys.executable, "-c", f"print({line!r})"],
            events.append,
            None,
        )
        self.assertEqual(rc, 0)
        self.assertEqual(len(events), 1)
        self.assertAlmostEqual(events[0].percent, 45.2, places=1)
        self.assertEqual(events[0].speed_text, "3.25MiB/s")
        self.assertEqual(events[0].eta_text, "00:21")

    def test_clip_subtitle_429_rescue_trims_before_embedding(self) -> None:
        self.paths.ffmpeg_path.write_bytes(b"FAKE_FFMPEG")
        clip_cmds: list[list[str]] = []
        sub_file_holder: list[Path] = []
        output_mp4 = self.paths.default_downloads_dir / "clipped.mp4"

        def _behavior(opts, url, download):
            if opts.get("skip_download"):
                out_dir = Path(opts["outtmpl"]).parent
                sub_path = out_dir / "rescued.tr.vtt"
                sub_path.write_text("WEBVTT\n\n00:00:35.000 --> 00:00:40.000\nMerhaba\n", encoding="utf-8")
                sub_file_holder.append(sub_path)
                return {"title": "Klip Video"}
            if opts.get("writesubtitles"):
                raise RuntimeError("ERROR: Unable to download video subtitles for 'tr': HTTP Error 429: Too Many Requests")
            output_mp4.write_bytes(b"VIDEO")
            return {"title": "Klip Video", "filepath": str(output_mp4)}

        def _fake_trimmer(cmd, cancel_event):
            clip_cmds.append(cmd)
            Path(cmd[-1]).write_bytes(b"OK_OUTPUT")
            return (0, "")

        service = DownloaderService(
            self.paths,
            ydl_factory=lambda opts: _FakeYdl(opts, _behavior),
            strategies_factory=lambda _pref: [_FakeStrategy("Çerezsiz")],
            clip_trimmer=_fake_trimmer,
            retry_delay_seconds=0.0,
            subtitle_retry_sleep_seconds=0,
        )
        req = DownloadRequest(
            url="https://www.youtube.com/watch?v=dQw4w9WgXcQ",
            output_dir=self.paths.default_downloads_dir,
            mode=DownloadMode.MP4,
            download_subtitles=True,
            embed_subtitles=True,
            subtitle_langs=("tr",),
            clip_range=ClipRange(30, 60),
            ignore_ssl_errors=False,
        )
        result = service.download(req)
        self.assertEqual(result.output_file, output_mp4)
        self.assertGreaterEqual(len(clip_cmds), 2)
        trim_cmd = clip_cmds[0]
        embed_cmd = clip_cmds[1]
        self.assertIn("-ss", trim_cmd)
        self.assertIn("30", trim_cmd)
        self.assertIn("-t", trim_cmd)
        self.assertIn("30", trim_cmd)
        trimmed_path_str = trim_cmd[-1]
        self.assertIn("trimmed_", trimmed_path_str)
        self.assertIn(trimmed_path_str, embed_cmd)

    def test_strategy1_subtitle_429_then_403_preserves_subtitles_for_strategy2(self) -> None:
        s1 = _FakeStrategy("Birinci")
        s2 = _FakeStrategy("İkinci")
        s2_seen_writesubs: list[bool] = []
        calls = [0]

        def _behavior(opts, url, download):
            calls[0] += 1
            if calls[0] == 1:
                raise RuntimeError("ERROR: Unable to download video subtitles for 'tr': HTTP Error 429: Too Many Requests")
            if calls[0] == 2:
                raise RuntimeError("ERROR: HTTP Error 403: Forbidden")
            s2_seen_writesubs.append(bool(opts.get("writesubtitles")))
            return {"title": "İkinci Strateji"}

        service = DownloaderService(
            self.paths,
            ydl_factory=lambda opts: _FakeYdl(opts, _behavior),
            strategies_factory=lambda _pref: [s1, s2],
            retry_delay_seconds=0.0,
        )
        req = DownloadRequest(
            url="https://www.youtube.com/watch?v=dQw4w9WgXcQ",
            output_dir=self.paths.default_downloads_dir,
            download_subtitles=True,
            subtitle_langs=("tr",),
        )
        result = service.download(req)
        self.assertEqual(result.strategy_used, "İkinci")
        self.assertEqual(s2_seen_writesubs, [True])

    def test_external_ytdlp_subtitle_429_triggers_rescue(self) -> None:
        self.paths.ytdlp_exe_path.write_bytes(b"FAKE_EXE")
        out_mp4 = self.paths.default_downloads_dir / "Ext Video.mp4"
        ext_calls: list[list[str]] = []
        rescue_called = [False]

        def _always_403(opts, url, download):
            raise RuntimeError("HTTP Error 403: Forbidden")

        def _fake_runner(cmd, progress_cb, cancel_event):
            ext_calls.append(cmd)
            if len(ext_calls) == 1:
                return (1, "ERROR: Unable to download video subtitles for 'tr': HTTP Error 429: Too Many Requests")
            out_mp4.write_bytes(b"MP4")
            return (0, f"__MEB_YTD_TITLE__:Ext Video\n__MEB_YTD_FILEPATH__:{out_mp4}\n")

        service = DownloaderService(
            self.paths,
            ydl_factory=lambda opts: _FakeYdl(opts, _always_403),
            strategies_factory=lambda _pref: [_FakeStrategy("Çerezsiz")],
            external_runner=_fake_runner,
            require_ffmpeg_precheck=False,
        )

        def _fake_rescue(orig_req, output_file, **_kw):
            rescue_called[0] = True
            self.assertEqual(output_file, out_mp4)
            return (["tr"], "")

        service._rescue_subtitles_for_file = _fake_rescue  # type: ignore[method-assign]
        req = DownloadRequest(
            url="https://www.youtube.com/watch?v=dQw4w9WgXcQ",
            output_dir=self.paths.default_downloads_dir,
            download_subtitles=True,
            embed_subtitles=True,
            subtitle_langs=("tr",),
        )
        result = service.download(req)
        self.assertEqual(result.strategy_used, "Harici yt-dlp.exe motoru")
        self.assertTrue(rescue_called[0])
        self.assertIn("--write-subs", ext_calls[0])
        self.assertNotIn("--write-subs", ext_calls[1])

    def test_selenium_third_retry_pass_after_cached_failure_and_403(self) -> None:
        cached = self.root / "cached_sel.txt"
        cached.write_text("# Netscape HTTP Cookie File\n", encoding="utf-8")

        class _FakeSeleniumStrategy(_FakeStrategy):
            def __init__(self, root_dir: Path) -> None:
                super().__init__("Selenium taze oturum çerezi")
                self.root_dir = root_dir

            def acquire(self, url: str, ignore_ssl_errors: bool = True, cancel_event=None) -> AuthContext:
                self.calls += 1
                cfile = self.root_dir / f"fresh_{self.calls}.txt"
                cfile.write_text("# Netscape HTTP Cookie File\n", encoding="utf-8")
                return AuthContext(name=self.name, cookiefile=cfile, cleanup_file=cfile)

        selenium = _FakeSeleniumStrategy(self.root)
        attempts = [0]

        def _behavior(opts, url, download):
            attempts[0] += 1
            if attempts[0] in (1, 2):
                raise RuntimeError("ERROR: HTTP Error 403: Forbidden")
            return {"title": "Üçüncü Geçiş Başarılı"}

        service = DownloaderService(
            self.paths,
            ydl_factory=lambda opts: _FakeYdl(opts, _behavior),
            strategies_factory=lambda _pref: [selenium],
            retry_delay_seconds=0.0,
        )
        try:
            service._store_cached_selenium_cookie(cached)
            req = DownloadRequest(
                url="https://www.youtube.com/watch?v=dQw4w9WgXcQ",
                output_dir=self.paths.default_downloads_dir,
            )
            result = service.download(req)
            self.assertEqual(result.title, "Üçüncü Geçiş Başarılı")
            self.assertEqual(attempts[0], 3)
            self.assertEqual(selenium.calls, 2)
        finally:
            service.close()

    def test_m4a_bitrate_template_sanitization_subfolder_finder_lazy_playlist_and_cookie_refcount(self) -> None:
        from meb_ytd.core.downloader import _find_downloaded_media_file, _sanitize_filename_template

        service = DownloaderService(
            self.paths,
            strategies_factory=lambda _pref: [_FakeStrategy("Çerezsiz")],
            require_ffmpeg_precheck=False,
        )
        # 1) M4A açık bit hızı aktarılmalı; None ise "0" kalmalı
        m4a_req = DownloadRequest(
            url="https://www.youtube.com/watch?v=dQw4w9WgXcQ",
            output_dir=self.paths.default_downloads_dir,
            mode=DownloadMode.MP3,
            output_format=OutputFormat.M4A,
            filename_template=r"C:\..\..\evil\%(uploader)s/%(title)s.%(ext)s",
        )
        opts_192 = service.build_ytdlp_options(m4a_req, "ba/b", 192, AuthContext(name="test"))
        self.assertEqual(opts_192["postprocessors"][0]["preferredquality"], "192")
        self.assertNotIn("..", opts_192["outtmpl"])
        self.assertTrue(
            opts_192["outtmpl"].replace("\\", "/").endswith("evil/%(uploader)s/%(title)s.%(ext)s")
        )

        exe_192 = service.build_ytdlp_exe_command(m4a_req, "ba/b", 192)
        self.assertEqual(exe_192[exe_192.index("--audio-quality") + 1], "192K")
        self.assertNotIn("..", exe_192[exe_192.index("-o") + 1])

        opts_auto = service.build_ytdlp_options(m4a_req, "ba/b", None, AuthContext(name="test"))
        self.assertEqual(opts_auto["postprocessors"][0]["preferredquality"], "0")
        exe_auto = service.build_ytdlp_exe_command(m4a_req, "ba/b", None)
        self.assertEqual(exe_auto[exe_auto.index("--audio-quality") + 1], "0")
        self.assertEqual(_sanitize_filename_template("../../"), "%(title)s.%(ext)s")

        # 2) Alt klasörlü şablonlarda _find_downloaded_media_file dosyayı bulmalı
        with tempfile.TemporaryDirectory() as tmp:
            sub = Path(tmp) / "Kanal"
            sub.mkdir()
            nested_mp4 = sub / "Ders.mp4"
            nested_mp4.write_bytes(b"MP4DATA")
            self.assertEqual(
                _find_downloaded_media_file(Path(tmp), DownloadMode.MP4, hint=nested_mp4),
                nested_mp4,
            )
            self.assertEqual(
                _find_downloaded_media_file(Path(tmp), DownloadMode.MP4),
                nested_mp4,
            )

        # 3) Lazy playlist generator YoutubeDL açıkken tüketilmeli
        class _LazyYdl:
            def __init__(self) -> None:
                self.closed = False

            def __enter__(self):
                return self

            def __exit__(self, *_a):
                self.closed = True

            def extract_info(self, _url, download=False):
                def _gen():
                    if self.closed:
                        raise RuntimeError("YDL kapandıktan sonra generator okundu!")
                    yield {"id": "a1", "title": "Bir", "duration": 10}
                    yield {"id": "b2", "title": "İki", "duration": 20}

                return {"entries": _gen()}

        pl_service = DownloaderService(
            self.paths,
            ydl_factory=lambda _opts: _LazyYdl(),
            strategies_factory=lambda _pref: [_FakeStrategy("Çerezsiz")],
        )
        entries = pl_service.fetch_playlist_entries("https://www.youtube.com/playlist?list=PLLAZY")
        self.assertEqual([e.title for e in entries], ["Bir", "İki"])

        # 4) Önbellekteki Selenium çerezi başka bir AuthContext tutarken silinmemeli
        class _FakeSel(_FakeStrategy):
            def __init__(self) -> None:
                super().__init__("Selenium taze oturum çerezi")

        cookie_file = self.root / "shared_sel.txt"
        cookie_file.write_text("# Netscape HTTP Cookie File\n", encoding="utf-8")
        service._store_cached_selenium_cookie(cookie_file)
        held_auth, used_cache = service._acquire_auth(
            _FakeSel(),
            "https://www.youtube.com/watch?v=dQw4w9WgXcQ",
            ignore_ssl_errors=True,
            cancel_event=None,
        )
        self.assertTrue(used_cache)
        service._invalidate_cached_selenium_cookie()
        self.assertTrue(cookie_file.exists())
        held_auth.cleanup()
        self.assertFalse(cookie_file.exists())


if __name__ == "__main__":
    unittest.main()
