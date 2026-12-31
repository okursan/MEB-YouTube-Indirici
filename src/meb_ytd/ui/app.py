"""Windows masaüstü Tkinter arayüzü (4 sekmeli, thread-safe EventBus mimarili)."""

from __future__ import annotations

import contextlib
import io
import logging
import threading
import tkinter as tk
import uuid
from dataclasses import replace
from pathlib import Path
from tkinter import filedialog, messagebox, scrolledtext, ttk
from typing import Any, Literal

from meb_ytd import __app_name__, __author__, __version__, __website__
from meb_ytd.config import FFMPEG_LEGACY_WINDOWS_VERSION, AppPaths, resolve_asset_path
from meb_ytd.core.app_updater import AppUpdater
from meb_ytd.core.diagnostics import SystemDiagnostics
from meb_ytd.core.downloader import DownloaderService, download_requires_ffmpeg
from meb_ytd.core.engine_manager import EngineManager
from meb_ytd.core.format_parser import (
    build_default_playlist_configs,
    check_disk_space_sufficient,
    classify_clipboard_youtube_url,
    find_smartboard_alternative,
    format_audio_lang_code,
    format_audio_selection_label,
    format_duration_seconds,
    format_quality_with_profile,
    format_queue_extras_summary,
    format_subtitle_selection_label,
    get_default_audio_track_options,
    get_default_labels,
    get_default_subtitle_options,
    get_output_formats_for_mode,
    get_short_video_codec,
    is_smartboard_compatible_format,
    parse_audio_lang_spec,
    parse_clip_range,
    parse_subtitle_lang_spec,
    resolve_format_selection,
    select_preferred_video_format,
    validate_clip_against_duration,
    validate_youtube_url,
)
from meb_ytd.domain.exceptions import DownloadCancelledError, MebYtdError
from meb_ytd.domain.models import (
    AppSettings,
    AppUpdateInfo,
    AudioTrackOption,
    ClipCutMode,
    DiagnosticCheck,
    DownloadMode,
    DownloadRequest,
    DownloadResult,
    EngineStatus,
    HistoryEntry,
    MediaFormat,
    OutputFormat,
    ProgressInfo,
    QueueItem,
    QueueStatus,
    SubtitleOption,
    VideoPreview,
    VideoProfile,
)
from meb_ytd.infra.history_store import HistoryStore
from meb_ytd.infra.http_client import HttpClient, configure_global_ssl
from meb_ytd.infra.os_utils import (
    format_bytes,
    get_free_disk_space_mb,
    get_windows_version_description,
    is_legacy_windows_for_ffmpeg,
    open_file_default,
    open_folder_in_explorer,
    reveal_in_explorer,
    strip_ansi,
)
from meb_ytd.infra.queue_store import QueueStore
from meb_ytd.infra.settings_store import SettingsStore
from meb_ytd.release_notes import (
    ReleaseNote,
    get_release_note,
    should_show_release_notes,
)
from meb_ytd.ui.audio_dialog import AudioMultiSelectDialog
from meb_ytd.ui.event_bus import EventBus
from meb_ytd.ui.playlist_dialog import PlaylistSelectionDialog, QueueItemEditDialog
from meb_ytd.ui.release_notes_dialog import ReleaseNotesDialog
from meb_ytd.ui.subtitle_dialog import SubtitleMultiSelectDialog
from meb_ytd.ui.tabs import (
    build_downloader_tab,
    build_history_tab,
    build_queue_tab,
    build_settings_tab,
)
from meb_ytd.ui.tabs.downloader_tab import CLIP_CUT_LABELS, OUTPUT_FORMAT_BY_LABEL
from meb_ytd.ui.tabs.settings_tab import DEFAULT_AUDIO_BY_LABEL, RATE_LIMIT_BY_LABEL
from meb_ytd.ui.theme import ThemePalette, apply_ttk_theme, get_palette

logger = logging.getLogger("meb_ytd.ui")

SEPARATOR_AUDIO = "── SADECE SES (MP3) ──"
SEPARATOR_VIDEO = "── VİDEO (MP4) ──"
SEPARATOR_AUDIO_ORIG = "── ORİJİNAL SES ──"
SEPARATOR_AUDIO_DUB = "── DUBLAJ DİLLERİ ──"
SEPARATOR_AUDIO_MULTI = "── ÇOKLU DUBLAJ (TEK MP4 İÇİNDE) ──"
SEPARATOR_AUDIO_DESC = "── SESLİ BETİMLEME ──"
SEPARATOR_SUB_MANUAL = "── YÜKLENMİŞ ALTYAZILAR (MANUEL) ──"
SEPARATOR_SUB_AUTO_ORIG = "── OTOMATİK ALTYAZI (ORİJİNAL DİL) ──"
SEPARATOR_SUB_AUTO_TRANS = "── OTOMATİK ÇEVİRİ DİLLERİ ──"
NO_SUBTITLE_LABEL = "Bu videoda altyazı bulunamadı (Altyazısız indirilir)"
MAX_LOG_LINES = 2000


