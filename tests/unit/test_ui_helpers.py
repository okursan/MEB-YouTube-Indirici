"""UI tema ve Akıllı Tahta (K3) çakışma çözümleme birim testleri (headless)."""

from __future__ import annotations

import ast
import unittest
from pathlib import Path
from unittest import mock

from meb_ytd.domain.models import (
    AppUpdateInfo,
    AudioTrackOption,
    ClipRange,
    DownloadMode,
    DownloadRequest,
    MediaFormat,
    OutputFormat,
    VideoPreview,
    VideoProfile,
)
from meb_ytd.ui.app import YouTubeDownloaderApp
from meb_ytd.ui.audio_dialog import AudioMultiSelectDialog
from meb_ytd.ui.playlist_dialog import PlaylistSelectionDialog, QueueItemEditDialog
from meb_ytd.ui.release_notes_dialog import ReleaseNotesDialog
from meb_ytd.ui.subtitle_dialog import SubtitleMultiSelectDialog
from meb_ytd.ui.tabs import (
    build_downloader_tab,
    build_history_tab,
    build_queue_tab,
    build_settings_tab,
)
from meb_ytd.ui.theme import DARK_PALETTE, LIGHT_PALETTE, get_palette

PROJECT_ROOT = Path(__file__).resolve().parents[2]


