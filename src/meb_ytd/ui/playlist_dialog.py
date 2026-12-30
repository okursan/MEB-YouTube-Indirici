"""Oynatma listesi video seçici (toplu + tekil format/kalite/dublaj/çoklu altyazı/klip) ve kuyruk öğesi düzenleme diyalogları."""

from __future__ import annotations

import tkinter as tk
from tkinter import messagebox, ttk

from meb_ytd.core.format_parser import (
    apply_bulk_playlist_settings,
    format_audio_lang_code,
    format_audio_selection_label,
    format_duration_seconds,
    format_extras_summary,
    format_quality_with_profile,
    format_subtitle_selection_label,
    get_default_audio_track_options,
    get_default_labels,
    get_default_subtitle_options,
    get_output_formats_for_mode,
    normalize_playlist_quality_label,
    parse_audio_lang_spec,
    parse_clip_range,
    parse_index_selection,
    parse_subtitle_lang_spec,
    validate_clip_against_duration,
)
from meb_ytd.domain.exceptions import MebYtdError
from meb_ytd.domain.models import (
    ClipCutMode,
    ClipRange,
    DownloadMode,
    OutputFormat,
    PlaylistItemConfig,
    QueueItem,
    QueueStatus,
    VideoProfile,
)
from meb_ytd.ui.audio_dialog import AudioMultiSelectDialog
from meb_ytd.ui.subtitle_dialog import SubtitleMultiSelectDialog
from meb_ytd.ui.tabs.downloader_tab import (
    CLIP_CUT_BY_VALUE,
    CLIP_CUT_LABELS,
    OUTPUT_FORMAT_BY_LABEL,
)
from meb_ytd.ui.theme import ThemePalette

_SUB_OPTS = get_default_subtitle_options()
_SUB_LABEL_TO_CODE: dict[str, str] = {opt.label: opt.code for opt in _SUB_OPTS}

_AUDIO_OPTS = get_default_audio_track_options()
_AUDIO_LABEL_TO_CODE: dict[str, str] = {opt.label: opt.code for opt in _AUDIO_OPTS}


def _parse_subtitle_choice(
    label: str,
    custom_label_to_code: dict[str, str],
) -> tuple[str, ...]:
    cleaned = label.strip()
    if cleaned in custom_label_to_code:
        return parse_subtitle_lang_spec(custom_label_to_code[cleaned]) or ("tr", "en")
    if cleaned in _SUB_LABEL_TO_CODE:
        return parse_subtitle_lang_spec(_SUB_LABEL_TO_CODE[cleaned]) or ("tr", "en")
    if "[" in cleaned and cleaned.endswith("]"):
        bracket = cleaned.rsplit("[", 1)[-1][:-1].strip()
        return parse_subtitle_lang_spec(bracket) or ("tr", "en")
    return ("tr", "en")


def _parse_audio_choice(
    label: str,
    custom_label_to_code: dict[str, str],
) -> tuple[tuple[str, ...], bool]:
    cleaned = label.strip()
    if cleaned in custom_label_to_code:
        return parse_audio_lang_spec(custom_label_to_code[cleaned])
    if cleaned in _AUDIO_LABEL_TO_CODE:
        return parse_audio_lang_spec(_AUDIO_LABEL_TO_CODE[cleaned])
    if "[" in cleaned and cleaned.endswith("]"):
        bracket = cleaned.rsplit("[", 1)[-1][:-1].strip()
        return parse_audio_lang_spec(bracket)
    return ((), False)