class YouTubeDownloaderApp:
    """Thread-safe, modüler Windows masaüstü YouTube indirici uygulaması."""

    # Sekme kurucuları tarafından doldurulan widget/değişken referansları
    url_var: tk.StringVar
    url_entry: ttk.Entry
    btn_paste: tk.Button
    btn_clear_single: tk.Button
    btn_fetch_formats: tk.Button
    preview_frame: ttk.Frame
    thumb_label: ttk.Label
    preview_title_lbl: ttk.Label
    preview_meta_lbl: ttk.Label
    mode_var: tk.StringVar
    output_format_var: tk.StringVar
    output_format_combo: ttk.Combobox
    smartboard_var: tk.BooleanVar
    smartboard_check: ttk.Checkbutton
    quality_combo: ttk.Combobox
    audio_lang_combo: ttk.Combobox
    btn_multi_audio: tk.Button
    subtitles_var: tk.BooleanVar
    embed_subs_var: tk.BooleanVar
    subtitle_combo: ttk.Combobox
    btn_multi_sub: tk.Button
    embed_subs_check: ttk.Checkbutton
    clip_start_var: tk.StringVar
    clip_end_var: tk.StringVar
    clip_cut_mode_var: tk.StringVar
    output_dir_var: tk.StringVar
    btn_browse_dir: tk.Button
    btn_download: tk.Button
    btn_add_queue: tk.Button
    btn_cancel: tk.Button
    btn_open_folder: tk.Button
    progress_var: tk.DoubleVar
    progress_bar: ttk.Progressbar
    status_var: tk.StringVar
    log_text: scrolledtext.ScrolledText
    playlist_url_var: tk.StringVar
    playlist_url_entry: ttk.Entry
    btn_paste_playlist: tk.Button
    btn_load_playlist: tk.Button
    queue_tree: ttk.Treeview
    btn_start_queue: tk.Button
    btn_retry_failed: tk.Button
    btn_edit_queue_item: tk.Button
    btn_move_queue_up: tk.Button
    btn_move_queue_down: tk.Button
    btn_remove_queue: tk.Button
    btn_clear_queue: tk.Button
    history_search_var: tk.StringVar
    history_tree: ttk.Treeview
    ssl_bypass_var: tk.BooleanVar
    browser_cookie_var: tk.StringVar
    theme_var: tk.StringVar
    clipboard_watch_var: tk.BooleanVar
    auto_check_engines_var: tk.BooleanVar
    auto_check_app_updates_var: tk.BooleanVar
    open_folder_prompt_var: tk.BooleanVar
    proxy_url_var: tk.StringVar
    rate_limit_var: tk.StringVar
    default_output_format_var: tk.StringVar
    default_audio_lang_var: tk.StringVar
    template_var: tk.StringVar
    app_update_status_lbl: ttk.Label
    btn_check_app_update: tk.Button
    btn_release_notes: tk.Button
    embedded_ytdlp_lbl: ttk.Label
    engine_check_summary_lbl: ttk.Label
    engine_tree: ttk.Treeview
    btn_check_engine_versions: tk.Button
    btn_update_outdated_engines: tk.Button
    btn_install_missing: tk.Button
    btn_update_driver: tk.Button
    btn_update_ytdlp: tk.Button
    btn_run_diag: tk.Button
    diag_tree: ttk.Treeview

    def __init__(
        self,
        root: tk.Tk,
        *,
        paths: AppPaths,
        settings_store: SettingsStore,
        history_store: HistoryStore,
        http_client: HttpClient,
        engine_manager: EngineManager,
        downloader: DownloaderService,
        diagnostics: SystemDiagnostics,
        event_bus: EventBus,
        queue_store: QueueStore | None = None,
        app_updater: AppUpdater | None = None,
    ) -> None:
        self.root = root
        self.paths = paths
        self.settings_store = settings_store
        self.history_store = history_store
        self.queue_store = queue_store or QueueStore(paths.history_db)
        self.http_client = http_client
        self.engine_manager = engine_manager
        self.app_updater = app_updater or AppUpdater(paths=paths, http_client=http_client)
        self.downloader = downloader
        self.diagnostics = diagnostics
        self.event_bus = event_bus

        self.settings: AppSettings = self.settings_store.load()
        self.http_client.proxy_url = self.settings.proxy_url
        self.palette: ThemePalette = get_palette(self.settings.theme)

        self.format_map: dict[str, MediaFormat] = {}
        self.audio_track_map: dict[str, AudioTrackOption] = {}
        self.subtitle_map: dict[str, SubtitleOption] = {}
        self.loaded_preview_url: str = ""
        self.current_preview: VideoPreview | None = None
        self.queue_items: list[QueueItem] = self.queue_store.load_all(recover_downloading=True)
        self._engine_statuses: list[EngineStatus] = []
        self._checking_versions = False
        self._checking_app_update = False
        self._thumb_photo: Any = None
        self._themed_buttons: list[tuple[tk.Button, str]] = []
        self._lockable_buttons: list[tuple[tk.Button, str]] = []

        self._busy = False
        self._closing = False
        self._starting_download = False
        self._active_worker_thread: threading.Thread | None = None
        self._cancel_event = threading.Event()
        self._last_clipboard: str = ""

        self._configure_window()
        self._build_ui()
        self._apply_theme()
        self._show_welcome_banner()
        self._refresh_queue_table()
        self._refresh_history_table()
        self._refresh_engine_table()

        if self.queue_items:
            self._append_log(
                f"[*] Önceki oturumdan {len(self.queue_items)} kuyruk öğesi geri yüklendi."
            )

        # Olay kuyruğu dinleyicisini başlat (50 ms aralıkla UI thread'inde işlenir)
        self.root.after(50, self._poll_events)
        self.root.after(1200, self._poll_clipboard)

        if self.settings.auto_check_engines:
            self.root.after(300, self._startup_engine_tasks)

        if self.settings.auto_check_app_updates:
            self.root.after(1600, lambda: self.start_app_update_check(silent=True))

        if should_show_release_notes(__version__, self.settings.last_seen_release_notes_version):
            self.root.after(200, self._maybe_show_release_notes)

    # ------------------------------------------------------------------
    # Pencere ve Arayüz Kurulumu
    # ------------------------------------------------------------------
    def _configure_window(self) -> None:
        self.root.title(f"{__app_name__} v{__version__} - BilgisayarBilisim.net")
        self.root.geometry("920x785")
        self.root.minsize(820, 700)
        self.root.protocol("WM_DELETE_WINDOW", self._on_close)
        icon_path = resolve_asset_path("app.ico")
        if icon_path.exists():
            with contextlib.suppress(Exception):
                self.root.iconbitmap(default=str(icon_path))

    def _build_ui(self) -> None:
        self.main_frame = ttk.Frame(self.root, padding=12)
        self.main_frame.pack(fill=tk.BOTH, expand=True)

        # Üst Başlık Şeridi
        header = ttk.Frame(self.main_frame)
        header.pack(fill=tk.X, pady=(0, 8))

        ttk.Label(
            header,
            text=f"{__app_name__}  v{__version__}",
            style="Heading.TLabel",
        ).pack(side=tk.LEFT)

        mode_hint = "Taşınabilir Mod" if self.paths.portable_mode else "Kullanıcı Modu (AppData)"
        ttk.Label(
            header,
            text=f"BilgisayarBilisim.net  ·  {mode_hint}",
            style="Muted.TLabel",
        ).pack(side=tk.RIGHT)

        # Sekmeli Yapı
        self.notebook = ttk.Notebook(self.main_frame)
        self.notebook.pack(fill=tk.BOTH, expand=True)

        self.tab_downloader = ttk.Frame(self.notebook, padding=10)
        self.tab_queue = ttk.Frame(self.notebook, padding=10)
        self.tab_history = ttk.Frame(self.notebook, padding=10)
        self.tab_settings = ttk.Frame(self.notebook, padding=10)

        self.notebook.add(self.tab_downloader, text="  İndirici  ")
        self.notebook.add(self.tab_queue, text="  Kuyruk & Playlist  ")
        self.notebook.add(self.tab_history, text="  Geçmiş  ")
        self.notebook.add(self.tab_settings, text="  Ayarlar & Tanılama  ")

        build_downloader_tab(self)
        build_queue_tab(self)
        build_history_tab(self)
        build_settings_tab(self)

    def _role_colors(self, role: str) -> tuple[str, str]:
        p = self.palette
        mapping = {
            "accent": (p.accent, p.accent_hover),
            "success": (p.success, p.success_hover),
            "warning": (p.warning, p.warning_hover),
            "danger": (p.danger, p.danger_hover),
            "muted": (p.fg_muted, p.fg),
        }
        return mapping.get(role, (p.accent, p.accent_hover))

    def _make_button(
        self,
        parent: tk.Misc,
        text: str,
        command: Any,
        *,
        role: str,
        padx: int = 12,
        pady: int = 6,
        font_size: int = 9,
        lockable: bool = False,
    ) -> tk.Button:
        bg, active_bg = self._role_colors(role)
        btn = tk.Button(
            parent,
            text=text,
            command=command,
            font=("Segoe UI", font_size, "bold"),
            bg=bg,
            fg="#FFFFFF",
            activebackground=active_bg,
            activeforeground="#FFFFFF",
            relief=tk.FLAT,
            cursor="hand2",
            padx=padx,
            pady=pady,
        )
        self._themed_buttons.append((btn, role))
        if lockable:
            self._lockable_buttons.append((btn, role))
        return btn

    # ------------------------------------------------------------------
    # Tema ve Durum Yönetimi
    # ------------------------------------------------------------------
    def _apply_theme(self) -> None:
        self.palette = get_palette(self.settings.theme)
        apply_ttk_theme(self.root, self.palette)
        self.log_text.configure(bg=self.palette.log_bg, fg=self.palette.log_fg)
        for btn, role in self._themed_buttons:
            bg, active_bg = self._role_colors(role)
            btn.config(bg=bg, activebackground=active_bg)
        self._set_busy(self._busy)

    def _set_busy(self, busy: bool) -> None:
        self._busy = busy
        state: Literal["normal", "disabled"] = "disabled" if busy else "normal"
        cancel_state: Literal["normal", "disabled"] = "normal" if busy else "disabled"
        p = self.palette

        for btn, role in self._lockable_buttons:
            normal_bg, active_bg = self._role_colors(role)
            btn.config(state=state, bg=p.disabled_bg if busy else normal_bg, activebackground=active_bg)

        if hasattr(self, "url_entry"):
            self.url_entry.config(state=state)
        danger_bg, danger_active = self._role_colors("danger")
        self.btn_cancel.config(
            state=cancel_state,
            bg=danger_bg if busy else p.disabled_bg,
            activebackground=danger_active,
        )
        if not busy:
            self._sync_audio_controls()

    def _show_welcome_banner(self) -> None:
        self._append_log("==================================================================")
        self._append_log(f" {__app_name__} v{__version__}")
        self._append_log(f" Geliştirici: {__author__}")
        self._append_log(f" Web: {__website__}")
        self._append_log("==================================================================")
        ssl_desc = configure_global_ssl(self.settings.meb_ssl_bypass)
        self._append_log(f"[*] SSL Modu: {ssl_desc}")
        if is_legacy_windows_for_ffmpeg():
            self._append_log(
                f"[*] Eski Windows 10 uyumluluk modu etkin ({get_windows_version_description()}): "
                f"FFmpeg {FFMPEG_LEGACY_WINDOWS_VERSION} uyumlu sürüm kullanılacak."
            )
        missing = self.engine_manager.get_missing_required(check_runnable=False)
        if missing:
            self._append_log(f"[!] Eksik motorlar tespit edildi: {', '.join(missing)}")
        else:
            self._append_log(
                "[✓] Tüm yardımcı motorlar (ChromeDriver, Deno, FFmpeg, FFprobe, yt-dlp.exe) hazır."
            )

    def _append_log(self, line: str) -> None:
        clean = strip_ansi(line)
        self.log_text.config(state=tk.NORMAL)
        self.log_text.insert(tk.END, clean + "\n")
        end_line = int(self.log_text.index("end-1c").split(".")[0])
        if end_line > MAX_LOG_LINES:
            self.log_text.delete("1.0", f"{end_line - MAX_LOG_LINES + 1}.0")
        self.log_text.see(tk.END)
        self.log_text.config(state=tk.DISABLED)

    def _clear_logs(self) -> None:
        self.log_text.config(state=tk.NORMAL)
        self.log_text.delete("1.0", tk.END)
        self.log_text.config(state=tk.DISABLED)

    # ------------------------------------------------------------------
    # URL / Format / Radio Senkronizasyonu (Eski Bug'ların Kesin Çözümü)
    # ------------------------------------------------------------------
    def _reset_preview_card(self) -> None:
        self._thumb_photo = None
        if hasattr(self, "thumb_label"):
            self.thumb_label.config(image="", text="Önizleme")
        if hasattr(self, "preview_title_lbl"):
            self.preview_title_lbl.config(
                text="Bir YouTube bağlantısı girin ve 'Önizle / Formatları Getir' butonuna tıklayın."
            )
        if hasattr(self, "preview_meta_lbl"):
            self.preview_meta_lbl.config(
                text="Kanal · Süre · Mevcut akış ve altyazı bilgisi burada görünür."
            )

    def _reset_single_video_form(self) -> None:
        """Tekil indirme sekmesindeki önceki video bilgilerini ve seçimleri temizler."""
        if self._busy:
            return
        self.format_map.clear()
        self.audio_track_map.clear()
        self.subtitle_map.clear()
        self.loaded_preview_url = ""
        self.current_preview = None
        self.url_var.set("")
        self.clip_start_var.set("")
        self.clip_end_var.set("")
        self._reset_preview_card()
        self._reset_default_quality_options()
        self._reset_default_audio_options()
        self._reset_default_subtitle_options()
        self._on_subtitle_toggle()
        self.status_var.set("Hazır")

    def _on_url_changed(self, *_args) -> None:
        """URL değiştiğinde önceki videodan kalan bayat format, önizleme ve altyazı haritasını sıfırlar."""
        current = self.url_var.get().strip()
        matches_loaded = (
            current == self.loaded_preview_url
            or f"https://{current}" == self.loaded_preview_url
        )
        if self.loaded_preview_url and not matches_loaded:
            self.format_map.clear()
            self.audio_track_map.clear()
            self.subtitle_map.clear()
            self.loaded_preview_url = ""
            self.current_preview = None
            self._reset_preview_card()
            self._reset_default_quality_options()
            self._reset_default_audio_options()
            self._reset_default_subtitle_options()
            self._on_subtitle_toggle()

    def _get_selected_output_format(self) -> OutputFormat:
        mode = DownloadMode(self.mode_var.get())
        if hasattr(self, "output_format_var"):
            fmt = OUTPUT_FORMAT_BY_LABEL.get(self.output_format_var.get().strip())
            if fmt is not None and fmt.download_mode == mode:
                return fmt
        return OutputFormat.MP3 if mode == DownloadMode.MP3 else OutputFormat.MP4

    def _sync_output_format_combo(self, *, initial: bool = False) -> None:
        if not hasattr(self, "output_format_combo"):
            return
        mode = DownloadMode(self.mode_var.get())
        fmts = get_output_formats_for_mode(mode)
        self.output_format_combo["values"] = tuple(f.display_label for f in fmts)
        current = OUTPUT_FORMAT_BY_LABEL.get(self.output_format_var.get().strip())
        if initial and current is None:
            try:
                saved = OutputFormat(self.settings.default_output_format)
                if saved in fmts:
                    current = saved
            except ValueError:
                current = None
        chosen = current if (current is not None and current in fmts) else fmts[0]
        self.output_format_var.set(chosen.display_label)
        if hasattr(self, "smartboard_check"):
            self.smartboard_check.config(
                state=tk.NORMAL if chosen.supports_smartboard_h264 else tk.DISABLED
            )
            if not chosen.supports_smartboard_h264:
                self.smartboard_var.set(False)

    def _on_output_format_changed(self, _event=None) -> None:
        chosen = self._get_selected_output_format()
        if hasattr(self, "smartboard_check"):
            self.smartboard_check.config(
                state=tk.NORMAL if chosen.supports_smartboard_h264 else tk.DISABLED
            )
            if not chosen.supports_smartboard_h264:
                self.smartboard_var.set(False)
        self._on_subtitle_toggle()
        self._sync_audio_controls()
        if not self.format_map:
            self._reset_default_quality_options()

    def _on_mode_changed(self) -> None:
        """Radyo butonu değiştiğinde çıktı formatlarını ve canlı format listesini senkronlar."""
        mode = DownloadMode(self.mode_var.get())
        self._sync_output_format_combo()
        self._on_subtitle_toggle()
        self._sync_audio_controls()
        if self.format_map:
            matching = [label for label, fmt in self.format_map.items() if fmt.mode == mode]
            if matching:
                self.quality_combo.set(matching[0])
                return
        self._reset_default_quality_options()

    def _on_combo_selected(self, _event=None) -> None:
        selected = self.quality_combo.get()
        if selected.startswith("──"):
            valid = [v for v in self.quality_combo["values"] if not str(v).startswith("──")]
            if valid:
                self.quality_combo.set(valid[0])
                selected = valid[0]

        if selected in self.format_map:
            fmt = self.format_map[selected]
            self.mode_var.set(fmt.mode.value)
            self._sync_output_format_combo()
            self._on_subtitle_toggle()
            self._sync_audio_controls()

    def _reset_default_quality_options(self) -> None:
        out_fmt = self._get_selected_output_format()
        labels = get_default_labels(out_fmt.download_mode, out_fmt)
        self.quality_combo["values"] = labels
        self.quality_combo.current(0)

    def _reset_default_audio_options(self) -> None:
        defaults = get_default_audio_track_options()
        self.audio_track_map = {opt.label: opt for opt in defaults}
        labels = list(opt.label for opt in defaults)

        saved_langs, saved_multi = parse_audio_lang_spec(self.settings.default_audio_lang)
        saved_code = format_audio_lang_code(saved_langs, multi_audio=saved_multi)
        saved_label = format_audio_selection_label(saved_langs, multi_audio=saved_multi)
        if saved_label not in self.audio_track_map:
            custom_opt = AudioTrackOption(
                code=saved_code,
                label=saved_label,
                source="multi" if saved_multi else "dubbed",
                is_multi=saved_multi,
            )
            self.audio_track_map[saved_label] = custom_opt
            labels.append(saved_label)

        self.audio_lang_combo["values"] = tuple(labels)
        self.audio_lang_combo.set(saved_label)
        self._sync_audio_controls()

    def _sync_audio_controls(self) -> None:
        if not hasattr(self, "btn_multi_audio") or not hasattr(self, "audio_lang_combo"):
            return
        is_mp4 = self.mode_var.get() == DownloadMode.MP4.value
        p = self.palette
        can_multi = is_mp4 and not self._busy
        self.btn_multi_audio.config(
            state=tk.NORMAL if can_multi else tk.DISABLED,
            bg=p.fg_muted if can_multi else p.disabled_bg,
        )
        if not is_mp4:
            selected = self.audio_lang_combo.get().strip()
            opt = self.audio_track_map.get(selected)
            if opt is not None and opt.is_multi:
                langs, _ = parse_audio_lang_spec(opt.code)
                if langs:
                    first_code = langs[0]
                    for lbl, candidate in self.audio_track_map.items():
                        if candidate.code.lower() == first_code and not candidate.is_multi:
                            self.audio_lang_combo.set(lbl)
                            return
                    valid_single = [
                        lbl for lbl, c in self.audio_track_map.items() if not c.is_multi
                    ]
                    if valid_single:
                        self.audio_lang_combo.set(valid_single[0])

    def _on_audio_combo_selected(self, _event=None) -> None:
        selected = self.audio_lang_combo.get()
        if selected.startswith("──"):
            valid = [v for v in self.audio_lang_combo["values"] if not str(v).startswith("──")]
            if valid:
                self.audio_lang_combo.set(valid[0])
                selected = valid[0]

        opt = self.audio_track_map.get(selected)
        if opt is not None and opt.is_multi and self.mode_var.get() != DownloadMode.MP4.value:
            self.mode_var.set(DownloadMode.MP4.value)
            self._on_mode_changed()

    def _open_single_multi_audio_dialog(self) -> None:
        if self._busy:
            return
        if (
            self.current_preview is not None
            and self.current_preview.url == self.loaded_preview_url
            and len(
                [
                    o
                    for o in self.current_preview.audio_track_options
                    if not o.is_multi and not o.is_descriptive
                ]
            )
            >= 2
        ):
            picker_options = self.current_preview.audio_track_options
        else:
            picker_options = get_default_audio_track_options()

        cur_opt = self.audio_track_map.get(self.audio_lang_combo.get().strip())
        initial_langs, _ = parse_audio_lang_spec(cur_opt.code if cur_opt else "")
        chosen = AudioMultiSelectDialog(
            self.root, picker_options, initial_langs, self.palette
        ).show()
        if not chosen:
            return

        is_multi = len(chosen) >= 2
        if is_multi and self.mode_var.get() != DownloadMode.MP4.value:
            self.mode_var.set(DownloadMode.MP4.value)
            self._on_mode_changed()

        code = format_audio_lang_code(chosen, multi_audio=is_multi)
        for lbl, existing in self.audio_track_map.items():
            if existing.code.lower() == code.lower() and existing.is_multi == is_multi:
                self.audio_lang_combo.set(lbl)
                self._sync_audio_controls()
                return

        label = format_audio_selection_label(chosen, multi_audio=is_multi)
        custom_opt = AudioTrackOption(
            code=code,
            label=label,
            source="multi" if is_multi else "dubbed",
            is_multi=is_multi,
        )
        self.audio_track_map[label] = custom_opt
        current_values = list(self.audio_lang_combo["values"])
        if label not in current_values:
            current_values.append(label)
            self.audio_lang_combo["values"] = tuple(current_values)
        self.audio_lang_combo.set(label)
        self._sync_audio_controls()

    def _resolve_selected_audio_on_main_thread(
        self,
        url: str,
        mode: DownloadMode,
    ) -> tuple[tuple[str, ...], bool]:
        """Ana UI thread'inde seçili tek/çoklu ses dublaj dilini güvenli biçimde çözümler."""
        selected = self.audio_lang_combo.get().strip()
        opt = self.audio_track_map.get(selected)
        if opt is None:
            return ((), False)

        # Önizlemede tek dilli video yüklüyse gereksiz dil filtresi ve dosya etiketi ekleme
        if (
            url == self.loaded_preview_url
            and self.current_preview is not None
            and not self.current_preview.audio_tracks_summary
            and not opt.is_multi
            and not opt.is_descriptive
            and opt.source in {"default", "original"}
        ):
            return ((), False)

        langs, is_multi = parse_audio_lang_spec(opt.code)
        if mode == DownloadMode.MP3 and is_multi:
            return ((langs[0],) if langs else (), False)
        return (langs, is_multi and len(langs) >= 2 and mode == DownloadMode.MP4)

    def _reset_default_subtitle_options(self) -> None:
        defaults = get_default_subtitle_options()
        self.subtitle_map = {opt.label: opt for opt in defaults}
        labels = list(opt.label for opt in defaults)
        saved_langs = parse_subtitle_lang_spec(self.settings.subtitle_langs or "tr,en")
        saved_code = ",".join(saved_langs) if saved_langs else "tr,en"
        saved_label = format_subtitle_selection_label(saved_langs or ("tr", "en"))
        if saved_label not in self.subtitle_map:
            custom_opt = SubtitleOption(
                code=saved_code,
                label=saved_label,
                source="default",
                is_auto=True,
            )
            self.subtitle_map[saved_label] = custom_opt
            labels.append(saved_label)
        self.subtitle_combo["values"] = tuple(labels)
        self.subtitle_combo.set(saved_label)

    def _on_subtitle_toggle(self) -> None:
        if not hasattr(self, "embed_subs_check"):
            return
        out_fmt = self._get_selected_output_format()
        can_embed = self.subtitles_var.get() and out_fmt.supports_subtitle_embed
        self.embed_subs_check.config(state=tk.NORMAL if can_embed else tk.DISABLED)
        if hasattr(self, "btn_multi_sub"):
            no_subs = (
                self.current_preview is not None
                and self.current_preview.url == self.loaded_preview_url
                and not self.current_preview.subtitle_options
            )
            can_pick = not self._busy and not no_subs
            p = self.palette
            self.btn_multi_sub.config(
                state=tk.NORMAL if can_pick else tk.DISABLED,
                bg=p.fg_muted if can_pick else p.disabled_bg,
            )
        if (
            self.subtitles_var.get()
            and self.current_preview is not None
            and not self.current_preview.subtitle_options
            and hasattr(self, "status_var")
        ):
            self.status_var.set("Bu videoda altyazı bulunamadı; indirme altyazısız devam eder.")

    def _open_single_multi_subtitle_dialog(self) -> None:
        if self._busy:
            return
        if (
            self.current_preview is not None
            and self.current_preview.url == self.loaded_preview_url
            and self.current_preview.subtitle_options
        ):
            picker_options = self.current_preview.subtitle_options
        else:
            picker_options = get_default_subtitle_options()

        cur_opt = self.subtitle_map.get(self.subtitle_combo.get().strip())
        initial_langs = parse_subtitle_lang_spec(cur_opt.code if cur_opt else "")
        chosen = SubtitleMultiSelectDialog(
            self.root, picker_options, initial_langs, self.palette
        ).show()
        if not chosen:
            return

        code = ",".join(chosen)
        any_auto = any(
            opt.is_auto
            for opt in picker_options
            if opt.code.lower() in {c.lower() for c in chosen}
        ) or not (self.current_preview and self.current_preview.url == self.loaded_preview_url)

        for lbl, existing in self.subtitle_map.items():
            if existing.code.lower() == code.lower():
                self.subtitle_combo.set(lbl)
                self.subtitles_var.set(True)
                self._on_subtitle_toggle()
                return

        label = format_subtitle_selection_label(chosen)
        custom_opt = SubtitleOption(
            code=code,
            label=label,
            source="default",
            is_auto=any_auto,
        )
        self.subtitle_map[label] = custom_opt
        current_values = list(self.subtitle_combo["values"])
        if label not in current_values:
            current_values.append(label)
            self.subtitle_combo["values"] = tuple(current_values)
        self.subtitle_combo.set(label)
        self.subtitles_var.set(True)
        self._on_subtitle_toggle()

    def _on_subtitle_combo_selected(self, _event=None) -> None:
        selected = self.subtitle_combo.get()
        if selected.startswith("──"):
            valid = [v for v in self.subtitle_combo["values"] if not str(v).startswith("──")]
            if valid:
                self.subtitle_combo.set(valid[0])
                selected = valid[0]
        if selected in self.subtitle_map:
            self.subtitles_var.set(True)
            self._on_subtitle_toggle()

    def _resolve_selected_subtitle_on_main_thread(
        self, url: str
    ) -> tuple[bool, tuple[str, ...], bool]:
        """Ana UI thread'inde seçili altyazı dilini güvenli şekilde çözümler."""
        if not self.subtitles_var.get():
            return (False, (), False)

        selected = self.subtitle_combo.get().strip()
        if (
            url == self.loaded_preview_url
            and self.current_preview is not None
            and (not self.current_preview.subtitle_options or selected == NO_SUBTITLE_LABEL)
        ):
            self._append_log(
                "[*] Bu videoda indirilebilir altyazı bulunmadığı için altyazısız devam ediliyor."
            )
            return (False, (), False)

        opt = self.subtitle_map.get(selected)
        if opt is not None:
            langs = tuple(c.strip() for c in opt.code.split(",") if c.strip())
            if langs:
                return (True, langs, opt.is_auto)

        fallback_langs = tuple(
            lang.strip() for lang in (self.settings.subtitle_langs or "tr,en").split(",") if lang.strip()
        )
        return (bool(fallback_langs), fallback_langs, True)

    # ------------------------------------------------------------------
    # Kullanıcı Etkileşimleri (Ana Thread)
    # ------------------------------------------------------------------
    def _paste_from_clipboard(self) -> None:
        with contextlib.suppress(tk.TclError):
            text = self.root.clipboard_get().strip()
            if text:
                self._last_clipboard = text
                self.url_var.set(text)

    def _paste_playlist_from_clipboard(self) -> None:
        with contextlib.suppress(tk.TclError):
            text = self.root.clipboard_get().strip()
            if text:
                self._last_clipboard = text
                self.playlist_url_var.set(text)

    def _choose_output_dir(self) -> None:
        chosen = filedialog.askdirectory(initialdir=self.output_dir_var.get() or str(self.paths.default_downloads_dir))
        if chosen:
            self.output_dir_var.set(chosen)
            self.settings.output_dir = chosen
            self.settings_store.save(self.settings)

    def open_downloads_folder(self, folder: Path | None = None) -> None:
        target = folder or Path(self.output_dir_var.get() or self.paths.default_downloads_dir)
        try:
            created = open_folder_in_explorer(target)
            msg = f"[+] Klasör oluşturuldu ve açıldı: {target}" if created else f"[+] Klasör açıldı: {target}"
            self._append_log(msg)
        except Exception as exc:
            messagebox.showerror("Hata", f"Klasör açılamadı:\n{exc}")

    def cancel_active_operation(self) -> None:
        if self._busy:
            self._cancel_event.set()
            self.status_var.set("İptal ediliyor, lütfen bekleyin...")
            self._append_log("[!] İptal isteği gönderildi...")

    def _build_download_request_on_main_thread(self, url_override: str | None = None) -> DownloadRequest:
        """Tüm Tkinter değişkenlerini GÜVENLİ biçimde ana thread'de okur."""
        raw_url = (url_override if url_override is not None else self.url_var.get()).strip()
        url = validate_youtube_url(raw_url)
        clip_range = parse_clip_range(self.clip_start_var.get(), self.clip_end_var.get())

        selected_label = self.quality_combo.get().strip()
        selected_format = self.format_map.get(selected_label) if url == self.loaded_preview_url else None
        out_fmt = self._get_selected_output_format()
        if selected_format is not None and selected_format.mode != out_fmt.download_mode:
            out_fmt = (
                OutputFormat.MP3
                if selected_format.mode == DownloadMode.MP3
                else OutputFormat.MP4
            )
        mode = out_fmt.download_mode
        profile = (
            VideoProfile.SMARTBOARD_H264
            if (out_fmt.supports_smartboard_h264 and self.smartboard_var.get())
            else VideoProfile.STANDARD
        )
        audio_langs, multi_audio = self._resolve_selected_audio_on_main_thread(url, mode)
        download_subs, sub_langs, include_auto = self._resolve_selected_subtitle_on_main_thread(url)
        embed_subs = (
            download_subs and self.embed_subs_var.get() and out_fmt.supports_subtitle_embed
        )
        cut_mode = CLIP_CUT_LABELS.get(self.clip_cut_mode_var.get(), ClipCutMode.ACCURATE_H264)

        return DownloadRequest(
            url=url,
            output_dir=Path(self.output_dir_var.get() or self.paths.default_downloads_dir),
            mode=mode,
            output_format=out_fmt,
            selected_label=selected_label,
            selected_format=selected_format,
            profile=profile,
            filename_template=self.settings.filename_template,
            audio_langs=audio_langs,
            multi_audio=multi_audio,
            download_subtitles=download_subs,
            embed_subtitles=embed_subs,
            subtitle_langs=sub_langs,
            include_auto_subtitles=include_auto,
            clip_range=clip_range,
            clip_cut_mode=cut_mode,
            ignore_ssl_errors=self.settings.meb_ssl_bypass,
            browser_for_cookies=self.settings.browser_cookies,
            proxy_url=self.settings.proxy_url,
            rate_limit_kbps=self.settings.rate_limit_kbps,
        )

    # ------------------------------------------------------------------
    # Arka Plan İşçileri (EventBus Üzerinden UI'a Bildirir)
    # ------------------------------------------------------------------
    def _startup_engine_tasks(self) -> None:
        if self.engine_manager.get_missing_required(check_runnable=True):
            self.start_missing_engine_check(check_versions_after=True)
        else:
            self.start_engine_version_check(silent=True)

    def start_fetch_preview(self) -> None:
        if self._busy:
            return
        try:
            url = validate_youtube_url(self.url_var.get())
        except MebYtdError as exc:
            messagebox.showwarning("Geçersiz Bağlantı", str(exc))
            return

        self._cancel_event.clear()
        self._set_busy(True)
        self.status_var.set("Video bilgisi ve mevcut formatlar çekiliyor...")
        ignore_ssl = self.settings.meb_ssl_bypass
        browser = self.settings.browser_cookies
        proxy_url = self.settings.proxy_url

        def _worker() -> None:
            try:
                preview = self.downloader.fetch_preview(
                    url,
                    ignore_ssl_errors=ignore_ssl,
                    browser_for_cookies=browser,
                    proxy_url=proxy_url,
                    cancel_event=self._cancel_event,
                )
                thumb_bytes: bytes | None = None
                if preview.thumbnail_url:
                    try:
                        thumb_bytes = self.http_client.fetch_bytes(preview.thumbnail_url, timeout=8)
                    except Exception:
                        thumb_bytes = None
                self.event_bus.publish("preview_ready", (preview, thumb_bytes))
            except DownloadCancelledError:
                self.event_bus.publish("cancelled", "Format sorgulama iptal edildi.")
            except Exception as exc:
                self.event_bus.publish("error", ("Formatlar Alınamadı", strip_ansi(exc)))
            finally:
                self.event_bus.publish("idle", None)

        threading.Thread(target=_worker, daemon=True).start()

    def _resolve_smartboard_conflict(self, request: DownloadRequest) -> DownloadRequest | None:
        """
        Akıllı Tahta (H.264) profili açıkken kullanıcı AV1/VP9 gibi uyumsuz bir akış seçtiyse
        diyalog kutusuyla kullanıcının tercihini sorar.
        """
        selected = request.selected_format
        if (
            not request.effective_output_format.supports_smartboard_h264
            or request.profile != VideoProfile.SMARTBOARD_H264
            or selected is None
            or is_smartboard_compatible_format(selected)
        ):
            return request

        codec_name = get_short_video_codec(selected.vcodec) or selected.vcodec or "H.264 dışı"
        alt: MediaFormat | None = None
        if self.current_preview and self.current_preview.url == request.url:
            alt = find_smartboard_alternative(self.current_preview.video_formats, selected)

        alt_line = (
            f"• EVET: Akıllı Tahta uyumlu H.264 akışını indir ({alt.label})\n"
            if alt is not None
            else "• EVET: Akıllı Tahta uyumlu H.264 (avc1) eşdeğerini otomatik seçerek indir\n"
        )
        choice = messagebox.askyesnocancel(
            "Akıllı Tahta (H.264) Uyumluluk Seçimi",
            f"Seçtiğiniz video akışı ({codec_name}) Akıllı Tahta ve PowerPoint ile uyumsuz olabilir,\n"
            "ancak 'Akıllı Tahta / PowerPoint Uyumlu (H.264 + AAC)' seçeneği işaretli.\n\n"
            "Nasıl devam etmek istersiniz?\n\n"
            f"{alt_line}"
            f"• HAYIR: Seçtiğiniz {codec_name} akışını olduğu gibi indir\n"
            "• İPTAL: İşlemden vazgeç",
        )
        if choice is None:
            return None
        if choice is True:
            if alt is not None:
                return replace(
                    request,
                    selected_label=alt.label,
                    selected_format=alt,
                    profile=VideoProfile.SMARTBOARD_H264,
                )
            height_label = (
                f"MP4 - {selected.height}p (Varsa)"
                if selected.height
                else "MP4 - En İyi Kalite (Otomatik)"
            )
            return replace(
                request,
                selected_label=height_label,
                selected_format=None,
                profile=VideoProfile.SMARTBOARD_H264,
            )
        return replace(request, profile=VideoProfile.STANDARD)

    def _validate_clip_duration(self, request: DownloadRequest) -> DownloadRequest | None:
        """Önizleme süresi biliniyorsa klip zaman aralığının video süresini aşmasını kontrol eder."""
        if (
            request.clip_range is None
            or self.current_preview is None
            or self.current_preview.url != request.url
            or self.current_preview.duration_seconds is None
        ):
            return request

        dur = self.current_preview.duration_seconds
        status, adjusted = validate_clip_against_duration(request.clip_range, dur)
        dur_text = format_duration_seconds(dur)
        if status == "out_of_range":
            messagebox.showwarning(
                "Geçersiz Klip Aralığı",
                f"Klip başlangıç süresi, videonun toplam süresini ({dur_text}) aşıyor.\n"
                "Lütfen daha küçük bir başlangıç zamanı girin.",
            )
            return None
        if status == "clamp_end" and adjusted is not None:
            clamp_ok = messagebox.askyesno(
                "Klip Bitiş Süresi Uyarısı",
                f"Girilen klip bitiş süresi video toplam süresini ({dur_text}) aşıyor.\n"
                f"Bitiş süresi otomatik olarak {dur_text} olacak şekilde devam edilsin mi?",
            )
            if not clamp_ok:
                return None
            return replace(request, clip_range=adjusted)
        return request

    def _check_disk_space_before_download(self, request: DownloadRequest) -> bool:
        """İndirme öncesi hedef sürücüde yeterli boş alan olup olmadığını kontrol eder."""
        try:
            free_mb = get_free_disk_space_mb(request.output_dir)
        except Exception:
            return True

        estimated_bytes = (
            request.selected_format.filesize_bytes if request.selected_format is not None else None
        )
        ok, required_mb = check_disk_space_sufficient(free_mb, estimated_bytes)
        if ok:
            return True

        size_note = (
            f"Tahmini ihtiyaç (güvenlik payı dahil): ~{required_mb:.0f} MB\n"
            if estimated_bytes
            else f"Önerilen en az boş alan: {required_mb:.0f} MB\n"
        )
        return messagebox.askyesno(
            "Düşük Disk Alanı Uyarısı",
            f"Kayıt klasöründeki boş disk alanı düşük görünüyor!\n\n"
            f"Klasör: {request.output_dir}\n"
            f"Mevcut boş alan: {free_mb:.0f} MB\n"
            f"{size_note}\n"
            "Yine de indirmeyi başlatmak ister misiniz?",
        )

    def _check_ffmpeg_before_download(self, requests: list[DownloadRequest]) -> bool:
        for req in requests:
            _mode, selector, _br = resolve_format_selection(
                mode=req.mode,
                selected_label=req.selected_label,
                selected_format=req.selected_format,
                profile=req.profile,
                audio_langs=req.audio_langs,
                multi_audio=req.multi_audio,
                output_format=req.effective_output_format,
            )
            if download_requires_ffmpeg(req, selector):
                if not self.downloader.has_usable_ffmpeg():
                    install_now = messagebox.askyesno(
                        "FFmpeg Motoru Eksik veya Çalışmıyor",
                        "Seçilen video/ses formatını birleştirmek veya dönüştürmek için FFmpeg (ffmpeg.exe) gereklidir.\n"
                        "FFmpeg olmadan yüksek kaliteli videolar sessiz inebilir veya birleştirilemez.\n\n"
                        "Eksik veya uyumsuz yardımcı motorları şimdi otomatik kurmak/onarmak ister misiniz?",
                    )
                    if install_now:
                        self.root.after(50, self.start_missing_engine_check)
                    return False
                break
        return True

    def start_download(self) -> None:
        if self._busy or self._starting_download:
            return
        self._starting_download = True
        try:
            try:
                request = self._build_download_request_on_main_thread()
            except MebYtdError as exc:
                messagebox.showwarning("Uyarı", str(exc))
                return

            checked_clip = self._validate_clip_duration(request)
            if checked_clip is None:
                return
            request = checked_clip

            resolved = self._resolve_smartboard_conflict(request)
            if resolved is None:
                return
            request = resolved

            if not self._check_disk_space_before_download(request):
                return

            if not self._check_ffmpeg_before_download([request]):
                return

            if self.history_store.has_downloaded(request.url):
                again = messagebox.askyesno(
                    "Tekrar İndirme Onayı",
                    "Bu video daha önce başarıyla indirilmiş görünüyor.\nYine de tekrar indirmek ister misiniz?",
                )
                if not again:
                    return

            if self._busy or self._closing:
                return

            self._cancel_event.clear()
            self._set_busy(True)
            self.progress_var.set(0.0)
            self.status_var.set("İndirme başlatılıyor...")
        finally:
            self._starting_download = False

        def _worker() -> None:
            try:
                result = self.downloader.download(
                    request,
                    progress_cb=lambda info: self.event_bus.publish("progress", info),
                    cancel_event=self._cancel_event,
                )
                self.history_store.add(
                    HistoryEntry(
                        entry_id=None,
                        url=result.url,
                        title=result.title,
                        mode=result.effective_output_format.value.upper(),
                        quality=result.quality_label,
                        output_path=str(result.output_file or result.output_dir),
                        status="Tamamlandı",
                    )
                )
                self.event_bus.publish("download_complete", result)
            except DownloadCancelledError:
                self.event_bus.publish("cancelled", "İndirme kullanıcı tarafından iptal edildi.")
            except Exception as exc:
                self.history_store.add(
                    HistoryEntry(
                        entry_id=None,
                        url=request.url,
                        title=request.url,
                        mode=request.effective_output_format.value.upper(),
                        quality=request.selected_label,
                        output_path=str(request.output_dir),
                        status="Hata",
                    )
                )
                self.event_bus.publish("error", ("İndirme Hatası", strip_ansi(exc)))
            finally:
                self.event_bus.publish("history_changed", None)
                self.event_bus.publish("idle", None)

        worker = threading.Thread(target=_worker, daemon=True)
        self._active_worker_thread = worker
        worker.start()

    def _add_current_to_queue(self) -> None:
        try:
            req = self._build_download_request_on_main_thread()
        except MebYtdError as exc:
            messagebox.showwarning("Uyarı", str(exc))
            return

        checked_clip = self._validate_clip_duration(req)
        if checked_clip is None:
            return
        req = checked_clip

        resolved = self._resolve_smartboard_conflict(req)
        if resolved is None:
            return
        req = resolved

        title = self.current_preview.title if (self.current_preview and self.current_preview.url == req.url) else req.url
        item = QueueItem(
            item_id=str(uuid.uuid4())[:8],
            url=req.url,
            title=title,
            mode=req.mode,
            output_format=req.effective_output_format,
            quality_label=req.selected_label,
            profile=req.profile,
            audio_langs=req.audio_langs,
            multi_audio=req.multi_audio,
            download_subtitles=req.download_subtitles,
            embed_subtitles=req.embed_subtitles,
            subtitle_langs=req.subtitle_langs,
            include_auto_subtitles=req.include_auto_subtitles,
            clip_range=req.clip_range,
            clip_cut_mode=req.clip_cut_mode,
            selected_format=req.selected_format,
        )
        self.queue_items.append(item)
        self._persist_queue()
        self._refresh_queue_table()
        self._append_log(f"[+] Kuyruğa eklendi: {title}")

    def start_load_playlist(self) -> None:
        if self._busy:
            return
        try:
            url = validate_youtube_url(self.playlist_url_var.get())
        except MebYtdError as exc:
            messagebox.showwarning("Uyarı", str(exc))
            return

        self._cancel_event.clear()
        self._set_busy(True)
        self.status_var.set("Oynatma listesi çözümleniyor...")
        ignore_ssl = self.settings.meb_ssl_bypass
        browser = self.settings.browser_cookies
        proxy_url = self.settings.proxy_url

        def _worker() -> None:
            try:
                entries = self.downloader.fetch_playlist_entries(
                    url,
                    ignore_ssl_errors=ignore_ssl,
                    browser_for_cookies=browser,
                    proxy_url=proxy_url,
                    cancel_event=self._cancel_event,
                )
                self.event_bus.publish("playlist_loaded", entries)
            except DownloadCancelledError:
                self.event_bus.publish("cancelled", "Playlist yükleme iptal edildi.")
            except Exception as exc:
                self.event_bus.publish("error", ("Playlist Hatası", strip_ansi(exc)))
            finally:
                self.event_bus.publish("idle", None)

        threading.Thread(target=_worker, daemon=True).start()

    def retry_failed_queue_items(self) -> None:
        """Kuyruktaki tüm hatalı veya iptal edilmiş videoları sıfırlayıp yeniden indirir."""
        if self._busy:
            return
        retryable = [
            item
            for item in self.queue_items
            if item.status in (QueueStatus.FAILED, QueueStatus.CANCELLED)
        ]
        if not retryable:
            messagebox.showinfo(
                "Hatalı Video Yok",
                "Yeniden denenecek hatalı veya iptal edilmiş video bulunmuyor.",
            )
            return

        for item in retryable:
            item.status = QueueStatus.PENDING
            item.error_message = ""
            item.progress = 0.0

        self.downloader.reset_session_cache()
        self._persist_queue()
        self._refresh_queue_table()
        self._append_log(
            f"[*] {len(retryable)} hatalı/iptal video taze oturumla yeniden deneniyor..."
        )
        self.start_queue_processing()

    def start_queue_processing(self) -> None:
        if self._busy:
            return
        pending = [item for item in self.queue_items if item.status == QueueStatus.PENDING]
        if not pending:
            messagebox.showinfo("Kuyruk Boş", "İndirilecek bekleyen video bulunmuyor.")
            return

        output_dir = Path(self.output_dir_var.get() or self.paths.default_downloads_dir)
        template = self.settings.filename_template
        ignore_ssl = self.settings.meb_ssl_bypass
        browser = self.settings.browser_cookies
        proxy_url = self.settings.proxy_url
        rate_limit_kbps = self.settings.rate_limit_kbps

        # Arka plan thread'i UI listesi üzerindeki QueueItem'ları doğrudan değiştirmesin diye kopya alırız
        pending_specs = [
            (
                item.item_id,
                item.title,
                DownloadRequest(
                    url=item.url,
                    output_dir=output_dir,
                    mode=item.mode,
                    output_format=item.effective_output_format,
                    selected_label=item.quality_label,
                    selected_format=item.selected_format,
                    profile=item.profile,
                    filename_template=template,
                    audio_langs=item.audio_langs,
                    multi_audio=item.multi_audio,
                    download_subtitles=item.download_subtitles,
                    embed_subtitles=item.embed_subtitles,
                    subtitle_langs=item.subtitle_langs,
                    include_auto_subtitles=item.include_auto_subtitles,
                    clip_range=item.clip_range,
                    clip_cut_mode=item.clip_cut_mode,
                    ignore_ssl_errors=ignore_ssl,
                    browser_for_cookies=browser,
                    proxy_url=proxy_url,
                    rate_limit_kbps=rate_limit_kbps,
                ),
            )
            for item in pending
        ]

        if not self._check_ffmpeg_before_download([req for _, _, req in pending_specs]):
            return

        self._cancel_event.clear()
        self._set_busy(True)
        self.notebook.select(self.tab_downloader)

        def _worker() -> None:
            completed = 0
            warnings: list[str] = []
            total = len(pending_specs)
            for idx, (item_id, item_title, req) in enumerate(pending_specs, start=1):
                if self._cancel_event.is_set():
                    self.event_bus.publish(
                        "queue_item_state", (item_id, QueueStatus.CANCELLED, None, "")
                    )
                    break

                self.event_bus.publish(
                    "queue_item_state", (item_id, QueueStatus.DOWNLOADING, None, "")
                )
                self.event_bus.publish("status", f"Kuyruk ({idx}/{total}): {item_title[:50]}")

                try:
                    result = self.downloader.download(
                        req,
                        progress_cb=lambda info: self.event_bus.publish("progress", info),
                        cancel_event=self._cancel_event,
                    )
                    resolved_title = (
                        result.title if (result.title and result.title != result.url) else item_title
                    )
                    self.event_bus.publish(
                        "queue_item_state", (item_id, QueueStatus.COMPLETED, resolved_title, "")
                    )
                    completed += 1
                    if result.subtitle_warning:
                        warnings.append(f"{resolved_title}: {result.subtitle_warning}")
                    self.history_store.add(
                        HistoryEntry(
                            entry_id=None,
                            url=result.url,
                            title=resolved_title,
                            mode=result.effective_output_format.value.upper(),
                            quality=result.quality_label,
                            output_path=str(result.output_file or result.output_dir),
                            status="Tamamlandı",
                        )
                    )
                except DownloadCancelledError:
                    self.event_bus.publish(
                        "queue_item_state", (item_id, QueueStatus.CANCELLED, None, "")
                    )
                    self.event_bus.publish("cancelled", "Kuyruk indirmesi iptal edildi.")
                    break
                except Exception as exc:
                    err_text = strip_ansi(exc)[:120]
                    self.event_bus.publish(
                        "queue_item_state", (item_id, QueueStatus.FAILED, None, err_text)
                    )
                    self.history_store.add(
                        HistoryEntry(
                            entry_id=None,
                            url=req.url,
                            title=item_title,
                            mode=req.effective_output_format.value.upper(),
                            quality=req.selected_label,
                            output_path=str(output_dir),
                            status="Hata",
                        )
                    )
                finally:
                    self.event_bus.publish("history_changed", None)

            if not self._cancel_event.is_set():
                self.event_bus.publish("queue_finished", (completed, total, output_dir, warnings))
            self.event_bus.publish("idle", None)

        threading.Thread(target=_worker, daemon=True).start()

    def start_missing_engine_check(self, *, check_versions_after: bool = False) -> None:
        if self._busy:
            return
        missing = self.engine_manager.get_missing_required(check_runnable=True)
        if not missing:
            self._refresh_engine_table()
            if check_versions_after:
                self.start_engine_version_check(silent=True)
            return

        self._cancel_event.clear()
        self._set_busy(True)
        self.progress_var.set(0.0)

        def _worker() -> None:
            try:
                results = self.engine_manager.install_missing_engines(
                    progress_cb=lambda pct: self.event_bus.publish("percent", pct),
                    status_cb=lambda text: self.event_bus.publish("status", text),
                    cancel_event=self._cancel_event,
                )
                failed = [k for k, ok in results.items() if not ok]
                if failed:
                    self.event_bus.publish(
                        "status",
                        f"Eksik motor kurulumu tamamlanamadı: {', '.join(failed)}",
                    )
                    self.event_bus.publish(
                        "error",
                        (
                            "Eksik Motor Kurulumu Tamamlanamadı",
                            f"Şu yardımcı motorlar kurulamadı: {', '.join(failed)}\n\n"
                            "FFmpeg olmadan yüksek kaliteli videolar sesle birleştirilemez. "
                            "İnternet bağlantınızı veya Windows Defender karantinasını kontrol edip "
                            "'Ayarlar & Tanılama' sekmesinden tekrar deneyin.",
                        ),
                    )
                else:
                    self.event_bus.publish("status", "Hazır")
            except DownloadCancelledError:
                self.event_bus.publish("cancelled", "Motor kurulumu iptal edildi.")
            finally:
                self.event_bus.publish("engines_updated", check_versions_after)
                self.event_bus.publish("idle", None)

        threading.Thread(target=_worker, daemon=True).start()

    def start_engine_version_check(self, *, silent: bool = False) -> None:
        """Yerel motor sürümleri ile internetteki en güncel sürümleri sorgular."""
        if self._checking_versions:
            return
        if not silent and self._busy:
            return

        self._checking_versions = True
        self.engine_check_summary_lbl.config(text="Sürümler sorgulanıyor...")
        if not silent:
            self._set_busy(True)
            self.status_var.set("Motor sürümleri ve güncel çevrimiçi sürümler sorgulanıyor...")

        def _worker() -> None:
            try:
                statuses = self.engine_manager.check_all_versions(include_online=True)
                self.event_bus.publish("engine_versions_ready", (statuses, silent))
            except Exception as exc:
                self.event_bus.publish("engine_versions_failed", (strip_ansi(exc), silent))
            finally:
                if not silent:
                    self.event_bus.publish("idle", None)

        threading.Thread(target=_worker, daemon=True).start()

    def start_update_outdated_engines(self) -> None:
        """Kurulu sürümünden daha yenisi bulunan (veya eksik olan) tüm motorları günceller."""
        if self._busy:
            return

        self._cancel_event.clear()
        self._set_busy(True)
        self.progress_var.set(0.0)
        self.status_var.set("Güncel motor sürümleri kontrol ediliyor...")
        cached_statuses = list(self._engine_statuses)

        def _worker() -> None:
            try:
                has_online = any(st.latest_version for st in cached_statuses)
                statuses = (
                    cached_statuses
                    if (cached_statuses and has_online)
                    else self.engine_manager.check_all_versions(include_online=True)
                )
                targets = [
                    st for st in statuses if (not st.exists) or (not st.runnable) or st.update_available
                ]
                if not targets:
                    self.event_bus.publish("engine_versions_ready", (statuses, True))
                    self.event_bus.publish(
                        "info",
                        ("Motorlar Güncel", "Tüm yardımcı motorlar zaten en güncel sürümde."),
                    )
                    self.event_bus.publish("status", "Hazır")
                    return

                results = self.engine_manager.update_outdated_engines(
                    statuses,
                    progress_cb=lambda pct: self.event_bus.publish("percent", pct),
                    status_cb=lambda text: self.event_bus.publish("status", text),
                    cancel_event=self._cancel_event,
                )
                refreshed = self.engine_manager.check_all_versions(include_online=True)
                self.event_bus.publish("engine_versions_ready", (refreshed, True))

                ok_names = [k for k, v in results.items() if v]
                fail_names = [k for k, v in results.items() if not v]
                lines = []
                if ok_names:
                    lines.append(f"Güncellenenler: {', '.join(ok_names)}")
                if fail_names:
                    lines.append(f"Başarısız olanlar: {', '.join(fail_names)}")
                self.event_bus.publish(
                    "info",
                    ("Motor Güncelleme Özeti", "\n".join(lines) or "Güncelleme tamamlandı."),
                )
                self.event_bus.publish("status", "Hazır")
            except DownloadCancelledError:
                self.event_bus.publish("cancelled", "Motor güncellemesi iptal edildi.")
            except Exception as exc:
                self.event_bus.publish("error", ("Güncelleme Hatası", strip_ansi(exc)))
            finally:
                self.event_bus.publish("idle", None)

        threading.Thread(target=_worker, daemon=True).start()

    def start_update_chromedriver(self) -> None:
        if self._busy:
            return
        self._cancel_event.clear()
        self._set_busy(True)
        self.progress_var.set(0.0)

        def _worker() -> None:
            try:
                version = self.engine_manager.update_chromedriver(
                    progress_cb=lambda pct: self.event_bus.publish("percent", pct),
                    status_cb=lambda text: self.event_bus.publish("status", text),
                    cancel_event=self._cancel_event,
                )
                self.event_bus.publish("info", ("Güncellendi", f"ChromeDriver ({version}) başarıyla indirildi."))
            except DownloadCancelledError:
                self.event_bus.publish("cancelled", "ChromeDriver güncellemesi iptal edildi.")
            except Exception as exc:
                self.event_bus.publish("error", ("Güncelleme Hatası", strip_ansi(exc)))
            finally:
                self.event_bus.publish("engines_updated", None)
                self.event_bus.publish("idle", None)

        threading.Thread(target=_worker, daemon=True).start()

    def start_update_ytdlp(self) -> None:
        if self._busy:
            return
        self._cancel_event.clear()
        self._set_busy(True)
        self.progress_var.set(0.0)

        def _worker() -> None:
            try:
                path = self.engine_manager.update_ytdlp_binary(
                    progress_cb=lambda pct: self.event_bus.publish("percent", pct),
                    status_cb=lambda text: self.event_bus.publish("status", text),
                    cancel_event=self._cancel_event,
                )
                self.event_bus.publish("info", ("Güncellendi", f"Harici yt-dlp.exe güncellendi:\n{path}"))
            except DownloadCancelledError:
                self.event_bus.publish("cancelled", "yt-dlp.exe güncellemesi iptal edildi.")
            except Exception as exc:
                self.event_bus.publish("error", ("Güncelleme Hatası", strip_ansi(exc)))
            finally:
                self.event_bus.publish("engines_updated", None)
                self.event_bus.publish("idle", None)

        threading.Thread(target=_worker, daemon=True).start()

    def start_app_update_check(self, *, silent: bool = False) -> None:
        """GitHub Releases üzerinden yeni program sürümü olup olmadığını denetler."""
        if self._checking_app_update:
            return
        if not silent and self._busy:
            return

        self._checking_app_update = True
        self.app_update_status_lbl.config(text=f"Program Sürümü: v{__version__}  ·  Sürüm denetleniyor...")
        if not silent:
            self._set_busy(True)
            self.status_var.set("GitHub üzerinden yeni program sürümü kontrol ediliyor...")

        def _worker() -> None:
            try:
                info = self.app_updater.check_for_update()
                self.event_bus.publish("app_update_checked", (info, silent))
            except Exception as exc:
                self.event_bus.publish("app_update_check_failed", (strip_ansi(exc), silent))
            finally:
                if not silent:
                    self.event_bus.publish("idle", None)

        threading.Thread(target=_worker, daemon=True).start()

    def start_apply_app_update(self, info: AppUpdateInfo) -> None:
        """Onaylanan yeni uygulama sürümünü indirip doğrular ve otomatik uygular."""
        if self._busy:
            self._append_log(
                f"[!] v{info.latest_version} güncellemesi başlatılamadı: aktif işlem devam ediyor."
            )
            messagebox.showinfo(
                "İşlem Devam Ediyor",
                f"Aktif bir işlem devam ettiği için v{info.latest_version} güncellemesi şu an başlatılamadı.\n"
                "Mevcut işlem bittikten sonra 'Ayarlar & Tanılama' sekmesinden güncellemeyi tekrar başlatabilirsiniz.",
            )
            return

        self._cancel_event.clear()
        self._set_busy(True)
        self.progress_var.set(0.0)
        self.notebook.select(self.tab_downloader)
        self.status_var.set(f"Yeni sürüm v{info.latest_version} indiriliyor...")

        def _worker() -> None:
            try:
                downloaded_path, will_self_replace = self.app_updater.download_update(
                    info,
                    progress_cb=lambda pct: self.event_bus.publish("percent", pct),
                    status_cb=lambda text: self.event_bus.publish("status", text),
                    cancel_event=self._cancel_event,
                )
                self.event_bus.publish(
                    "app_update_downloaded", (info, downloaded_path, will_self_replace)
                )
            except DownloadCancelledError:
                self.event_bus.publish("cancelled", "Program güncellemesi iptal edildi.")
            except Exception as exc:
                self.event_bus.publish("error", ("Program Güncelleme Hatası", strip_ansi(exc)))
            finally:
                self.event_bus.publish("idle", None)

        threading.Thread(target=_worker, daemon=True).start()

    def start_diagnostics(self) -> None:
        if self._busy:
            return
        self._set_busy(True)
        self.status_var.set("MEB ağı ve sistem tanılama çalışıyor...")
        output_dir = Path(self.output_dir_var.get() or self.paths.default_downloads_dir)

        def _worker() -> None:
            try:
                checks = self.diagnostics.run_all(output_dir=output_dir)
                self.event_bus.publish("diagnostics_ready", checks)
            finally:
                self.event_bus.publish("idle", None)

        threading.Thread(target=_worker, daemon=True).start()

    # ------------------------------------------------------------------
    # EventBus Tüketici (Sadece Ana UI Thread'inde Çalışır)
    # ------------------------------------------------------------------
    def _poll_events(self) -> None:
        try:
            for event in self.event_bus.drain():
                try:
                    self._handle_event(event.kind, event.payload)
                except Exception:
                    logger.exception("UI olayı işlenirken hata oluştu (%s)", event.kind)
        finally:
            if not self._closing:
                with contextlib.suppress(tk.TclError):
                    self.root.after(50, self._poll_events)

    def _handle_event(self, kind: str, payload) -> None:
        if kind == "log":
            self._append_log(str(payload))
        elif kind == "status":
            self.status_var.set(str(payload))
        elif kind == "percent":
            self.progress_var.set(float(payload))
        elif kind == "progress":
            info: ProgressInfo = payload
            self.progress_var.set(info.percent)
            if info.speed_text:
                self.status_var.set(
                    f"{info.phase} ({info.stream_label}): %{info.percent:.1f} | "
                    f"Hız: {info.speed_text} | Kalan: {info.eta_text}"
                )
            else:
                self.status_var.set(info.phase)
        elif kind == "preview_ready":
            preview, thumb_bytes = payload
            self._apply_preview(preview, thumb_bytes)
        elif kind == "download_complete":
            result: DownloadResult = payload
            self.progress_var.set(100.0)
            if result.subtitle_warning:
                self.status_var.set(f"Tamamlandı (Altyazısız) · {result.strategy_used}")
            else:
                self.status_var.set(f"Tamamlandı! ({result.strategy_used})")
            if self.settings.open_folder_prompt:
                warning_note = f"\n\nNot: {result.subtitle_warning}" if result.subtitle_warning else ""
                if messagebox.askyesno(
                    "Tamamlandı",
                    f"İndirme işlemi tamamlandı!\n\nBaşlık: {result.title}\n"
                    f"Kayıt Yeri: {result.output_dir}{warning_note}\n\nKlasör açılsın mı?",
                ):
                    self.open_downloads_folder(result.output_dir)
        elif kind == "playlist_loaded":
            entries = payload
            if not entries:
                self.status_var.set("Oynatma listesi boş.")
                messagebox.showinfo("Liste Boş", "Oynatma listesinde eklenebilecek video bulunamadı.")
                return
            configs = build_default_playlist_configs(entries, self.settings)
            chosen_configs = PlaylistSelectionDialog(self.root, configs, self.palette).show()
            if not chosen_configs:
                self.status_var.set("Hazır")
                self._append_log("[*] Oynatma listesi video seçimi iptal edildi.")
                return
            for cfg in chosen_configs:
                self.queue_items.append(
                    QueueItem(
                        item_id=str(uuid.uuid4())[:8],
                        url=cfg.entry.url,
                        title=cfg.entry.title,
                        mode=cfg.mode,
                        output_format=cfg.effective_output_format,
                        quality_label=cfg.quality_label,
                        profile=cfg.profile,
                        audio_langs=cfg.audio_langs,
                        multi_audio=cfg.multi_audio,
                        download_subtitles=cfg.download_subtitles,
                        embed_subtitles=cfg.embed_subtitles,
                        subtitle_langs=cfg.subtitle_langs,
                        include_auto_subtitles=cfg.include_auto_subtitles,
                        clip_range=cfg.clip_range,
                        clip_cut_mode=cfg.clip_cut_mode,
                    )
                )
            self._persist_queue()
            self._refresh_queue_table()
            self.status_var.set(f"{len(chosen_configs)} video kuyruğa eklendi.")
            self._append_log(f"[+] Oynatma listesinden {len(chosen_configs)} video kuyruğa eklendi.")
            messagebox.showinfo(
                "Liste Eklendi",
                f"Seçtiğiniz {len(chosen_configs)}/{len(entries)} video özel ayarlarıyla kuyruğa eklendi.",
            )
        elif kind == "queue_item_state":
            item_id, status, new_title, error_msg = payload
            for item in self.queue_items:
                if item.item_id == item_id:
                    item.status = status
                    item.error_message = error_msg
                    if new_title:
                        item.title = new_title
                    break
            self._persist_queue()
            self._refresh_queue_table()
        elif kind == "queue_updated":
            self._refresh_queue_table()
        elif kind == "queue_finished":
            completed, total, folder, warnings = payload
            if completed == 0:
                self.status_var.set(f"Kuyruk başarısız: 0/{total} video indirildi.")
                messagebox.showerror(
                    "Kuyruk Başarısız",
                    f"Kuyruktaki hiçbir video indirilemedi (0/{total}).\n"
                    "Hata ayrıntıları için 'İşlem Kayıtları' bölümünü kontrol edin.",
                )
            else:
                self.status_var.set(f"Kuyruk tamamlandı: {completed}/{total} başarılı.")
                warn_text = ""
                if warnings:
                    warn_text = (
                        f"\n\nNot: {len(warnings)} videoda altyazı alınamadığı için video altyazısız indirildi."
                    )
                if messagebox.askyesno(
                    "Kuyruk Tamamlandı",
                    f"Toplu indirme tamamlandı ({completed}/{total} başarılı).{warn_text}\n"
                    "Kayıt klasörü açılsın mı?",
                ):
                    self.open_downloads_folder(folder)
        elif kind == "history_changed":
            self._refresh_history_table()
        elif kind == "engines_updated":
            self._refresh_engine_table()
            if payload is True:
                self.root.after(200, lambda: self.start_engine_version_check(silent=True))
        elif kind == "engine_versions_ready":
            statuses, silent = payload
            self._checking_versions = False
            self._engine_statuses = statuses
            self._refresh_engine_table(statuses)
            outdated = [st for st in statuses if st.update_available]
            missing = [st for st in statuses if not st.exists]
            broken = [st for st in statuses if st.exists and not st.runnable]
            if outdated or missing or broken:
                parts = []
                if broken:
                    broken_desc = ", ".join(
                        f"{st.name} ({st.error_detail})" if st.error_detail else st.name
                        for st in broken
                    )
                    parts.append(f"Çalışmayan/uyumsuz: {broken_desc}")
                    self._append_log(
                        f"[!] Çalıştırılamayan/uyumsuz motor tespit edildi: {broken_desc}. "
                        "'Ayarlar & Tanılama' sekmesinden tek tıkla uyumlu sürüm kurulabilir."
                    )
                if outdated:
                    diffs = ", ".join(
                        f"{st.name} ({st.installed_version} → {st.latest_version})"
                        for st in outdated
                    )
                    parts.append(f"Güncelleme var: {diffs}")
                    self._append_log(
                        f"[*] Yeni sürümü bulunan motorlar: {diffs}. "
                        "'Ayarlar & Tanılama' sekmesinden tek tıkla güncelleyebilirsiniz."
                    )
                if missing:
                    parts.append(f"Eksik: {', '.join(st.name for st in missing)}")
                summary_bits = []
                if broken:
                    summary_bits.append(f"{len(broken)} uyumsuz/bozuk")
                if outdated:
                    summary_bits.append(f"{len(outdated)} güncelleme")
                if missing:
                    summary_bits.append(f"{len(missing)} eksik")
                self.engine_check_summary_lbl.config(text=", ".join(summary_bits) + " motor")
                if not silent:
                    self.status_var.set("Motor sürüm kontrolü tamamlandı.")
                    if messagebox.askyesno(
                        "Motor Güncelleme / Onarım Gerekli",
                        "\n".join(parts)
                        + "\n\nGüncel olmayan, eksik veya uyumsuz motorlar şimdi güncellensin/onarılsın mı?",
                    ):
                        self.root.after(100, self.start_update_outdated_engines)
            else:
                self.engine_check_summary_lbl.config(text="Tüm motorlar güncel ✓")
                if not silent:
                    self.status_var.set("Tüm motorlar güncel.")
                    messagebox.showinfo(
                        "Sürüm Kontrolü",
                        "Tüm yardımcı motorlar en güncel sürümde.",
                    )
        elif kind == "engine_versions_failed":
            err_msg, silent = payload
            self._checking_versions = False
            self.engine_check_summary_lbl.config(text="Sürüm sorgulanamadı")
            if not silent:
                messagebox.showwarning("Sürüm Sorgulama Hatası", err_msg)
        elif kind == "app_update_checked":
            update_info, silent = payload
            self._checking_app_update = False
            self._handle_app_update_result(update_info, silent=silent)
        elif kind == "app_update_check_failed":
            err_msg, silent = payload
            self._checking_app_update = False
            self.app_update_status_lbl.config(
                text=f"Program Sürümü: v{__version__}  ·  Güncelleme denetlenemedi"
            )
            if not silent:
                self.status_var.set("Program sürümü denetlenemedi.")
                messagebox.showwarning("Güncelleme Denetlenemedi", err_msg)
        elif kind == "app_update_downloaded":
            update_info, downloaded_path, will_self_replace = payload
            self._apply_downloaded_app_update(update_info, downloaded_path, will_self_replace)
        elif kind == "diagnostics_ready":
            self._render_diagnostics(payload)
            self.status_var.set("Tanılama tamamlandı.")
        elif kind == "cancelled":
            self.status_var.set(str(payload))
            self._append_log(f"[!] {payload}")
        elif kind == "info":
            title, msg = payload
            messagebox.showinfo(title, msg)
        elif kind == "error":
            title, msg = payload
            self.status_var.set(f"{title}!")
            messagebox.showerror(title, msg)
        elif kind == "idle":
            self._set_busy(False)

    def _apply_preview(self, preview: VideoPreview, thumb_bytes: bytes | None) -> None:
        self.current_preview = preview
        self.loaded_preview_url = preview.url
        self.preview_title_lbl.config(text=preview.title)

        meta_parts = [
            f"Kanal: {preview.uploader}",
            f"Süre: {preview.duration_text}",
            f"{len(preview.video_formats)} video / {len(preview.audio_formats)} ses",
        ]
        if preview.audio_tracks_summary:
            meta_parts.append(preview.audio_tracks_summary)
        meta_parts.append(preview.subtitle_summary)
        self.preview_meta_lbl.config(text="  ·  ".join(meta_parts))

        # Opsiyonel Pillow küçük resim gösterimi
        self._thumb_photo = None
        if thumb_bytes:
            try:
                from PIL import Image, ImageTk

                img = Image.open(io.BytesIO(thumb_bytes))
                img.thumbnail((128, 72))
                photo = ImageTk.PhotoImage(img)
                self._thumb_photo = photo
                self.thumb_label.config(image=photo, text="")
            except Exception:
                self.thumb_label.config(image="", text="Video Hazır")
        else:
            self.thumb_label.config(image="", text="Video Hazır")

        new_map: dict[str, MediaFormat] = {}
        values: list[str] = []
        if preview.audio_formats:
            values.append(SEPARATOR_AUDIO)
            for fmt in preview.audio_formats:
                new_map[fmt.label] = fmt
                values.append(fmt.label)
        if preview.video_formats:
            values.append(SEPARATOR_VIDEO)
            for fmt in preview.video_formats:
                new_map[fmt.label] = fmt
                values.append(fmt.label)

        self.format_map = new_map
        if values:
            self.quality_combo["values"] = values
            current_mode = DownloadMode(self.mode_var.get())
            profile = (
                VideoProfile.SMARTBOARD_H264
                if self.smartboard_var.get()
                else VideoProfile.STANDARD
            )
            if current_mode == DownloadMode.MP3 and preview.audio_formats:
                self.quality_combo.set(preview.audio_formats[0].label)
            elif preview.video_formats:
                preferred = select_preferred_video_format(preview.video_formats, profile)
                self.quality_combo.set((preferred or preview.video_formats[0]).label)
            else:
                self.quality_combo.set(values[0])

        # Ses / Dublaj ve Altyazı Combobox'larını videonun gerçek mevcut izleriyle doldur
        self._populate_audio_track_combo(preview)
        self._populate_subtitle_combo(preview)
        self._on_subtitle_toggle()
        self._sync_audio_controls()

        audio_note = f" · {preview.audio_tracks_summary}" if preview.audio_tracks_summary else ""
        self.status_var.set(
            f"{len(preview.audio_formats)} ses, {len(preview.video_formats)} video formatı{audio_note} · {preview.subtitle_summary}"
        )

    def _populate_audio_track_combo(self, preview: VideoPreview) -> None:
        opts = preview.audio_track_options
        non_desc_single = [o for o in opts if not o.is_multi and not o.is_descriptive]

        if len(non_desc_single) <= 1:
            if non_desc_single:
                single_opt = non_desc_single[0]
                label = f"Varsayılan / {single_opt.label}"
                default_opt = AudioTrackOption(
                    code="",
                    label=label,
                    source="default",
                    is_original=True,
                    sample_format_id=single_opt.sample_format_id,
                )
            else:
                default_opt = get_default_audio_track_options()[0]
            self.audio_track_map = {default_opt.label: default_opt}
            self.audio_lang_combo["values"] = (default_opt.label,)
            self.audio_lang_combo.set(default_opt.label)
            return

        orig_group = [o for o in opts if o.source == "original"]
        dub_group = [o for o in opts if o.source in {"dubbed", "auto_dubbed"}]
        multi_group = [o for o in opts if o.is_multi]
        desc_group = [o for o in opts if o.is_descriptive]

        new_map: dict[str, AudioTrackOption] = {}
        values: list[str] = []

        if orig_group:
            values.append(SEPARATOR_AUDIO_ORIG)
            for opt in orig_group:
                new_map[opt.label] = opt
                values.append(opt.label)
        if dub_group:
            values.append(SEPARATOR_AUDIO_DUB)
            for opt in dub_group:
                new_map[opt.label] = opt
                values.append(opt.label)
        if multi_group:
            values.append(SEPARATOR_AUDIO_MULTI)
            for opt in multi_group:
                new_map[opt.label] = opt
                values.append(opt.label)
        if desc_group:
            values.append(SEPARATOR_AUDIO_DESC)
            for opt in desc_group:
                new_map[opt.label] = opt
                values.append(opt.label)

        self.audio_track_map = new_map
        self.audio_lang_combo["values"] = tuple(values)

        # Ayarlar'daki varsayılan ses tercihine göre en uygun seçeneği ön seç
        pref_langs, pref_multi = parse_audio_lang_spec(self.settings.default_audio_lang)
        orig_code = orig_group[0].code if orig_group else ""
        chosen: AudioTrackOption | None = None

        if pref_multi and len(pref_langs) >= 2 and self.mode_var.get() == DownloadMode.MP4.value:
            resolved_codes = tuple(
                dict.fromkeys(orig_code if c == "orig" else c for c in pref_langs if (orig_code if c == "orig" else c))
            )
            target_code = "+".join(resolved_codes)
            chosen = next(
                (o for o in multi_group if o.code.lower() == target_code.lower()),
                None,
            )
            if chosen is None and len(resolved_codes) >= 2:
                available_single = {o.code.lower() for o in non_desc_single}
                matched_codes = tuple(c for c in resolved_codes if c in available_single)
                if len(matched_codes) >= 2:
                    custom_code = "+".join(matched_codes)
                    custom_lbl = format_audio_selection_label(matched_codes, multi_audio=True)
                    chosen = AudioTrackOption(
                        code=custom_code,
                        label=custom_lbl,
                        source="multi",
                        is_multi=True,
                    )
                    self.audio_track_map[custom_lbl] = chosen
                    values.append(custom_lbl)
                    self.audio_lang_combo["values"] = tuple(values)
        elif pref_langs:
            target = pref_langs[0]
            if target == "orig" and orig_group:
                chosen = orig_group[0]
            else:
                chosen = next(
                    (
                        o
                        for o in (orig_group + dub_group)
                        if o.code.lower() == target or o.code.lower().split("-")[0] == target
                    ),
                    None,
                )

        if chosen is None:
            chosen = orig_group[0] if orig_group else non_desc_single[0]
        self.audio_lang_combo.set(chosen.label)

    def _populate_subtitle_combo(self, preview: VideoPreview) -> None:
        manual = [o for o in preview.subtitle_options if o.source == "manual"]
        auto_orig = [o for o in preview.subtitle_options if o.source == "auto_orig"]
        auto_trans = [o for o in preview.subtitle_options if o.source == "auto_trans"]

        new_sub_map: dict[str, SubtitleOption] = {}
        sub_values: list[str] = []

        if manual:
            sub_values.append(SEPARATOR_SUB_MANUAL)
            for opt in manual:
                new_sub_map[opt.label] = opt
                sub_values.append(opt.label)
        if auto_orig:
            sub_values.append(SEPARATOR_SUB_AUTO_ORIG)
            for opt in auto_orig:
                new_sub_map[opt.label] = opt
                sub_values.append(opt.label)
        if auto_trans:
            sub_values.append(SEPARATOR_SUB_AUTO_TRANS)
            for opt in auto_trans:
                new_sub_map[opt.label] = opt
                sub_values.append(opt.label)

        self.subtitle_map = new_sub_map
        if not sub_values:
            self.subtitle_combo["values"] = (NO_SUBTITLE_LABEL,)
            self.subtitle_combo.set(NO_SUBTITLE_LABEL)
            return

        self.subtitle_combo["values"] = sub_values

        # Tercih edilen dili öncelik sırasıyla seç: Manuel -> Orijinal Otomatik -> Otomatik Çeviri
        preferred_codes = [
            c.strip().lower() for c in (self.settings.subtitle_langs or "tr,en").split(",") if c.strip()
        ]
        chosen: SubtitleOption | None = None
        for group in (manual, auto_orig, auto_trans):
            if not group:
                continue
            for pref in preferred_codes:
                for opt in group:
                    if opt.code.lower() == pref or opt.code.lower().split("-")[0] == pref:
                        chosen = opt
                        break
                if chosen is not None:
                    break
            if chosen is not None:
                break
            # Manuel veya orijinal otomatik grupta tercih edilen dil yoksa ilk gerçek dili seç
            if group in (manual, auto_orig):
                chosen = group[0]
                break

        if chosen is None:
            chosen = preview.subtitle_options[0]
        self.subtitle_combo.set(chosen.label)

    # ------------------------------------------------------------------
    # Tablo ve Ayar Yardımcıları
    # ------------------------------------------------------------------
    def _persist_queue(self) -> None:
        try:
            self.queue_store.save_all(self.queue_items)
        except Exception as exc:
            logger.warning("Kuyruk veritabanına kaydedilemedi: %s", exc)

    def _refresh_queue_table(self) -> None:
        self.queue_tree.delete(*self.queue_tree.get_children())
        for item in self.queue_items:
            status_text = item.status.value
            if item.error_message:
                status_text = f"Hata: {item.error_message[:44]}"
            out_fmt = item.effective_output_format
            quality_text = format_quality_with_profile(
                item.mode, item.quality_label, item.profile, out_fmt
            )
            extras_text = format_queue_extras_summary(item)
            self.queue_tree.insert(
                "",
                tk.END,
                iid=item.item_id,
                values=(
                    item.title,
                    out_fmt.value.upper(),
                    quality_text,
                    extras_text,
                    status_text,
                ),
            )

    def _edit_selected_queue_item(self) -> None:
        if self._busy:
            return
        selection = self.queue_tree.selection()
        if not selection:
            return
        target_id = selection[0]
        item = next((it for it in self.queue_items if it.item_id == target_id), None)
        if item is None:
            return
        if QueueItemEditDialog(self.root, item, self.palette).show():
            self._persist_queue()
            self._refresh_queue_table()
            self.queue_tree.selection_set(target_id)
            self._append_log(f"[*] Kuyruk öğesi güncellendi: {item.title}")

    def _move_selected_queue_item(self, delta: int) -> None:
        if self._busy:
            return
        selection = self.queue_tree.selection()
        if not selection:
            return
        target_id = selection[0]
        idx = next((i for i, it in enumerate(self.queue_items) if it.item_id == target_id), None)
        if idx is None:
            return
        new_idx = idx + delta
        if new_idx < 0 or new_idx >= len(self.queue_items):
            return
        self.queue_items[idx], self.queue_items[new_idx] = (
            self.queue_items[new_idx],
            self.queue_items[idx],
        )
        self._persist_queue()
        self._refresh_queue_table()
        self.queue_tree.selection_set(target_id)
        self.queue_tree.see(target_id)

    def _remove_selected_queue_item(self) -> None:
        selected = set(self.queue_tree.selection())
        self.queue_items = [item for item in self.queue_items if item.item_id not in selected]
        self._persist_queue()
        self._refresh_queue_table()

    def _clear_queue(self) -> None:
        self.queue_items.clear()
        self._persist_queue()
        self._refresh_queue_table()

    def _refresh_history_table(self) -> None:
        self.history_tree.delete(*self.history_tree.get_children())
        query = self.history_search_var.get() if hasattr(self, "history_search_var") else ""
        self._history_cache: dict[str, HistoryEntry] = {}
        for entry in self.history_store.list_recent(limit=150, query=query):
            iid = str(entry.entry_id)
            self._history_cache[iid] = entry
            self.history_tree.insert(
                "",
                tk.END,
                iid=iid,
                values=(entry.created_at, entry.title, entry.mode, entry.quality, entry.status),
            )

    def _get_selected_history_entry(self) -> HistoryEntry | None:
        selection = self.history_tree.selection()
        if not selection:
            return None
        return self._history_cache.get(selection[0])

    def _open_selected_history_file(self) -> None:
        entry = self._get_selected_history_entry()
        if entry is None:
            return
        target = Path(entry.output_path)
        if open_file_default(target):
            self._append_log(f"[+] Dosya açıldı: {target}")
            return
        parent = target.parent
        if parent.exists():
            if messagebox.askyesno(
                "Dosya Bulunamadı",
                f"Kayıtlı dosya taşınmış veya silinmiş:\n{target}\n\n"
                "Kayıt klasörünü açmak ister misiniz?",
            ):
                self.open_downloads_folder(parent)
        else:
            messagebox.showwarning("Dosya Bulunamadı", f"Dosya veya klasör bulunamadı:\n{target}")

    def _reveal_selected_history_file(self) -> None:
        entry = self._get_selected_history_entry()
        if entry is None:
            return
        target = Path(entry.output_path)
        if reveal_in_explorer(target):
            self._append_log(f"[+] Klasörde gösterildi: {target}")
            return
        parent = target.parent
        if parent.exists():
            self.open_downloads_folder(parent)
        else:
            messagebox.showwarning("Dosya Bulunamadı", f"Dosya veya klasör bulunamadı:\n{target}")

    def _load_selected_history_url(self) -> None:
        entry = self._get_selected_history_entry()
        if entry:
            self.url_var.set(entry.url)
            self.notebook.select(self.tab_downloader)

    def _clear_history(self) -> None:
        if messagebox.askyesno("Onay", "Tüm indirme geçmişi silinsin mi?"):
            self.history_store.clear_all()
            self._refresh_history_table()

    def _refresh_engine_table(self, statuses: list[EngineStatus] | None = None) -> None:
        self.engine_tree.delete(*self.engine_tree.get_children())
        items = statuses if statuses is not None else self.engine_manager.list_statuses()
        for status in items:
            if not status.exists:
                state_label = "Eksik"
                installed_text = "-"
            elif not status.runnable:
                state_label = "Uyumsuz / Bozuk"
                installed_text = "Çalışmıyor"
            elif status.update_available:
                state_label = "Güncelleme Var"
                installed_text = status.installed_version or "..."
            else:
                state_label = "Hazır"
                installed_text = status.installed_version or "..."
            self.engine_tree.insert(
                "",
                tk.END,
                values=(
                    status.name,
                    state_label,
                    installed_text,
                    status.latest_version or "-",
                    format_bytes(status.size_bytes) if status.exists else "-",
                    str(status.path),
                ),
            )

    def _render_diagnostics(self, checks: list[DiagnosticCheck]) -> None:
        self.diag_tree.delete(*self.diag_tree.get_children())
        for check in checks:
            detail = check.detail
            if check.recommendation:
                detail = f"{detail} — Öneri: {check.recommendation}"
            self.diag_tree.insert(
                "",
                tk.END,
                values=(check.name, "BAŞARILI" if check.ok else "UYARI", detail),
            )

    def _handle_app_update_result(self, info: AppUpdateInfo, *, silent: bool) -> None:
        if info.update_available:
            self.app_update_status_lbl.config(
                text=f"Program Sürümü: v{info.current_version}  ·  Yeni sürüm mevcut: v{info.latest_version}"
            )
            self._append_log(
                f"[*] Yeni program sürümü bulundu: v{info.current_version} → v{info.latest_version}"
            )
            want_update = messagebox.askyesno(
                "Yeni Sürüm Mevcut",
                f"MEB Fatih Ağı Uyumlu YouTube İndirici için yeni bir sürüm yayınlandı!\n\n"
                f"Kurulu Sürüm: v{info.current_version}\n"
                f"Güncel Sürüm: v{info.latest_version}\n\n"
                "Otomatik olarak indirip güncellemek ister misiniz?\n"
                "('Hayır' derseniz yüklü sürümü kullanmaya devam edersiniz.)",
            )
            if want_update:
                self.root.after(100, lambda: self.start_apply_app_update(info))
            else:
                self._append_log("[*] Güncelleme ertelendi; mevcut sürümle devam ediliyor.")
        else:
            self.app_update_status_lbl.config(
                text=f"Program Sürümü: v{info.current_version}  ·  Güncel ✓"
            )
            if not silent:
                self.status_var.set(f"Uygulama güncel (v{info.current_version}).")
                messagebox.showinfo(
                    "Uygulama Güncel",
                    f"Zaten en güncel sürümü kullanıyorsunuz (v{info.current_version}).",
                )

    def _open_release_notes_dialog(self, note: ReleaseNote) -> None:
        ReleaseNotesDialog(self.root, note, self.palette).show()

    def _maybe_show_release_notes(self) -> bool:
        """Geçerli sürüm için yenilik penceresi daha önce gösterilmediyse bir kez açar."""
        if getattr(self, "_closing", False):
            return False
        if not should_show_release_notes(__version__, self.settings.last_seen_release_notes_version):
            return False
        note = get_release_note(__version__)
        if note is None:
            return False
        self.settings.last_seen_release_notes_version = __version__
        try:
            self.settings_store.save(self.settings)
        except Exception as exc:
            logger.warning("Sürüm notu durumu kaydedilemedi: %s", exc)
        self._open_release_notes_dialog(note)
        return True

    def show_current_release_notes(self) -> None:
        """Ayarlar sekmesindeki 'Yenilikler' butonundan geçerli sürüm notlarını açar."""
        note = get_release_note(__version__)
        if note is not None:
            self._open_release_notes_dialog(note)
        else:
            messagebox.showinfo("Yenilikler", f"v{__version__} için kayıtlı sürüm notu bulunamadı.")

    def _apply_downloaded_app_update(
        self,
        info: AppUpdateInfo,
        downloaded_path: Path,
        will_self_replace: bool,
    ) -> None:
        if will_self_replace:
            messagebox.showinfo(
                "Güncelleme Hazır",
                f"v{info.latest_version} başarıyla indirildi ve SHA-256 ile doğrulandı.\n"
                f"Yeni dosya: {info.exe_filename}\n\n"
                "Tamam'a bastığınızda uygulama kapanacak, yeni sürüm adına güncellenecek "
                "ve temiz ortamla otomatik olarak yeniden açılacaktır.",
            )
            self.downloader.close()
            try:
                self.app_updater.launch_windows_self_replace(
                    downloaded_path,
                    new_exe_filename=info.exe_filename,
                )
            except Exception as exc:
                messagebox.showerror(
                    "Güncelleme Başlatılamadı",
                    f"Yeni sürüm indirildi ancak otomatik değiştirici başlatılamadı:\n{exc}\n\n"
                    f"Dosya: {downloaded_path}",
                )
                return
            self.root.destroy()
            return

        self.status_var.set(f"v{info.latest_version} indirildi: {downloaded_path.name}")
        if messagebox.askyesno(
            "Yeni Sürüm İndirildi",
            f"v{info.latest_version} başarıyla indirildi ve doğrulandı:\n{downloaded_path}\n\n"
            "(Uygulama kaynak koddan veya korumalı klasörden çalıştığı için otomatik yerine koyma yapılmadı.)\n"
            "İndirilen dosyayı klasörde göstermek ister misiniz?",
        ):
            reveal_in_explorer(downloaded_path)

    def _save_settings(self) -> None:
        self.settings.meb_ssl_bypass = self.ssl_bypass_var.get()
        self.settings.browser_cookies = self.browser_cookie_var.get()
        self.settings.theme = self.theme_var.get()
        self.settings.clipboard_watch = self.clipboard_watch_var.get()
        self.settings.auto_check_engines = self.auto_check_engines_var.get()
        self.settings.auto_check_app_updates = self.auto_check_app_updates_var.get()
        self.settings.open_folder_prompt = self.open_folder_prompt_var.get()
        self.settings.proxy_url = self.proxy_url_var.get().strip()
        self.settings.rate_limit_kbps = RATE_LIMIT_BY_LABEL.get(self.rate_limit_var.get(), 0)
        self.settings.clip_cut_mode = CLIP_CUT_LABELS.get(
            self.clip_cut_mode_var.get(), ClipCutMode.ACCURATE_H264
        ).value
        self.settings.filename_template = self.template_var.get().strip() or "%(title)s.%(ext)s"
        selected_default_audio_label = self.default_audio_lang_var.get().strip()
        if selected_default_audio_label in DEFAULT_AUDIO_BY_LABEL:
            self.settings.default_audio_lang = DEFAULT_AUDIO_BY_LABEL[selected_default_audio_label]
        elif "[" in selected_default_audio_label and selected_default_audio_label.endswith("]"):
            self.settings.default_audio_lang = (
                selected_default_audio_label.rsplit("[", 1)[-1][:-1].strip().lower()
            )
        else:
            self.settings.default_audio_lang = ""
        chosen_default_fmt = OUTPUT_FORMAT_BY_LABEL.get(
            self.default_output_format_var.get().strip(),
            self._get_selected_output_format(),
        )
        self.settings.default_output_format = chosen_default_fmt.value
        self.settings.default_mode = chosen_default_fmt.download_mode.value
        self.settings.default_profile = (
            VideoProfile.SMARTBOARD_H264.value
            if (chosen_default_fmt.supports_smartboard_h264 and self.smartboard_var.get())
            else VideoProfile.STANDARD.value
        )
        self.settings.download_subtitles = self.subtitles_var.get()
        self.settings.embed_subtitles = self.embed_subs_var.get()
        selected_sub = self.subtitle_map.get(self.subtitle_combo.get().strip())
        if selected_sub is not None and selected_sub.code:
            self.settings.subtitle_langs = selected_sub.code
        self.settings.output_dir = self.output_dir_var.get()

        self.settings_store.save(self.settings)
        self.http_client.ignore_ssl_errors = self.settings.meb_ssl_bypass
        self.http_client.proxy_url = self.settings.proxy_url
        ssl_desc = configure_global_ssl(self.settings.meb_ssl_bypass)
        self._apply_theme()
        self._append_log(f"[✓] Ayarlar kaydedildi. SSL: {ssl_desc}")
        messagebox.showinfo("Kaydedildi", "Uygulama ayarları başarıyla kaydedildi.")

    def _handle_clipboard_text(self, text: str, *, on_queue_tab: bool) -> str | None:
        """
        Panodaki yeni metni inceler; geçerli playlist linkini Kuyruk sekmesine,
        tekil video linkini İndirici sekmesine aktarır.
        """
        classified = classify_clipboard_youtube_url(text)
        if classified is None:
            return None
        kind, valid_url = classified

        if kind == "playlist":
            if on_queue_tab or not self.playlist_url_var.get().strip():
                self.playlist_url_var.set(valid_url)
                self._append_log(f"[*] Panodan YouTube oynatma listesi algılandı: {valid_url}")
                return "playlist"
            return None

        if not on_queue_tab and not self.url_var.get().strip():
            self.url_var.set(valid_url)
            self._append_log(f"[*] Panodan YouTube bağlantısı algılandı: {valid_url}")
            return "video"
        return None

    def _poll_clipboard(self) -> None:
        if self._closing:
            return
        if self.settings.clipboard_watch and not self._busy:
            with contextlib.suppress(tk.TclError):
                text = self.root.clipboard_get().strip()
                if text and text != self._last_clipboard:
                    self._last_clipboard = text
                    on_queue = self.notebook.select() == str(self.tab_queue)
                    self._handle_clipboard_text(text, on_queue_tab=on_queue)
        if not self._closing:
            with contextlib.suppress(tk.TclError):
                self.root.after(1500, self._poll_clipboard)

    def _on_close(self) -> None:
        if self._busy:
            if not messagebox.askyesno(
                "İşlem Devam Ediyor",
                "Aktif bir işlem devam ediyor. İptal edip çıkmak istediğinize emin misiniz?",
            ):
                return
            self._cancel_event.set()
        self._closing = True
        worker = self._active_worker_thread
        if worker is not None and worker.is_alive():
            worker.join(timeout=0.5)
        self.downloader.close()
        self.root.destroy()