class TestUiHelpers(unittest.TestCase):
    def test_get_palette_returns_light_and_dark(self) -> None:
        self.assertEqual(get_palette("light"), LIGHT_PALETTE)
        self.assertEqual(get_palette("dark"), DARK_PALETTE)
        self.assertEqual(get_palette("unknown"), LIGHT_PALETTE)

    def test_modular_tab_builders_exported_and_core_has_no_tkinter(self) -> None:
        for builder in (
            build_downloader_tab,
            build_queue_tab,
            build_history_tab,
            build_settings_tab,
            AudioMultiSelectDialog,
            SubtitleMultiSelectDialog,
            PlaylistSelectionDialog,
            QueueItemEditDialog,
            ReleaseNotesDialog,
        ):
            self.assertTrue(callable(builder))

        # ARCHITECTURE.md kuralı: core/ ve domain/ asla tkinter import etmemeli
        for layer in ("core", "domain"):
            layer_dir = PROJECT_ROOT / "src" / "meb_ytd" / layer
            for py_file in layer_dir.rglob("*.py"):
                tree = ast.parse(py_file.read_text(encoding="utf-8"), filename=str(py_file))
                for node in ast.walk(tree):
                    if isinstance(node, ast.Import):
                        for alias in node.names:
                            self.assertFalse(
                                alias.name == "tkinter" or alias.name.startswith("tkinter."),
                                f"{py_file} içinde yasaklı tkinter importu: {alias.name}",
                            )
                    elif isinstance(node, ast.ImportFrom) and node.module:
                        self.assertFalse(
                            node.module == "tkinter" or node.module.startswith("tkinter."),
                            f"{py_file} içinde yasaklı tkinter importu: {node.module}",
                        )

    def _make_stub_app(self, preview: VideoPreview | None) -> YouTubeDownloaderApp:
        app = YouTubeDownloaderApp.__new__(YouTubeDownloaderApp)
        app.current_preview = preview
        return app

    def test_smartboard_conflict_dialog_choices(self) -> None:
        av1_fmt = MediaFormat(
            label="1080p (mp4, 60fps, AV1) [399]",
            mode=DownloadMode.MP4,
            format_selector="399+ba/399",
            height=1080,
            fps=60,
            vcodec="av01.0.08M.08",
            format_id="399",
        )
        h264_fmt = MediaFormat(
            label="1080p (mp4, 60fps, H.264) [299]",
            mode=DownloadMode.MP4,
            format_selector="299+ba/299",
            height=1080,
            fps=60,
            vcodec="avc1.64002a",
            format_id="299",
        )
        url = "https://www.youtube.com/watch?v=dQw4w9WgXcQ"
        preview = VideoPreview(
            url=url,
            video_id="dQw4w9WgXcQ",
            title="Test",
            uploader="Kanal",
            duration_seconds=100,
            thumbnail_url=None,
            video_formats=(av1_fmt, h264_fmt),
        )
        req = DownloadRequest(
            url=url,
            output_dir=Path("."),
            mode=DownloadMode.MP4,
            selected_label=av1_fmt.label,
            selected_format=av1_fmt,
            profile=VideoProfile.SMARTBOARD_H264,
        )
        app = self._make_stub_app(preview)

        # EVET -> H.264 eşdeğerine geçmeli
        with mock.patch("meb_ytd.ui.app.messagebox.askyesnocancel", return_value=True) as dlg:
            resolved = app._resolve_smartboard_conflict(req)
            dlg.assert_called_once()
            self.assertIsNotNone(resolved)
            assert resolved is not None
            self.assertEqual(resolved.selected_format, h264_fmt)
            self.assertEqual(resolved.profile, VideoProfile.SMARTBOARD_H264)

        # HAYIR -> Seçili AV1 akışını olduğu gibi indir (profil STANDARD)
        with mock.patch("meb_ytd.ui.app.messagebox.askyesnocancel", return_value=False):
            resolved = app._resolve_smartboard_conflict(req)
            self.assertIsNotNone(resolved)
            assert resolved is not None
            self.assertEqual(resolved.selected_format, av1_fmt)
            self.assertEqual(resolved.profile, VideoProfile.STANDARD)

        # İPTAL -> None dönüp işlemi durdurmalı
        with mock.patch("meb_ytd.ui.app.messagebox.askyesnocancel", return_value=None):
            self.assertIsNone(app._resolve_smartboard_conflict(req))

        # Zaten H.264 seçiliyse diyalog açılmamalı
        h264_req = DownloadRequest(
            url=url,
            output_dir=Path("."),
            mode=DownloadMode.MP4,
            selected_label=h264_fmt.label,
            selected_format=h264_fmt,
            profile=VideoProfile.SMARTBOARD_H264,
        )
        with mock.patch("meb_ytd.ui.app.messagebox.askyesnocancel") as dlg:
            resolved = app._resolve_smartboard_conflict(h264_req)
            dlg.assert_not_called()
            self.assertEqual(resolved, h264_req)

        # MKV çıktı formatında AV1/VP9 kayıpsız desteklendiği için H.264 uyarı diyaloğu açılmamalı
        mkv_req = DownloadRequest(
            url=url,
            output_dir=Path("."),
            mode=DownloadMode.MP4,
            output_format=OutputFormat.MKV,
            selected_label=av1_fmt.label,
            selected_format=av1_fmt,
            profile=VideoProfile.SMARTBOARD_H264,
        )
        with mock.patch("meb_ytd.ui.app.messagebox.askyesnocancel") as dlg:
            resolved = app._resolve_smartboard_conflict(mkv_req)
            dlg.assert_not_called()
            self.assertEqual(resolved, mkv_req)

        # Önizlemede H.264 eşdeğeri yoksa EVET seçimi selected_format=None + SMARTBOARD_H264 dönmeli
        app_no_alt = self._make_stub_app(
            VideoPreview(
                url=url,
                video_id="dQw4w9WgXcQ",
                title="Test",
                uploader="Kanal",
                duration_seconds=100,
                thumbnail_url=None,
                video_formats=(av1_fmt,),
            )
        )
        with mock.patch("meb_ytd.ui.app.messagebox.askyesnocancel", return_value=True):
            resolved = app_no_alt._resolve_smartboard_conflict(req)
            self.assertIsNotNone(resolved)
            assert resolved is not None
            self.assertIsNone(resolved.selected_format)
            self.assertEqual(resolved.selected_label, "MP4 - 1080p (Varsa)")
            self.assertEqual(resolved.profile, VideoProfile.SMARTBOARD_H264)

    def test_validate_clip_duration_and_disk_precheck_dialogs(self) -> None:
        url = "https://www.youtube.com/watch?v=dQw4w9WgXcQ"
        preview = VideoPreview(
            url=url,
            video_id="dQw4w9WgXcQ",
            title="Test",
            uploader="Kanal",
            duration_seconds=120,
            thumbnail_url=None,
        )
        app = self._make_stub_app(preview)

        # Başlangıç süreyi aşıyor -> uyarı verip None dönmeli
        oob_req = DownloadRequest(
            url=url, output_dir=Path("."), clip_range=ClipRange(130, 150)
        )
        with mock.patch("meb_ytd.ui.app.messagebox.showwarning") as warn:
            self.assertIsNone(app._validate_clip_duration(oob_req))
            warn.assert_called_once()

        # Bitiş süreyi aşıyor -> Evet kırpmalı, Hayır iptal etmeli
        clamp_req = DownloadRequest(
            url=url, output_dir=Path("."), clip_range=ClipRange(30, 200)
        )
        with mock.patch("meb_ytd.ui.app.messagebox.askyesno", return_value=True):
            adjusted = app._validate_clip_duration(clamp_req)
            self.assertIsNotNone(adjusted)
            assert adjusted is not None
            self.assertEqual(adjusted.clip_range, ClipRange(30, 120))

        with mock.patch("meb_ytd.ui.app.messagebox.askyesno", return_value=False):
            self.assertIsNone(app._validate_clip_duration(clamp_req))

        # Disk alanı yetersizse kullanıcıya sormalı
        big_fmt = MediaFormat(
            label="1080p",
            mode=DownloadMode.MP4,
            format_selector="299",
            filesize_bytes=600 * 1024 * 1024,
        )
        big_req = DownloadRequest(url=url, output_dir=Path("."), selected_format=big_fmt)
        with mock.patch("meb_ytd.ui.app.get_free_disk_space_mb", return_value=200.0), mock.patch(
            "meb_ytd.ui.app.messagebox.askyesno", return_value=False
        ) as ask:
            self.assertFalse(app._check_disk_space_before_download(big_req))
            ask.assert_called_once()

    def test_clipboard_routing_for_playlist_and_video_tabs(self) -> None:
        class _VarStub:
            def __init__(self, initial: str = "") -> None:
                self.value = initial

            def get(self) -> str:
                return self.value

            def set(self, val: str) -> None:
                self.value = val

        app = self._make_stub_app(None)
        app.url_var = _VarStub()  # type: ignore[assignment]
        app.playlist_url_var = _VarStub()  # type: ignore[assignment]
        logs: list[str] = []
        app._append_log = logs.append  # type: ignore[method-assign]

        # Playlist linki başka sekmedeyken bile boş playlist kutusuna otomatik yazılmalı
        pl1 = "https://www.youtube.com/playlist?list=PL111"
        self.assertEqual(app._handle_clipboard_text(pl1, on_queue_tab=False), "playlist")
        self.assertEqual(app.playlist_url_var.get(), pl1)
        self.assertEqual(app.url_var.get(), "")

        # Kuyruk sekmesindeyken yeni kopyalanan playlist linki eski adresin üzerine yazılmalı
        pl2 = "https://www.youtube.com/playlist?list=PL222"
        self.assertEqual(app._handle_clipboard_text(pl2, on_queue_tab=True), "playlist")
        self.assertEqual(app.playlist_url_var.get(), pl2)

        # Tekil video linki İndirici sekmesindeyken boş URL kutusuna yazılmalı
        vid = "https://youtu.be/dQw4w9WgXcQ"
        self.assertEqual(app._handle_clipboard_text(vid, on_queue_tab=False), "video")
        self.assertEqual(app.url_var.get(), vid)

        # Playlist Yapıştır düğmesi mevcut adresin üzerine panoyu yazmalı
        app.root = mock.MagicMock()
        app.root.clipboard_get.return_value = "  https://www.youtube.com/playlist?list=PL333  "
        app._last_clipboard = ""
        app._paste_playlist_from_clipboard()
        self.assertEqual(
            app.playlist_url_var.get(), "https://www.youtube.com/playlist?list=PL333"
        )

    def test_app_update_dialog_yes_starts_update_and_no_keeps_current(self) -> None:
        app = self._make_stub_app(None)
        app.app_update_status_lbl = mock.MagicMock()
        app.status_var = mock.MagicMock()
        app.root = mock.MagicMock()
        logs: list[str] = []
        app._append_log = logs.append  # type: ignore[method-assign]
        started: list[AppUpdateInfo] = []
        app.start_apply_app_update = started.append  # type: ignore[method-assign]
        # root.after(delay, fn) -> anında fn() çalıştırsın
        app.root.after.side_effect = lambda _delay, fn: fn()

        newer_info = AppUpdateInfo(
            current_version="2.1.3",
            latest_version="2.1.4",
            tag_name="v2.1.4",
            update_available=True,
            release_url="https://github.com/okursan/MEB-YouTube-Indirici/releases/tag/v2.1.4",
            exe_filename="MEB-YouTube-Indirici-v2.1.4.exe",
            exe_download_url="https://example.com/app.exe",
            checksums_url="https://example.com/SHA256SUMS.txt",
        )

        # Hayır -> mevcut sürümle devam, güncelleme başlatılmamalı
        with mock.patch("meb_ytd.ui.app.messagebox.askyesno", return_value=False) as ask:
            app._handle_app_update_result(newer_info, silent=True)
            ask.assert_called_once()
            self.assertEqual(started, [])

        # Evet -> otomatik güncelleme başlamalı
        with mock.patch("meb_ytd.ui.app.messagebox.askyesno", return_value=True) as ask:
            app._handle_app_update_result(newer_info, silent=True)
            ask.assert_called_once()
            self.assertEqual(started, [newer_info])

        # Zaten güncel + sessiz kontrol -> diyalog açılmamalı
        same_info = AppUpdateInfo(
            current_version="2.1.3",
            latest_version="2.1.3",
            tag_name="v2.1.3",
            update_available=False,
            release_url="https://github.com/okursan/MEB-YouTube-Indirici/releases/tag/v2.1.3",
            exe_filename="MEB-YouTube-Indirici-v2.1.3.exe",
            exe_download_url="https://example.com/app.exe",
            checksums_url="https://example.com/SHA256SUMS.txt",
        )
        with mock.patch("meb_ytd.ui.app.messagebox.showinfo") as info_dlg:
            app._handle_app_update_result(same_info, silent=True)
            info_dlg.assert_not_called()

        # Manuel kontrolde zaten güncelse bilgi mesajı göstermeli
        with mock.patch("meb_ytd.ui.app.messagebox.showinfo") as info_dlg:
            app._handle_app_update_result(same_info, silent=False)
            info_dlg.assert_called_once()

        # _apply_downloaded_app_update önce kullanıcı onay bilgisini gösterip
        # ardından yeni EXE dosya adıyla self-replace başlatmalı ve pencereyi kapatmalı
        call_order: list[str] = []
        app.downloader = mock.MagicMock()
        app.downloader.close.side_effect = lambda: call_order.append("close_downloader")
        app.app_updater = mock.MagicMock()
        app.app_updater.launch_windows_self_replace.side_effect = (
            lambda staged, new_exe_filename=None: call_order.append(
                f"launch:{staged.name}->{new_exe_filename}"
            )
        )
        app.root.destroy.side_effect = lambda: call_order.append("destroy_root")

        with mock.patch(
            "meb_ytd.ui.app.messagebox.showinfo",
            side_effect=lambda *_a, **_kw: call_order.append("showinfo"),
        ):
            app._apply_downloaded_app_update(
                newer_info,
                Path("MEB-YouTube-Indirici-v2.1.4.exe.update"),
                True,
            )
        self.assertEqual(
            call_order,
            [
                "showinfo",
                "close_downloader",
                "launch:MEB-YouTube-Indirici-v2.1.4.exe.update->MEB-YouTube-Indirici-v2.1.4.exe",
                "destroy_root",
            ],
        )

    def test_audio_track_resolution_single_and_multi_dubbing(self) -> None:
        class _ComboStub:
            def __init__(self, val: str = "") -> None:
                self.value = val

            def get(self) -> str:
                return self.value

            def set(self, val: str) -> None:
                self.value = val

        url = "https://www.youtube.com/watch?v=dubVideo123"
        opt_orig = AudioTrackOption(
            code="en", label="Orijinal Ses — İngilizce [en]", source="original", is_original=True
        )
        opt_tr = AudioTrackOption(
            code="tr", label="Türkçe (Dublaj) [tr]", source="dubbed"
        )
        opt_dual = AudioTrackOption(
            code="tr+en",
            label="Çift Ses (MP4): Türkçe + Orijinal (İngilizce) [tr+en]",
            source="multi",
            is_multi=True,
        )

        # Çok dilli video önizlemesi yüklü
        multi_preview = VideoPreview(
            url=url,
            video_id="dubVideo123",
            title="Bilim Belgeseli",
            uploader="Kanal",
            duration_seconds=300,
            thumbnail_url=None,
            audio_track_options=(opt_orig, opt_tr, opt_dual),
            audio_tracks_summary="Ses: 2 dil (Orijinal: İngilizce · Dublaj: Türkçe)",
        )
        app = self._make_stub_app(multi_preview)
        app.loaded_preview_url = url
        app.audio_track_map = {
            opt_orig.label: opt_orig,
            opt_tr.label: opt_tr,
            opt_dual.label: opt_dual,
        }
        app.audio_lang_combo = _ComboStub(opt_tr.label)  # type: ignore[assignment]

        # Tek dublaj (Türkçe)
        self.assertEqual(
            app._resolve_selected_audio_on_main_thread(url, DownloadMode.MP4),
            (("tr",), False),
        )
        # Çift ses (MP4)
        app.audio_lang_combo.set(opt_dual.label)
        self.assertEqual(
            app._resolve_selected_audio_on_main_thread(url, DownloadMode.MP4),
            (("tr", "en"), True),
        )
        # MP3 modunda çift ses seçili kalmışsa otomatik birincil tek dile inmeli
        self.assertEqual(
            app._resolve_selected_audio_on_main_thread(url, DownloadMode.MP3),
            (("tr",), False),
        )

        # Tek dilli videoda gereksiz dil filtresi eklenmemeli
        single_preview = VideoPreview(
            url=url,
            video_id="dubVideo123",
            title="Tek Dilli Ders",
            uploader="Kanal",
            duration_seconds=300,
            thumbnail_url=None,
            audio_track_options=(opt_orig,),
            audio_tracks_summary="",
        )
        app.current_preview = single_preview
        app.audio_lang_combo.set(opt_orig.label)
        self.assertEqual(
            app._resolve_selected_audio_on_main_thread(url, DownloadMode.MP4),
            ((), False),
        )

    def test_ffmpeg_precheck_dialog_prompts_and_triggers_install(self) -> None:
        url = "https://www.youtube.com/watch?v=ci3yjH4NIuc"
        video_only = MediaFormat(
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
        req_merge = DownloadRequest(
            url=url,
            output_dir=Path("."),
            mode=DownloadMode.MP4,
            selected_label=video_only.label,
            selected_format=video_only,
        )
        req_muxed = DownloadRequest(
            url=url,
            output_dir=Path("."),
            mode=DownloadMode.MP4,
            selected_label=muxed_18.label,
            selected_format=muxed_18,
        )

        class _DownloaderStub:
            def __init__(self, usable: bool) -> None:
                self._usable = usable

            def has_usable_ffmpeg(self) -> bool:
                return self._usable

        scheduled: list[object] = []

        class _RootStub:
            def after(self, _delay_ms: int, fn) -> None:
                scheduled.append(fn)

        app = self._make_stub_app(None)
        app.downloader = _DownloaderStub(usable=False)  # type: ignore[assignment]
        app.root = _RootStub()  # type: ignore[assignment]

        # FFmpeg yok + birleştirme gerekiyor -> Evet otomatik kurulumu planlamalı ve False dönmeli
        with mock.patch("meb_ytd.ui.app.messagebox.askyesno", return_value=True) as ask:
            self.assertFalse(app._check_ffmpeg_before_download([req_merge]))
            ask.assert_called_once()
        self.assertEqual(len(scheduled), 1)
        self.assertEqual(scheduled[0], app.start_missing_engine_check)

        # FFmpeg yok + Hayır -> kurulum planlanmamalı, False dönmeli
        scheduled.clear()
        with mock.patch("meb_ytd.ui.app.messagebox.askyesno", return_value=False) as ask:
            self.assertFalse(app._check_ffmpeg_before_download([req_merge]))
            ask.assert_called_once()
        self.assertEqual(scheduled, [])

        # Sesli tek akış (format 18, klip/gömülü altyazı yok) -> FFmpeg olmadan da uyarı vermeden geçmeli
        with mock.patch("meb_ytd.ui.app.messagebox.askyesno") as ask:
            self.assertTrue(app._check_ffmpeg_before_download([req_muxed]))
            ask.assert_not_called()

        # FFmpeg hazır -> True dönmeli
        app.downloader = _DownloaderStub(usable=True)  # type: ignore[assignment]
        with mock.patch("meb_ytd.ui.app.messagebox.askyesno") as ask:
            self.assertTrue(app._check_ffmpeg_before_download([req_merge]))
            ask.assert_not_called()

    def test_poll_events_survives_exception_and_busy_update_notifies_user(self) -> None:
        from meb_ytd.ui.event_bus import EventBus

        app = self._make_stub_app(None)
        app.event_bus = EventBus()
        app._closing = False
        app.root = mock.MagicMock()
        handled: list[str] = []

        def _flaky_handle(kind: str, _payload) -> None:
            handled.append(kind)
            if kind == "boom":
                raise RuntimeError("beklenmeyen UI hatası")

        app._handle_event = _flaky_handle  # type: ignore[method-assign]
        app.event_bus.publish("boom", None)
        app.event_bus.publish("status", "devam")

        with mock.patch("meb_ytd.ui.app.logger.exception") as log_exc:
            app._poll_events()
            log_exc.assert_called_once()
        self.assertEqual(handled, ["boom", "status"])
        app.root.after.assert_called_once_with(50, app._poll_events)

        # Kapanışta yeniden planlanmamalı
        app.root.reset_mock()
        app._closing = True
        app._poll_events()
        app.root.after.assert_not_called()

        # _busy=True iken onaylanan güncelleme sessizce yutulmamalı
        app._busy = True
        logs: list[str] = []
        app._append_log = logs.append  # type: ignore[method-assign]
        info = AppUpdateInfo(
            current_version="2.2.2",
            latest_version="2.2.3",
            tag_name="v2.2.3",
            update_available=True,
            release_url="https://example.com/release",
            exe_filename="MEB-YouTube-Indirici-v2.2.3.exe",
            exe_download_url="https://example.com/app.exe",
            checksums_url="https://example.com/SHA256SUMS.txt",
        )
        with mock.patch("meb_ytd.ui.app.messagebox.showinfo") as info_dlg:
            app.start_apply_app_update(info)
            info_dlg.assert_called_once()
        self.assertTrue(any("2.2.3" in line for line in logs))

        # QueueItemEditDialog kaydı FAILED/CANCELLED durumunu PENDING'e çekmeli
        from meb_ytd.domain.models import QueueItem, QueueStatus

        dlg = QueueItemEditDialog.__new__(QueueItemEditDialog)
        dlg.item = QueueItem(
            item_id="q1",
            url="https://www.youtube.com/watch?v=dQw4w9WgXcQ",
            title="Test",
            mode=DownloadMode.MP4,
            quality_label="720p",
            status=QueueStatus.FAILED,
            error_message="eski hata",
        )
        dlg.clip_start_var = mock.MagicMock(get=lambda: "")
        dlg.clip_end_var = mock.MagicMock(get=lambda: "")
        dlg._selected_out_format = lambda: OutputFormat.MP4  # type: ignore[method-assign]
        dlg.audio_var = mock.MagicMock(get=lambda: "")
        dlg._custom_audio_map = {}
        dlg.subs_var = mock.MagicMock(get=lambda: False)
        dlg.sub_lang_var = mock.MagicMock(get=lambda: "")
        dlg._custom_sub_map = {}
        dlg.quality_var = mock.MagicMock(get=lambda: "MP4 - 720p (Varsa)")
        dlg.smartboard_var = mock.MagicMock(get=lambda: False)
        dlg.embed_subs_var = mock.MagicMock(get=lambda: False)
        dlg.clip_cut_var = mock.MagicMock(get=lambda: "")
        dlg.win = mock.MagicMock()
        dlg._on_save()
        self.assertTrue(dlg.saved)
        self.assertEqual(dlg.item.status, QueueStatus.PENDING)
        self.assertEqual(dlg.item.error_message, "")

    def test_release_notes_popup_shows_once_per_version(self) -> None:
        from meb_ytd import __version__
        from meb_ytd.domain.models import AppSettings

        app = self._make_stub_app(None)
        app._closing = False
        app.settings = AppSettings(last_seen_release_notes_version="2.2.2")
        app.settings_store = mock.MagicMock()
        shown_versions: list[str] = []
        app._open_release_notes_dialog = lambda note: shown_versions.append(note.version)  # type: ignore[method-assign]

        # İlk açılışta gösterilmeli ve ayarlara kaydedilmeli
        self.assertTrue(app._maybe_show_release_notes())
        self.assertEqual(shown_versions, [__version__])
        self.assertEqual(app.settings.last_seen_release_notes_version, __version__)
        app.settings_store.save.assert_called_once_with(app.settings)

        # İkinci açılışta aynı sürüm için tekrar gösterilmemeli
        self.assertFalse(app._maybe_show_release_notes())
        self.assertEqual(shown_versions, [__version__])
        app.settings_store.save.assert_called_once()

        # Farklı eski bir sürüm kayıtlıysa (yeni sürüm geçişi simülasyonu) yeniden tek seferlik açılmalı
        app.settings.last_seen_release_notes_version = "2.2.1"
        self.assertTrue(app._maybe_show_release_notes())
        self.assertEqual(shown_versions, [__version__, __version__])
        self.assertEqual(app.settings_store.save.call_count, 2)

        # Manuel 'Yenilikler' butonu her zaman açabilmeli
        app.show_current_release_notes()
        self.assertEqual(shown_versions, [__version__, __version__, __version__])


if __name__ == "__main__":
    unittest.main()