class PlaylistSelectionDialog:
    """
    Oynatma listesi videolarını seçip hem toplu (tümüne/işaretlilere) hem de tek tek
    kalite, H.264 profili, altyazı ve klip aralığı ayarlamayı sağlayan modal pencere.
    """

    def __init__(
        self,
        parent: tk.Misc,
        configs: list[PlaylistItemConfig],
        palette: ThemePalette,
    ) -> None:
        self.parent = parent
        self.configs = configs
        self.palette = palette
        self.result: list[PlaylistItemConfig] | None = None
        self._active_index: int = 0
        self._custom_audio_map: dict[str, str] = {}
        self._custom_sub_map: dict[str, str] = {}

        self.win = tk.Toplevel(parent)
        self.win.title(f"Oynatma Listesi Seçici ve Ayarlar ({len(configs)} Video)")
        self.win.geometry("980x745")
        self.win.minsize(880, 640)
        self.win.configure(bg=palette.bg)
        self.win.transient(parent)  # type: ignore[call-overload]
        self.win.grab_set()
        self.win.protocol("WM_DELETE_WINDOW", self._on_cancel)

        self._build_ui()
        self._refresh_table()
        if self.configs:
            self.tree.selection_set("0")
            self.tree.focus("0")
            self._load_config_into_editor(0)
        self._update_summary()

    def _make_btn(
        self,
        parent: tk.Misc,
        text: str,
        command,
        *,
        bg: str,
        active_bg: str,
        padx: int = 11,
        pady: int = 5,
    ) -> tk.Button:
        return tk.Button(
            parent,
            text=text,
            command=command,
            font=("Segoe UI", 9, "bold"),
            bg=bg,
            fg="#FFFFFF",
            activebackground=active_bg,
            activeforeground="#FFFFFF",
            relief=tk.FLAT,
            cursor="hand2",
            padx=padx,
            pady=pady,
        )

    def _build_ui(self) -> None:
        p = self.palette
        container = ttk.Frame(self.win, padding=12)
        container.pack(fill=tk.BOTH, expand=True)

        # 1) Üst başlık ve hızlı seçim araç çubuğu
        ttk.Label(
            container,
            text="Kuyruğa eklenecek videoları işaretleyin; ayarları tek tek veya toplu uygulayın:",
            style="Heading.TLabel",
        ).pack(anchor=tk.W, pady=(0, 6))

        tools = ttk.Frame(container)
        tools.pack(fill=tk.X, pady=(0, 6))

        ttk.Button(tools, text="Tümünü İşaretle", command=self._select_all).pack(
            side=tk.LEFT, padx=(0, 6)
        )
        ttk.Button(tools, text="Hiçbiri", command=self._select_none).pack(
            side=tk.LEFT, padx=(0, 6)
        )
        ttk.Button(tools, text="Tersine Çevir", command=self._invert_selection).pack(
            side=tk.LEFT, padx=(0, 14)
        )

        ttk.Label(tools, text="Aralık:").pack(side=tk.LEFT, padx=(0, 4))
        self.range_var = tk.StringVar()
        range_entry = ttk.Entry(tools, textvariable=self.range_var, width=16)
        range_entry.pack(side=tk.LEFT, padx=(0, 6))
        range_entry.bind("<Return>", lambda _e: self._apply_range())
        ttk.Button(tools, text="Aralığı İşaretle", command=self._apply_range).pack(side=tk.LEFT)
        ttk.Label(
            tools,
            text="(örn. 1-5, 8  ·  İlk sütuna tıklayarak veya Boşluk ile işareti değiştirin)",
            style="Muted.TLabel",
        ).pack(side=tk.LEFT, padx=(8, 0))

        # 2) Video Listesi Tablosu (Treeview)
        tree_frame = ttk.Frame(container)
        tree_frame.pack(fill=tk.BOTH, expand=True, pady=(0, 8))

        cols = ("sel", "idx", "title", "dur", "quality", "extras")
        self.tree = ttk.Treeview(tree_frame, columns=cols, show="headings", height=12)
        self.tree.heading("sel", text="Seç")
        self.tree.heading("idx", text="#")
        self.tree.heading("title", text="Video Başlığı")
        self.tree.heading("dur", text="Süre")
        self.tree.heading("quality", text="Mod & Kalite / Profil")
        self.tree.heading("extras", text="Ses · Altyazı · Klip")

        self.tree.column("sel", width=44, anchor="center", stretch=False)
        self.tree.column("idx", width=40, anchor="center", stretch=False)
        self.tree.column("title", width=310)
        self.tree.column("dur", width=68, anchor="center", stretch=False)
        self.tree.column("quality", width=205)
        self.tree.column("extras", width=250)

        yscroll = ttk.Scrollbar(tree_frame, orient=tk.VERTICAL, command=self.tree.yview)
        self.tree.configure(yscrollcommand=yscroll.set)
        self.tree.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        yscroll.pack(side=tk.RIGHT, fill=tk.Y)

        self.tree.bind("<<TreeviewSelect>>", self._on_tree_select)
        self.tree.bind("<Button-1>", self._on_tree_click)
        self.tree.bind("<space>", self._on_space_toggle)

        # 3) Ayar Düzenleyici Paneli (Hem Tekil Hem Toplu Uygulama)
        self.editor_box = ttk.LabelFrame(
            container,
            text=" Video Ayarları (Seçili Videoya, İşaretlilere veya Tümüne Uygula) ",
            padding=10,
        )
        self.editor_box.pack(fill=tk.X, pady=(0, 8))

        self.focused_lbl = ttk.Label(
            self.editor_box,
            text="Düzenlenen video: -",
            style="CardHeading.TLabel",
        )
        self.focused_lbl.pack(anchor=tk.W, pady=(0, 6))

        # Satır 1: Mod + Çıktı Formatı + Kalite + Akıllı Tahta
        r1 = ttk.Frame(self.editor_box, style="Card.TFrame")
        r1.pack(fill=tk.X, pady=(0, 6))

        self.mode_var = tk.StringVar(value=DownloadMode.MP4.value)
        ttk.Radiobutton(
            r1,
            text="Video",
            variable=self.mode_var,
            value=DownloadMode.MP4.value,
            command=self._on_editor_mode_changed,
        ).pack(side=tk.LEFT, padx=(0, 8))
        ttk.Radiobutton(
            r1,
            text="Ses",
            variable=self.mode_var,
            value=DownloadMode.MP3.value,
            command=self._on_editor_mode_changed,
        ).pack(side=tk.LEFT, padx=(0, 12))

        ttk.Label(r1, text="Format:", style="Card.TLabel").pack(side=tk.LEFT, padx=(0, 4))
        self.out_format_var = tk.StringVar(value=OutputFormat.MP4.display_label)
        self.out_format_combo = ttk.Combobox(
            r1, textvariable=self.out_format_var, state="readonly", width=26
        )
        self.out_format_combo.pack(side=tk.LEFT, padx=(0, 10))
        self.out_format_combo.bind("<<ComboboxSelected>>", self._on_editor_format_changed)

        ttk.Label(r1, text="Kalite:", style="Card.TLabel").pack(side=tk.LEFT, padx=(0, 4))
        self.quality_var = tk.StringVar()
        self.quality_combo = ttk.Combobox(
            r1, textvariable=self.quality_var, state="readonly", width=24
        )
        self.quality_combo.pack(side=tk.LEFT, padx=(0, 10))

        self.smartboard_var = tk.BooleanVar(value=False)
        self.smartboard_check = ttk.Checkbutton(
            r1,
            text="Akıllı Tahta (H.264)",
            variable=self.smartboard_var,
        )
        self.smartboard_check.pack(side=tk.LEFT)

        # Satır 1b: Ses / Dublaj Dili (Tekli veya Çoklu MP4)
        r_audio = ttk.Frame(self.editor_box, style="Card.TFrame")
        r_audio.pack(fill=tk.X, pady=(0, 6))

        ttk.Label(r_audio, text="Ses / Dublaj:", style="Card.TLabel").pack(
            side=tk.LEFT, padx=(0, 6)
        )
        self.audio_var = tk.StringVar(value=_AUDIO_OPTS[0].label)
        self.audio_combo = ttk.Combobox(
            r_audio,
            textvariable=self.audio_var,
            state="readonly",
            width=46,
            values=tuple(opt.label for opt in _AUDIO_OPTS),
        )
        self.audio_combo.pack(side=tk.LEFT, fill=tk.X, expand=True, padx=(0, 8))
        self.audio_combo.bind("<<ComboboxSelected>>", self._on_audio_combo_changed)

        self.btn_multi_audio = self._make_btn(
            r_audio,
            "Çoklu Seç...",
            self._open_multi_audio_picker,
            bg=p.fg_muted,
            active_bg=p.fg,
            padx=9,
            pady=2,
        )
        self.btn_multi_audio.pack(side=tk.RIGHT)

        # Satır 2: Altyazı (Varsa İndir + Çoklu Dil + Videoya Göm)
        r2 = ttk.Frame(self.editor_box, style="Card.TFrame")
        r2.pack(fill=tk.X, pady=(0, 6))

        self.subs_var = tk.BooleanVar(value=False)
        self.embed_subs_var = tk.BooleanVar(value=False)
        ttk.Checkbutton(
            r2,
            text="Varsa Altyazı İndir",
            variable=self.subs_var,
            command=self._sync_editor_states,
        ).pack(side=tk.LEFT, padx=(0, 10))

        ttk.Label(r2, text="Dil:", style="Card.TLabel").pack(side=tk.LEFT, padx=(0, 6))
        self.sub_lang_var = tk.StringVar(value=_SUB_OPTS[0].label)
        self.sub_lang_combo = ttk.Combobox(
            r2,
            textvariable=self.sub_lang_var,
            state="readonly",
            width=36,
            values=tuple(opt.label for opt in _SUB_OPTS),
        )
        self.sub_lang_combo.pack(side=tk.LEFT, fill=tk.X, expand=True, padx=(0, 8))

        self.btn_multi_sub = self._make_btn(
            r2,
            "Çoklu Seç...",
            self._open_multi_sub_picker,
            bg=p.fg_muted,
            active_bg=p.fg,
            padx=9,
            pady=2,
        )
        self.btn_multi_sub.pack(side=tk.LEFT, padx=(0, 10))

        self.embed_subs_check = ttk.Checkbutton(
            r2, text="Videoya Göm (MP4/MKV)", variable=self.embed_subs_var
        )
        self.embed_subs_check.pack(side=tk.RIGHT)

        # Satır 3: Klip Kesme (Belirli Dakikalar Arası)
        r3 = ttk.Frame(self.editor_box, style="Card.TFrame")
        r3.pack(fill=tk.X, pady=(0, 8))

        ttk.Label(r3, text="Klip Kes (Opsiyonel):", style="Card.TLabel").pack(
            side=tk.LEFT, padx=(0, 6)
        )
        self.clip_start_var = tk.StringVar()
        self.clip_end_var = tk.StringVar()
        ttk.Entry(r3, textvariable=self.clip_start_var, width=9).pack(side=tk.LEFT)
        ttk.Label(r3, text="-", style="Card.TLabel").pack(side=tk.LEFT, padx=4)
        ttk.Entry(r3, textvariable=self.clip_end_var, width=9).pack(side=tk.LEFT)
        ttk.Label(r3, text="(01:00 - 03:30)", style="CardMuted.TLabel").pack(
            side=tk.LEFT, padx=(6, 14)
        )

        ttk.Label(r3, text="Kesim Modu:", style="Card.TLabel").pack(side=tk.LEFT, padx=(0, 6))
        self.clip_cut_var = tk.StringVar(value="Kare-Hassas (H.264)")
        ttk.Combobox(
            r3,
            textvariable=self.clip_cut_var,
            state="readonly",
            width=20,
            values=tuple(CLIP_CUT_LABELS.keys()),
        ).pack(side=tk.LEFT, padx=(0, 10))

        ttk.Button(r3, text="Klip Temizle", command=self._clear_clip_fields).pack(side=tk.LEFT)

        # Satır 4: Uygulama Butonları
        r4 = ttk.Frame(self.editor_box, style="Card.TFrame")
        r4.pack(fill=tk.X)

        self._make_btn(
            r4,
            "Seçili Videoya Uygula",
            self._apply_to_focused,
            bg=p.accent,
            active_bg=p.accent_hover,
        ).pack(side=tk.LEFT, padx=(0, 8))

        self._make_btn(
            r4,
            "İşaretlilere Uygula (☑)",
            lambda: self._apply_bulk(only_selected=True),
            bg=p.warning,
            active_bg=p.warning_hover,
        ).pack(side=tk.LEFT, padx=(0, 8))

        self._make_btn(
            r4,
            "Tüm Listeye Uygula",
            lambda: self._apply_bulk(only_selected=False),
            bg=p.success,
            active_bg=p.success_hover,
        ).pack(side=tk.LEFT, padx=(0, 12))

        self.apply_feedback_var = tk.StringVar(value="")
        ttk.Label(r4, textvariable=self.apply_feedback_var, style="CardMuted.TLabel").pack(
            side=tk.LEFT, fill=tk.X, expand=True
        )

        # 4) Alt Özet ve Onay Butonları
        footer = ttk.Frame(container)
        footer.pack(fill=tk.X)

        self.summary_var = tk.StringVar()
        ttk.Label(footer, textvariable=self.summary_var, style="Muted.TLabel").pack(side=tk.LEFT)

        self._make_btn(
            footer,
            "İptal",
            self._on_cancel,
            bg=p.fg_muted,
            active_bg=p.fg,
            padx=14,
            pady=6,
        ).pack(side=tk.RIGHT)

        self._make_btn(
            footer,
            "Seçilenleri Kuyruğa Ekle",
            self._on_confirm,
            bg=p.success,
            active_bg=p.success_hover,
            padx=16,
            pady=6,
        ).pack(side=tk.RIGHT, padx=(0, 8))

    def _selected_out_format(self) -> OutputFormat:
        mode = DownloadMode(self.mode_var.get())
        fmt = OUTPUT_FORMAT_BY_LABEL.get(self.out_format_var.get())
        if fmt is not None and fmt.download_mode == mode:
            return fmt
        return OutputFormat.MP3 if mode == DownloadMode.MP3 else OutputFormat.MP4

    def _sync_editor_format_choices(self, target_fmt: OutputFormat | None = None) -> None:
        mode = DownloadMode(self.mode_var.get())
        fmts = get_output_formats_for_mode(mode)
        self.out_format_combo["values"] = tuple(f.display_label for f in fmts)
        chosen = (
            target_fmt
            if (target_fmt is not None and target_fmt in fmts)
            else fmts[0]
        )
        self.out_format_var.set(chosen.display_label)
        labels = get_default_labels(mode, chosen)
        self.quality_combo["values"] = labels
        normalized = normalize_playlist_quality_label(mode, self.quality_var.get(), chosen)
        self.quality_var.set(normalized if normalized in labels else labels[0])

    def _on_editor_mode_changed(self) -> None:
        self._sync_editor_format_choices()
        self._sync_editor_states()

    def _on_editor_format_changed(self, _event=None) -> None:
        chosen = self._selected_out_format()
        labels = get_default_labels(chosen.download_mode, chosen)
        self.quality_combo["values"] = labels
        normalized = normalize_playlist_quality_label(
            chosen.download_mode, self.quality_var.get(), chosen
        )
        self.quality_var.set(normalized if normalized in labels else labels[0])
        self._sync_editor_states()

    def _sync_editor_states(self) -> None:
        out_fmt = self._selected_out_format()
        is_video = out_fmt.is_video
        self.smartboard_check.config(
            state=tk.NORMAL if out_fmt.supports_smartboard_h264 else tk.DISABLED
        )
        if not out_fmt.supports_smartboard_h264:
            self.smartboard_var.set(False)
        can_embed = out_fmt.supports_subtitle_embed and self.subs_var.get()
        self.embed_subs_check.config(state=tk.NORMAL if can_embed else tk.DISABLED)
        p = self.palette
        self.btn_multi_audio.config(
            state=tk.NORMAL if is_video else tk.DISABLED,
            bg=p.fg_muted if is_video else p.disabled_bg,
        )
        if not is_video:
            langs, is_multi = _parse_audio_choice(self.audio_var.get(), self._custom_audio_map)
            if is_multi and langs:
                self._set_audio_combo_for((langs[0],), multi_audio=False)

    def _set_sub_combo_for(self, langs: tuple[str, ...]) -> None:
        cleaned = tuple(dict.fromkeys(c.strip() for c in langs if c.strip()))
        code = ",".join(cleaned) if cleaned else "tr,en"
        label = format_subtitle_selection_label(cleaned or ("tr", "en"))
        if label not in _SUB_LABEL_TO_CODE:
            self._custom_sub_map[label] = code
        values = list(opt.label for opt in _SUB_OPTS)
        for custom_lbl in self._custom_sub_map:
            if custom_lbl not in values:
                values.append(custom_lbl)
        self.sub_lang_combo["values"] = tuple(values)
        self.sub_lang_var.set(label)

    def _open_multi_sub_picker(self) -> None:
        initial = _parse_subtitle_choice(self.sub_lang_var.get(), self._custom_sub_map)
        chosen = SubtitleMultiSelectDialog(self.win, _SUB_OPTS, initial, self.palette).show()
        if not chosen:
            return
        self.subs_var.set(True)
        self._set_sub_combo_for(chosen)
        self._sync_editor_states()

    def _set_audio_combo_for(
        self,
        audio_langs: tuple[str, ...],
        *,
        multi_audio: bool,
    ) -> None:
        code = format_audio_lang_code(audio_langs, multi_audio=multi_audio)
        label = format_audio_selection_label(audio_langs, multi_audio=multi_audio)
        if label not in _AUDIO_LABEL_TO_CODE:
            self._custom_audio_map[label] = code
        values = list(opt.label for opt in _AUDIO_OPTS)
        for custom_lbl in self._custom_audio_map:
            if custom_lbl not in values:
                values.append(custom_lbl)
        self.audio_combo["values"] = tuple(values)
        self.audio_var.set(label)

    def _on_audio_combo_changed(self, _event=None) -> None:
        langs, is_multi = _parse_audio_choice(self.audio_var.get(), self._custom_audio_map)
        if is_multi and len(langs) >= 2 and self.mode_var.get() != DownloadMode.MP4.value:
            self.mode_var.set(DownloadMode.MP4.value)
            self._on_editor_mode_changed()

    def _open_multi_audio_picker(self) -> None:
        langs, _is_multi = _parse_audio_choice(self.audio_var.get(), self._custom_audio_map)
        chosen = AudioMultiSelectDialog(self.win, _AUDIO_OPTS, langs, self.palette).show()
        if not chosen:
            return
        is_multi = len(chosen) >= 2
        if is_multi and self.mode_var.get() != DownloadMode.MP4.value:
            self.mode_var.set(DownloadMode.MP4.value)
            self._on_editor_mode_changed()
        self._set_audio_combo_for(chosen, multi_audio=is_multi)

    def _clear_clip_fields(self) -> None:
        self.clip_start_var.set("")
        self.clip_end_var.set("")

    def _load_config_into_editor(self, idx: int) -> None:
        if idx < 0 or idx >= len(self.configs):
            return
        self._active_index = idx
        cfg = self.configs[idx]
        dur_txt = format_duration_seconds(cfg.entry.duration_seconds)
        dur_part = f"  [{dur_txt}]" if cfg.entry.duration_seconds is not None else ""
        self.focused_lbl.config(text=f"Düzenlenen video: #{idx + 1:02d} {cfg.entry.title[:78]}{dur_part}")

        out_fmt = cfg.effective_output_format
        self.mode_var.set(out_fmt.download_mode.value)
        self._sync_editor_format_choices(out_fmt)
        labels = get_default_labels(out_fmt.download_mode, out_fmt)
        self.quality_var.set(
            cfg.quality_label if cfg.quality_label in labels else labels[0]
        )
        self.smartboard_var.set(
            out_fmt.supports_smartboard_h264 and cfg.profile == VideoProfile.SMARTBOARD_H264
        )
        self._set_audio_combo_for(cfg.audio_langs, multi_audio=cfg.multi_audio)

        self.subs_var.set(cfg.download_subtitles)
        self._set_sub_combo_for(cfg.subtitle_langs)
        self.embed_subs_var.set(cfg.embed_subtitles)

        if cfg.clip_range is not None:
            self.clip_start_var.set(format_duration_seconds(cfg.clip_range.start_seconds))
            self.clip_end_var.set(format_duration_seconds(cfg.clip_range.end_seconds))
        else:
            self.clip_start_var.set("")
            self.clip_end_var.set("")
        self.clip_cut_var.set(
            CLIP_CUT_BY_VALUE.get(cfg.clip_cut_mode.value, "Kare-Hassas (H.264)")
        )
        self._sync_editor_states()

    def _read_editor_values(
        self,
    ) -> tuple[
        DownloadMode,
        OutputFormat,
        str,
        VideoProfile,
        tuple[str, ...],
        bool,
        bool,
        bool,
        tuple[str, ...],
        ClipRange | None,
        ClipCutMode,
    ] | None:
        try:
            clip_range = parse_clip_range(self.clip_start_var.get(), self.clip_end_var.get())
        except MebYtdError as exc:
            messagebox.showwarning("Geçersiz Klip Aralığı", str(exc), parent=self.win)
            return None

        out_fmt = self._selected_out_format()
        mode = out_fmt.download_mode
        quality = normalize_playlist_quality_label(mode, self.quality_var.get(), out_fmt)
        profile = (
            VideoProfile.SMARTBOARD_H264
            if (out_fmt.supports_smartboard_h264 and self.smartboard_var.get())
            else VideoProfile.STANDARD
        )
        audio_langs, multi_audio = _parse_audio_choice(
            self.audio_var.get(), self._custom_audio_map
        )
        if not out_fmt.supports_multi_audio and multi_audio:
            audio_langs = (audio_langs[0],) if audio_langs else ()
            multi_audio = False
        dl_subs = self.subs_var.get()
        langs = _parse_subtitle_choice(self.sub_lang_var.get(), self._custom_sub_map) if dl_subs else ()
        embed_subs = dl_subs and self.embed_subs_var.get() and out_fmt.supports_subtitle_embed
        cut_mode = CLIP_CUT_LABELS.get(self.clip_cut_var.get(), ClipCutMode.ACCURATE_H264)
        return (
            mode,
            out_fmt,
            quality,
            profile,
            audio_langs,
            multi_audio,
            dl_subs,
            embed_subs,
            langs,
            clip_range,
            cut_mode,
        )

    def _apply_to_focused(self) -> None:
        if self._active_index < 0 or self._active_index >= len(self.configs):
            return
        values = self._read_editor_values()
        if values is None:
            return
        (
            mode,
            out_fmt,
            quality,
            profile,
            audio_langs,
            multi_audio,
            dl_subs,
            embed_subs,
            langs,
            clip_range,
            cut_mode,
        ) = values
        cfg = self.configs[self._active_index]

        if clip_range is not None:
            status, adjusted = validate_clip_against_duration(
                clip_range, cfg.entry.duration_seconds
            )
            dur_txt = format_duration_seconds(cfg.entry.duration_seconds)
            if status == "out_of_range":
                messagebox.showwarning(
                    "Geçersiz Klip Aralığı",
                    f"Klip başlangıcı bu videonun toplam süresini ({dur_txt}) aşıyor.",
                    parent=self.win,
                )
                return
            if status == "clamp_end":
                clip_range = adjusted

        cfg.mode = mode
        cfg.output_format = out_fmt
        cfg.quality_label = quality
        cfg.profile = profile
        cfg.audio_langs = audio_langs
        cfg.multi_audio = multi_audio
        cfg.download_subtitles = dl_subs
        cfg.embed_subtitles = embed_subs
        cfg.subtitle_langs = langs
        cfg.include_auto_subtitles = dl_subs
        cfg.clip_range = clip_range
        cfg.clip_cut_mode = cut_mode

        self._update_tree_row(self._active_index)
        self._load_config_into_editor(self._active_index)
        self.apply_feedback_var.set(f"#{self._active_index + 1} numaralı video güncellendi.")

    def _apply_bulk(self, *, only_selected: bool) -> None:
        values = self._read_editor_values()
        if values is None:
            return
        (
            mode,
            out_fmt,
            quality,
            profile,
            audio_langs,
            multi_audio,
            dl_subs,
            embed_subs,
            langs,
            clip_range,
            cut_mode,
        ) = values

        updated, clamped, skipped_clip = apply_bulk_playlist_settings(
            self.configs,
            only_selected=only_selected,
            mode=mode,
            output_format=out_fmt,
            quality_label=quality,
            profile=profile,
            audio_langs=audio_langs,
            multi_audio=multi_audio,
            download_subtitles=dl_subs,
            embed_subtitles=embed_subs,
            subtitle_langs=langs,
            include_auto_subtitles=dl_subs,
            clip_range=clip_range,
            clip_cut_mode=cut_mode,
        )
        if updated == 0:
            messagebox.showinfo(
                "İşaretli Video Yok",
                "Uygulanacak işaretli (☑) video bulunmuyor.",
                parent=self.win,
            )
            return

        self._refresh_table()
        if 0 <= self._active_index < len(self.configs):
            self.tree.selection_set(str(self._active_index))
            self._load_config_into_editor(self._active_index)

        notes = [f"{updated} videoya uygulandı"]
        if clamped:
            notes.append(f"{clamped} kısa videoda klip bitişi uyarlandı")
        if skipped_clip:
            notes.append(f"{skipped_clip} kısa videoda klip atlandı")
        self.apply_feedback_var.set(" · ".join(notes))

    def _row_values(self, idx: int, cfg: PlaylistItemConfig) -> tuple[str, str, str, str, str, str]:
        dur = (
            format_duration_seconds(cfg.entry.duration_seconds)
            if cfg.entry.duration_seconds is not None
            else "-"
        )
        quality_txt = format_quality_with_profile(
            cfg.mode, cfg.quality_label, cfg.profile, cfg.effective_output_format
        )
        extras_txt = format_extras_summary(
            download_subtitles=cfg.download_subtitles,
            embed_subtitles=cfg.embed_subtitles,
            subtitle_langs=cfg.subtitle_langs,
            clip_range=cfg.clip_range,
            clip_cut_mode=cfg.clip_cut_mode,
            audio_langs=cfg.audio_langs,
            multi_audio=cfg.multi_audio,
        )
        return (
            "☑" if cfg.selected else "☐",
            f"{idx + 1:02d}",
            cfg.entry.title,
            dur,
            quality_txt,
            extras_txt,
        )

    def _refresh_table(self) -> None:
        self.tree.delete(*self.tree.get_children())
        for idx, cfg in enumerate(self.configs):
            self.tree.insert("", tk.END, iid=str(idx), values=self._row_values(idx, cfg))

    def _update_tree_row(self, idx: int) -> None:
        if 0 <= idx < len(self.configs):
            self.tree.item(str(idx), values=self._row_values(idx, self.configs[idx]))

    def _on_tree_select(self, _event: tk.Event) -> None:
        sel = self.tree.selection()
        if not sel:
            return
        with_idx = int(sel[0])
        self._load_config_into_editor(with_idx)

    def _on_tree_click(self, event: tk.Event) -> None:
        region = self.tree.identify("region", event.x, event.y)
        col = self.tree.identify_column(event.x)
        row_id = self.tree.identify_row(event.y)
        if region == "cell" and col == "#1" and row_id:
            idx = int(row_id)
            self.configs[idx].selected = not self.configs[idx].selected
            self._update_tree_row(idx)
            self._update_summary()

    def _on_space_toggle(self, _event: tk.Event) -> None:
        for row_id in self.tree.selection():
            idx = int(row_id)
            self.configs[idx].selected = not self.configs[idx].selected
            self._update_tree_row(idx)
        self._update_summary()

    def _select_all(self) -> None:
        for idx, cfg in enumerate(self.configs):
            cfg.selected = True
            self._update_tree_row(idx)
        self._update_summary()

    def _select_none(self) -> None:
        for idx, cfg in enumerate(self.configs):
            cfg.selected = False
            self._update_tree_row(idx)
        self._update_summary()

    def _invert_selection(self) -> None:
        for idx, cfg in enumerate(self.configs):
            cfg.selected = not cfg.selected
            self._update_tree_row(idx)
        self._update_summary()

    def _apply_range(self) -> None:
        try:
            indices = parse_index_selection(self.range_var.get(), len(self.configs))
        except ValueError as exc:
            messagebox.showwarning("Geçersiz Aralık", str(exc), parent=self.win)
            return
        for idx, cfg in enumerate(self.configs):
            cfg.selected = (idx + 1) in indices
            self._update_tree_row(idx)
        self._update_summary()

    def _update_summary(self) -> None:
        chosen = [c for c in self.configs if c.selected]
        known_durations = [
            c.entry.duration_seconds for c in chosen if c.entry.duration_seconds is not None
        ]
        if known_durations:
            total_text = format_duration_seconds(sum(known_durations))
            self.summary_var.set(
                f"İşaretli: {len(chosen)}/{len(self.configs)} video  ·  Toplam süre: {total_text}"
            )
        else:
            self.summary_var.set(f"İşaretli: {len(chosen)}/{len(self.configs)} video")

    def _on_confirm(self) -> None:
        chosen = [c for c in self.configs if c.selected]
        if not chosen:
            messagebox.showwarning(
                "Seçim Boş", "Lütfen en az bir video işaretleyin veya İptal'e basın.", parent=self.win
            )
            return
        self.result = chosen
        self.win.destroy()

    def _on_cancel(self) -> None:
        self.result = None
        self.win.destroy()

    def show(self) -> list[PlaylistItemConfig] | None:
        self.win.wait_window()
        return self.result


