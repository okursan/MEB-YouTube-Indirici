"""Ana İndirici sekmesinin Tkinter arayüz kurulumu."""

from __future__ import annotations

import tkinter as tk
from tkinter import scrolledtext, ttk
from typing import TYPE_CHECKING

from meb_ytd.domain.models import ClipCutMode, DownloadMode, OutputFormat, VideoProfile

CLIP_CUT_LABELS: dict[str, ClipCutMode] = {
    "Kare-Hassas (H.264)": ClipCutMode.ACCURATE_H264,
    "Hızlı Kesim (Kopya)": ClipCutMode.FAST_COPY,
}
CLIP_CUT_BY_VALUE: dict[str, str] = {v.value: k for k, v in CLIP_CUT_LABELS.items()}

OUTPUT_FORMAT_BY_LABEL: dict[str, OutputFormat] = {
    fmt.display_label: fmt for fmt in OutputFormat
}
OUTPUT_FORMAT_LABEL_BY_VALUE: dict[str, str] = {
    fmt.value: fmt.display_label for fmt in OutputFormat
}

if TYPE_CHECKING:
    from meb_ytd.ui.app import YouTubeDownloaderApp


def build_downloader_tab(app: YouTubeDownloaderApp) -> None:
    """İndirici sekmesinin tüm bileşenlerini kurar ve uygulama referanslarına bağlar."""
    p = app.palette

    # 1) URL Satırı
    url_box = ttk.LabelFrame(app.tab_downloader, text=" YouTube Bağlantısı ", padding=10)
    url_box.pack(fill=tk.X, pady=(0, 8))

    url_row = ttk.Frame(url_box, style="Card.TFrame")
    url_row.pack(fill=tk.X)

    app.url_var = tk.StringVar()
    app.url_var.trace_add("write", app._on_url_changed)

    app.url_entry = ttk.Entry(url_row, textvariable=app.url_var, font=("Segoe UI", 10))
    app.url_entry.pack(side=tk.LEFT, fill=tk.X, expand=True, padx=(0, 6))
    app.url_entry.bind("<Return>", lambda _e: app.start_fetch_preview())

    app.btn_paste = app._make_button(
        url_row,
        "Yapıştır",
        app._paste_from_clipboard,
        role="muted",
        padx=10,
        pady=4,
    )
    app.btn_paste.pack(side=tk.LEFT, padx=(0, 6))

    app.btn_clear_single = app._make_button(
        url_row,
        "Temizle",
        app._reset_single_video_form,
        role="muted",
        padx=9,
        pady=4,
        lockable=True,
    )
    app.btn_clear_single.pack(side=tk.LEFT, padx=(0, 6))

    app.btn_fetch_formats = app._make_button(
        url_row,
        "Önizle / Formatları Getir",
        app.start_fetch_preview,
        role="accent",
        padx=12,
        pady=4,
        lockable=True,
    )
    app.btn_fetch_formats.pack(side=tk.RIGHT)

    # 2) Video Önizleme Kartı
    app.preview_frame = ttk.Frame(app.tab_downloader, style="Card.TFrame", padding=8)
    app.preview_frame.pack(fill=tk.X, pady=(0, 8))

    app.thumb_label = ttk.Label(
        app.preview_frame,
        text="Önizleme",
        style="CardMuted.TLabel",
        width=16,
        anchor="center",
    )
    app.thumb_label.pack(side=tk.LEFT, padx=(0, 10))

    preview_info = ttk.Frame(app.preview_frame, style="Card.TFrame")
    preview_info.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)

    app.preview_title_lbl = ttk.Label(
        preview_info,
        text="Bir YouTube bağlantısı girin ve 'Önizle / Formatları Getir' butonuna tıklayın.",
        style="CardHeading.TLabel",
        wraplength=650,
    )
    app.preview_title_lbl.pack(anchor=tk.W, fill=tk.X)

    app.preview_meta_lbl = ttk.Label(
        preview_info,
        text="Kanal · Süre · Mevcut akış ve altyazı bilgisi burada görünür.",
        style="CardMuted.TLabel",
        wraplength=650,
    )
    app.preview_meta_lbl.pack(anchor=tk.W, fill=tk.X, pady=(2, 0))

    def _sync_preview_wrap(evt: tk.Event) -> None:
        wrap_w = max(240, evt.width - 12)
        app.preview_title_lbl.configure(wraplength=wrap_w)
        app.preview_meta_lbl.configure(wraplength=wrap_w)

    preview_info.bind("<Configure>", _sync_preview_wrap)

    # 3) Format, Kalite, Profil ve Klip/Altyazı Seçenekleri
    opt_box = ttk.LabelFrame(
        app.tab_downloader, text=" Format, Kalite ve Gelişmiş Seçenekler ", padding=10
    )
    opt_box.pack(fill=tk.X, pady=(0, 8))

    row1 = ttk.Frame(opt_box, style="Card.TFrame")
    row1.pack(fill=tk.X, pady=(0, 6))

    app.mode_var = tk.StringVar(value=app.settings.default_mode)
    ttk.Radiobutton(
        row1,
        text="Video İndir",
        variable=app.mode_var,
        value=DownloadMode.MP4.value,
        command=app._on_mode_changed,
    ).pack(side=tk.LEFT, padx=(0, 12))

    ttk.Radiobutton(
        row1,
        text="Sadece Ses İndir",
        variable=app.mode_var,
        value=DownloadMode.MP3.value,
        command=app._on_mode_changed,
    ).pack(side=tk.LEFT, padx=(0, 16))

    ttk.Label(row1, text="Format:", style="Card.TLabel").pack(side=tk.LEFT, padx=(0, 6))
    app.output_format_var = tk.StringVar(
        value=OUTPUT_FORMAT_LABEL_BY_VALUE.get(
            app.settings.default_output_format, OutputFormat.MP4.display_label
        )
    )
    app.output_format_combo = ttk.Combobox(
        row1,
        textvariable=app.output_format_var,
        state="readonly",
        width=28,
        font=("Segoe UI", 9),
    )
    app.output_format_combo.pack(side=tk.LEFT, padx=(0, 14))
    app.output_format_combo.bind("<<ComboboxSelected>>", app._on_output_format_changed)

    app.smartboard_var = tk.BooleanVar(
        value=(app.settings.default_profile == VideoProfile.SMARTBOARD_H264.value)
    )
    app.smartboard_check = ttk.Checkbutton(
        row1,
        text="Akıllı Tahta (H.264 + AAC)",
        variable=app.smartboard_var,
    )
    app.smartboard_check.pack(side=tk.LEFT)
    app._sync_output_format_combo(initial=True)

    row2 = ttk.Frame(opt_box, style="Card.TFrame")
    row2.pack(fill=tk.X, pady=(0, 6))

    ttk.Label(row2, text="Kalite / Akış:", style="Card.TLabel").pack(side=tk.LEFT, padx=(0, 8))
    app.quality_combo = ttk.Combobox(row2, state="readonly", font=("Segoe UI", 9))
    app.quality_combo.pack(side=tk.LEFT, fill=tk.X, expand=True)
    app.quality_combo.bind("<<ComboboxSelected>>", app._on_combo_selected)
    app._reset_default_quality_options()

    row_audio = ttk.Frame(opt_box, style="Card.TFrame")
    row_audio.pack(fill=tk.X, pady=(0, 6))

    ttk.Label(row_audio, text="Ses / Dublaj:", style="Card.TLabel").pack(
        side=tk.LEFT, padx=(0, 8)
    )
    app.audio_lang_combo = ttk.Combobox(row_audio, state="readonly", font=("Segoe UI", 9))
    app.audio_lang_combo.pack(side=tk.LEFT, fill=tk.X, expand=True, padx=(0, 8))
    app.audio_lang_combo.bind("<<ComboboxSelected>>", app._on_audio_combo_selected)
    app.btn_multi_audio = app._make_button(
        row_audio,
        "Çoklu Seç...",
        app._open_single_multi_audio_dialog,
        role="muted",
        padx=10,
        pady=2,
        lockable=True,
    )
    app.btn_multi_audio.pack(side=tk.RIGHT)
    app._reset_default_audio_options()

    row3 = ttk.Frame(opt_box, style="Card.TFrame")
    row3.pack(fill=tk.X, pady=(0, 6))

    app.subtitles_var = tk.BooleanVar(value=app.settings.download_subtitles)
    app.embed_subs_var = tk.BooleanVar(value=app.settings.embed_subtitles)
    ttk.Checkbutton(
        row3,
        text="Altyazı İndir",
        variable=app.subtitles_var,
        command=app._on_subtitle_toggle,
    ).pack(side=tk.LEFT, padx=(0, 10))

    ttk.Label(row3, text="Altyazı Dili:", style="Card.TLabel").pack(side=tk.LEFT, padx=(0, 6))
    app.subtitle_combo = ttk.Combobox(row3, state="readonly", font=("Segoe UI", 9))
    app.subtitle_combo.pack(side=tk.LEFT, fill=tk.X, expand=True, padx=(0, 8))
    app.subtitle_combo.bind("<<ComboboxSelected>>", app._on_subtitle_combo_selected)

    app.btn_multi_sub = app._make_button(
        row3,
        "Çoklu Seç...",
        app._open_single_multi_subtitle_dialog,
        role="muted",
        padx=10,
        pady=2,
        lockable=True,
    )
    app.btn_multi_sub.pack(side=tk.LEFT, padx=(0, 10))
    app._reset_default_subtitle_options()

    app.embed_subs_check = ttk.Checkbutton(
        row3, text="Videoya Göm (MP4/MKV)", variable=app.embed_subs_var
    )
    app.embed_subs_check.pack(side=tk.RIGHT)
    app._on_subtitle_toggle()

    row4 = ttk.Frame(opt_box, style="Card.TFrame")
    row4.pack(fill=tk.X, pady=(0, 6))

    ttk.Label(row4, text="Klip Kes (Opsiyonel):", style="Card.TLabel").pack(
        side=tk.LEFT, padx=(0, 6)
    )
    app.clip_start_var = tk.StringVar()
    app.clip_end_var = tk.StringVar()
    ttk.Entry(row4, textvariable=app.clip_start_var, width=9).pack(side=tk.LEFT)
    ttk.Label(row4, text="-", style="Card.TLabel").pack(side=tk.LEFT, padx=4)
    ttk.Entry(row4, textvariable=app.clip_end_var, width=9).pack(side=tk.LEFT)
    ttk.Label(row4, text="(01:15 - 03:40)", style="CardMuted.TLabel").pack(
        side=tk.LEFT, padx=(6, 14)
    )
    ttk.Label(row4, text="Kesim Modu:", style="Card.TLabel").pack(side=tk.LEFT, padx=(0, 6))
    default_cut_label = CLIP_CUT_BY_VALUE.get(
        app.settings.clip_cut_mode, "Kare-Hassas (H.264)"
    )
    app.clip_cut_mode_var = tk.StringVar(value=default_cut_label)
    ttk.Combobox(
        row4,
        textvariable=app.clip_cut_mode_var,
        state="readonly",
        width=20,
        values=tuple(CLIP_CUT_LABELS.keys()),
    ).pack(side=tk.LEFT)

    row5 = ttk.Frame(opt_box, style="Card.TFrame")
    row5.pack(fill=tk.X)

    ttk.Label(row5, text="Kayıt Klasörü:", style="Card.TLabel").pack(side=tk.LEFT, padx=(0, 8))
    app.output_dir_var = tk.StringVar(value=app.settings.output_dir)
    ttk.Entry(row5, textvariable=app.output_dir_var, state="readonly").pack(
        side=tk.LEFT, fill=tk.X, expand=True, padx=(0, 6)
    )
    app.btn_browse_dir = app._make_button(
        row5,
        "Değiştir...",
        app._choose_output_dir,
        role="muted",
        padx=10,
        pady=3,
    )
    app.btn_browse_dir.pack(side=tk.RIGHT)

    # 4) Ana İşlem Butonları
    btn_row = ttk.Frame(app.tab_downloader)
    btn_row.pack(fill=tk.X, pady=(0, 8))

    app.btn_download = app._make_button(
        btn_row,
        "İNDİRMEYİ BAŞLAT",
        app.start_download,
        role="success",
        pady=8,
        font_size=10,
        lockable=True,
    )
    app.btn_download.pack(side=tk.LEFT, fill=tk.X, expand=True, padx=(0, 6))

    app.btn_add_queue = app._make_button(
        btn_row,
        "Kuyruğa Ekle",
        app._add_current_to_queue,
        role="accent",
        pady=8,
        lockable=True,
    )
    app.btn_add_queue.pack(side=tk.LEFT, padx=(0, 6))

    app.btn_cancel = app._make_button(
        btn_row,
        "İptal Et",
        app.cancel_active_operation,
        role="danger",
        pady=8,
    )
    app.btn_cancel.config(state=tk.DISABLED, bg=p.disabled_bg)
    app.btn_cancel.pack(side=tk.LEFT, padx=(0, 6))

    app.btn_open_folder = app._make_button(
        btn_row,
        "İndirilenleri Aç",
        app.open_downloads_folder,
        role="warning",
        pady=8,
    )
    app.btn_open_folder.pack(side=tk.RIGHT)

    # 5) İlerleme Çubuğu ve Durum
    app.progress_var = tk.DoubleVar(value=0.0)
    app.progress_bar = ttk.Progressbar(
        app.tab_downloader, variable=app.progress_var, maximum=100
    )
    app.progress_bar.pack(fill=tk.X, pady=(0, 4))

    app.status_var = tk.StringVar(value="Hazır")
    ttk.Label(app.tab_downloader, textvariable=app.status_var).pack(anchor=tk.W, pady=(0, 6))

    # 6) İşlem Kayıtları
    log_header = ttk.Frame(app.tab_downloader)
    log_header.pack(fill=tk.X)
    ttk.Label(log_header, text="İşlem Kayıtları:", font=("Segoe UI", 9, "bold")).pack(
        side=tk.LEFT
    )
    ttk.Button(log_header, text="Temizle", command=app._clear_logs).pack(side=tk.RIGHT)

    app.log_text = scrolledtext.ScrolledText(
        app.tab_downloader,
        height=9,
        font=("Consolas", 9),
        state=tk.DISABLED,
        bg=p.log_bg,
        fg=p.log_fg,
        relief=tk.FLAT,
    )
    app.log_text.pack(fill=tk.BOTH, expand=True, pady=(4, 0))