class QueueItemEditDialog:
    """Kuyruğa eklenmiş tek bir öğenin mod, kalite, profil, altyazı ve klip ayarlarını düzenler."""

    def __init__(self, parent: tk.Misc, item: QueueItem, palette: ThemePalette) -> None:
        self.item = item
        self.palette = palette
        self.saved = False
        self._custom_audio_map: dict[str, str] = {}
        self._custom_sub_map: dict[str, str] = {}

        self.win = tk.Toplevel(parent)
        self.win.title("Kuyruk Öğesini Düzenle")
        self.win.geometry("690x395")
        self.win.resizable(False, False)
        self.win.configure(bg=palette.bg)
        self.win.transient(parent)  # type: ignore[call-overload]
        self.win.grab_set()
        self.win.protocol("WM_DELETE_WINDOW", self.win.destroy)

        self._build_ui()

    def _build_ui(self) -> None:
        p = self.palette
        frame = ttk.Frame(self.win, padding=14)
        frame.pack(fill=tk.BOTH, expand=True)

        ttk.Label(
            frame,
            text=f"Video: {self.item.title[:75]}",
            style="Heading.TLabel",
        ).pack(anchor=tk.W, pady=(0, 10))

        # Mod + Format + Kalite + H.264
        out_fmt = self.item.effective_output_format
        r1 = ttk.Frame(frame)
        r1.pack(fill=tk.X, pady=(0, 8))
        self.mode_var = tk.StringVar(value=out_fmt.download_mode.value)
        ttk.Radiobutton(
            r1, text="Video", variable=self.mode_var, value=DownloadMode.MP4.value, command=self._on_mode
        ).pack(side=tk.LEFT, padx=(0, 8))
        ttk.Radiobutton(
            r1, text="Ses", variable=self.mode_var, value=DownloadMode.MP3.value, command=self._on_mode
        ).pack(side=tk.LEFT, padx=(0, 12))

        fmts = get_output_formats_for_mode(out_fmt.download_mode)
        self.out_format_var = tk.StringVar(value=out_fmt.display_label)
        self.out_format_combo = ttk.Combobox(
            r1,
            textvariable=self.out_format_var,
            state="readonly",
            width=26,
            values=tuple(f.display_label for f in fmts),
        )
        self.out_format_combo.pack(side=tk.LEFT, padx=(0, 10))
        self.out_format_combo.bind("<<ComboboxSelected>>", self._on_format_changed)

        labels = get_default_labels(out_fmt.download_mode, out_fmt)
        clean_q = normalize_playlist_quality_label(
            out_fmt.download_mode, self.item.quality_label, out_fmt
        )
        self.quality_var = tk.StringVar(value=clean_q if clean_q in labels else labels[0])
        self.quality_combo = ttk.Combobox(
            r1, textvariable=self.quality_var, state="readonly", width=24, values=labels
        )
        self.quality_combo.pack(side=tk.LEFT, fill=tk.X, expand=True)

        r1b = ttk.Frame(frame)
        r1b.pack(fill=tk.X, pady=(0, 8))
        self.smartboard_var = tk.BooleanVar(
            value=(out_fmt.supports_smartboard_h264 and self.item.profile == VideoProfile.SMARTBOARD_H264)
        )
        self.smartboard_check = ttk.Checkbutton(
            r1b, text="Akıllı Tahta / PowerPoint Uyumlu (H.264 + AAC)", variable=self.smartboard_var
        )
        self.smartboard_check.pack(side=tk.LEFT)

        # Ses / Dublaj Dili
        r_audio = ttk.Frame(frame)
        r_audio.pack(fill=tk.X, pady=(0, 8))
        ttk.Label(r_audio, text="Ses / Dublaj:").pack(side=tk.LEFT, padx=(0, 6))
        self.audio_var = tk.StringVar()
        self.audio_combo = ttk.Combobox(
            r_audio,
            textvariable=self.audio_var,
            state="readonly",
            width=36,
            values=tuple(opt.label for opt in _AUDIO_OPTS),
        )
        self.audio_combo.pack(side=tk.LEFT, fill=tk.X, expand=True, padx=(0, 8))
        self.audio_combo.bind("<<ComboboxSelected>>", self._on_audio_changed)
        self.btn_multi_audio = tk.Button(
            r_audio,
            text="Çoklu Seç...",
            command=self._open_multi_audio_picker,
            font=("Segoe UI", 9, "bold"),
            bg=p.fg_muted,
            fg="#FFFFFF",
            activebackground=p.fg,
            activeforeground="#FFFFFF",
            relief=tk.FLAT,
            cursor="hand2",
            padx=9,
            pady=2,
        )
        self.btn_multi_audio.pack(side=tk.RIGHT)
        self._set_audio_combo_for(self.item.audio_langs, multi_audio=self.item.multi_audio)

        # Altyazı (Tekli / Çoklu)
        r2 = ttk.Frame(frame)
        r2.pack(fill=tk.X, pady=(0, 8))
        self.subs_var = tk.BooleanVar(value=self.item.download_subtitles)
        self.embed_subs_var = tk.BooleanVar(value=self.item.embed_subtitles)
        ttk.Checkbutton(
            r2, text="Varsa Altyazı İndir", variable=self.subs_var, command=self._sync_states
        ).pack(side=tk.LEFT, padx=(0, 8))
        self.sub_lang_var = tk.StringVar()
        self.sub_lang_combo = ttk.Combobox(
            r2,
            textvariable=self.sub_lang_var,
            state="readonly",
            width=26,
            values=tuple(opt.label for opt in _SUB_OPTS),
        )
        self.sub_lang_combo.pack(side=tk.LEFT, fill=tk.X, expand=True, padx=(0, 6))
        tk.Button(
            r2,
            text="Çoklu Seç...",
            command=self._open_multi_sub_picker,
            font=("Segoe UI", 9, "bold"),
            bg=p.fg_muted,
            fg="#FFFFFF",
            activebackground=p.fg,
            activeforeground="#FFFFFF",
            relief=tk.FLAT,
            cursor="hand2",
            padx=8,
            pady=2,
        ).pack(side=tk.LEFT, padx=(0, 8))
        self.embed_check = ttk.Checkbutton(r2, text="Videoya Göm", variable=self.embed_subs_var)
        self.embed_check.pack(side=tk.RIGHT)
        self._set_sub_combo_for(self.item.subtitle_langs)

        # Klip
        r3 = ttk.Frame(frame)
        r3.pack(fill=tk.X, pady=(0, 14))
        ttk.Label(r3, text="Klip Aralığı:").pack(side=tk.LEFT, padx=(0, 6))
        self.clip_start_var = tk.StringVar(
            value=format_duration_seconds(self.item.clip_range.start_seconds)
            if self.item.clip_range
            else ""
        )
        self.clip_end_var = tk.StringVar(
            value=format_duration_seconds(self.item.clip_range.end_seconds)
            if self.item.clip_range
            else ""
        )
        ttk.Entry(r3, textvariable=self.clip_start_var, width=9).pack(side=tk.LEFT)
        ttk.Label(r3, text="-").pack(side=tk.LEFT, padx=4)
        ttk.Entry(r3, textvariable=self.clip_end_var, width=9).pack(side=tk.LEFT, padx=(0, 12))
        self.clip_cut_var = tk.StringVar(
            value=CLIP_CUT_BY_VALUE.get(self.item.clip_cut_mode.value, "Kare-Hassas (H.264)")
        )
        ttk.Combobox(
            r3,
            textvariable=self.clip_cut_var,
            state="readonly",
            width=20,
            values=tuple(CLIP_CUT_LABELS.keys()),
        ).pack(side=tk.LEFT, padx=(0, 8))
        ttk.Button(r3, text="Temizle", command=self._clear_clip).pack(side=tk.LEFT)

        # Kaydet / İptal
        btns = ttk.Frame(frame)
        btns.pack(fill=tk.X, side=tk.BOTTOM)
        tk.Button(
            btns,
            text="İptal",
            command=self.win.destroy,
            font=("Segoe UI", 9, "bold"),
            bg=p.fg_muted,
            fg="#FFFFFF",
            activebackground=p.fg,
            activeforeground="#FFFFFF",
            relief=tk.FLAT,
            cursor="hand2",
            padx=14,
            pady=6,
        ).pack(side=tk.RIGHT)
        tk.Button(
            btns,
            text="Kaydet",
            command=self._on_save,
            font=("Segoe UI", 9, "bold"),
            bg=p.success,
            fg="#FFFFFF",
            activebackground=p.success_hover,
            activeforeground="#FFFFFF",
            relief=tk.FLAT,
            cursor="hand2",
            padx=16,
            pady=6,
        ).pack(side=tk.RIGHT, padx=(0, 8))

        self._sync_states()

    def _clear_clip(self) -> None:
        self.clip_start_var.set("")
        self.clip_end_var.set("")

    def _selected_out_format(self) -> OutputFormat:
        mode = DownloadMode(self.mode_var.get())
        fmt = OUTPUT_FORMAT_BY_LABEL.get(self.out_format_var.get())
        if fmt is not None and fmt.download_mode == mode:
            return fmt
        return OutputFormat.MP3 if mode == DownloadMode.MP3 else OutputFormat.MP4

    def _on_mode(self) -> None:
        mode = DownloadMode(self.mode_var.get())
        fmts = get_output_formats_for_mode(mode)
        self.out_format_combo["values"] = tuple(f.display_label for f in fmts)
        self.out_format_var.set(fmts[0].display_label)
        labels = get_default_labels(mode, fmts[0])
        self.quality_combo["values"] = labels
        self.quality_var.set(labels[0])
        self._sync_states()

    def _on_format_changed(self, _event=None) -> None:
        out_fmt = self._selected_out_format()
        labels = get_default_labels(out_fmt.download_mode, out_fmt)
        self.quality_combo["values"] = labels
        self.quality_var.set(labels[0])
        self._sync_states()

    def _set_sub_combo_for(self, langs: tuple[str, ...]) -> None:
        cleaned = tuple(dict.fromkeys(c.strip() for c in langs if c.strip()))
        code = ",".join(cleaned) if cleaned else "tr,en"
        label = format_subtitle_selection_label(cleaned or ("tr", "en"))
        if label not in _SUB_LABEL_TO_CODE:
            self._custom_sub_map[label] = code
        values = list(opt.label for opt in _SUB_OPTS)
        for custom_lbl in self._custom_sub_map:
            if custom_lbl not in values:
                values.append(custom_lbl)
        self.sub_lang_combo["values"] = tuple(values)
        self.sub_lang_var.set(label)

    def _open_multi_sub_picker(self) -> None:
        initial = _parse_subtitle_choice(self.sub_lang_var.get(), self._custom_sub_map)
        chosen = SubtitleMultiSelectDialog(self.win, _SUB_OPTS, initial, self.palette).show()
        if not chosen:
            return
        self.subs_var.set(True)
        self._set_sub_combo_for(chosen)
        self._sync_states()

    def _set_audio_combo_for(
        self,
        audio_langs: tuple[str, ...],
        *,
        multi_audio: bool,
    ) -> None:
        code = format_audio_lang_code(audio_langs, multi_audio=multi_audio)
        label = format_audio_selection_label(audio_langs, multi_audio=multi_audio)
        if label not in _AUDIO_LABEL_TO_CODE:
            self._custom_audio_map[label] = code
        values = list(opt.label for opt in _AUDIO_OPTS)
        for custom_lbl in self._custom_audio_map:
            if custom_lbl not in values:
                values.append(custom_lbl)
        self.audio_combo["values"] = tuple(values)
        self.audio_var.set(label)

    def _on_audio_changed(self, _event=None) -> None:
        langs, is_multi = _parse_audio_choice(self.audio_var.get(), self._custom_audio_map)
        if is_multi and len(langs) >= 2 and self.mode_var.get() != DownloadMode.MP4.value:
            self.mode_var.set(DownloadMode.MP4.value)
            self._on_mode()

    def _open_multi_audio_picker(self) -> None:
        langs, _is_multi = _parse_audio_choice(self.audio_var.get(), self._custom_audio_map)
        chosen = AudioMultiSelectDialog(self.win, _AUDIO_OPTS, langs, self.palette).show()
        if not chosen:
            return
        is_multi = len(chosen) >= 2
        if is_multi and self.mode_var.get() != DownloadMode.MP4.value:
            self.mode_var.set(DownloadMode.MP4.value)
            self._on_mode()
        self._set_audio_combo_for(chosen, multi_audio=is_multi)

    def _sync_states(self) -> None:
        out_fmt = self._selected_out_format()
        is_video = out_fmt.is_video
        self.smartboard_check.config(
            state=tk.NORMAL if out_fmt.supports_smartboard_h264 else tk.DISABLED
        )
        if not out_fmt.supports_smartboard_h264:
            self.smartboard_var.set(False)
        self.embed_check.config(
            state=tk.NORMAL if (out_fmt.supports_subtitle_embed and self.subs_var.get()) else tk.DISABLED
        )
        p = self.palette
        self.btn_multi_audio.config(
            state=tk.NORMAL if is_video else tk.DISABLED,
            bg=p.fg_muted if is_video else p.disabled_bg,
        )
        if not is_video:
            langs, is_multi = _parse_audio_choice(self.audio_var.get(), self._custom_audio_map)
            if is_multi and langs:
                self._set_audio_combo_for((langs[0],), multi_audio=False)

    def _on_save(self) -> None:
        try:
            clip_range = parse_clip_range(self.clip_start_var.get(), self.clip_end_var.get())
        except MebYtdError as exc:
            messagebox.showwarning("Geçersiz Klip Aralığı", str(exc), parent=self.win)
            return

        out_fmt = self._selected_out_format()
        mode = out_fmt.download_mode
        audio_langs, multi_audio = _parse_audio_choice(
            self.audio_var.get(), self._custom_audio_map
        )
        if not out_fmt.supports_multi_audio and multi_audio:
            audio_langs = (audio_langs[0],) if audio_langs else ()
            multi_audio = False
        dl_subs = self.subs_var.get()
        langs = _parse_subtitle_choice(self.sub_lang_var.get(), self._custom_sub_map) if dl_subs else ()

        self.item.mode = mode
        self.item.output_format = out_fmt
        self.item.quality_label = normalize_playlist_quality_label(
            mode, self.quality_var.get(), out_fmt
        )
        self.item.profile = (
            VideoProfile.SMARTBOARD_H264
            if (out_fmt.supports_smartboard_h264 and self.smartboard_var.get())
            else VideoProfile.STANDARD
        )
        self.item.audio_langs = audio_langs
        self.item.multi_audio = multi_audio
        self.item.download_subtitles = dl_subs
        self.item.embed_subtitles = (
            dl_subs and self.embed_subs_var.get() and out_fmt.supports_subtitle_embed
        )
        self.item.subtitle_langs = langs
        self.item.include_auto_subtitles = dl_subs
        self.item.clip_range = clip_range
        self.item.clip_cut_mode = CLIP_CUT_LABELS.get(
            self.clip_cut_var.get(), ClipCutMode.ACCURATE_H264
        )
        # Kalite/mod değiştirildiği için eski tekil video format ID'sini sıfırla
        self.item.selected_format = None
        if self.item.status in {QueueStatus.FAILED, QueueStatus.CANCELLED}:
            self.item.status = QueueStatus.PENDING
            self.item.error_message = ""
        self.saved = True
        self.win.destroy()

    def show(self) -> bool:
        self.win.wait_window()
        return self.saved
