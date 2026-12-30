"""Ayarlar, Yardımcı Motor Yönetimi ve MEB Ağ Tanılayıcı sekmesi."""

from __future__ import annotations

import tkinter as tk
from tkinter import ttk
from typing import TYPE_CHECKING

from meb_ytd import __version__
from meb_ytd.core.engine_manager import get_embedded_ytdlp_version
from meb_ytd.core.format_parser import (
    RATE_LIMIT_CHOICES,
    format_audio_selection_label,
    get_default_audio_track_options,
    parse_audio_lang_spec,
)
from meb_ytd.domain.models import OutputFormat
from meb_ytd.ui.tabs.downloader_tab import OUTPUT_FORMAT_BY_LABEL, OUTPUT_FORMAT_LABEL_BY_VALUE

if TYPE_CHECKING:
    from meb_ytd.ui.app import YouTubeDownloaderApp

RATE_LIMIT_BY_LABEL: dict[str, int] = dict(RATE_LIMIT_CHOICES)
RATE_LIMIT_BY_KBPS: dict[int, str] = {kbps: label for label, kbps in RATE_LIMIT_CHOICES}
DEFAULT_AUDIO_BY_LABEL: dict[str, str] = {
    opt.label: opt.code for opt in get_default_audio_track_options()
}


def build_settings_tab(app: YouTubeDownloaderApp) -> None:
    """Uygulama ayarları, motor yönetimi ve sistem tanılayıcı sekmesini kurar."""
    # 1) Ağ, Çerez ve Arayüz Ayarları
    cfg_box = ttk.LabelFrame(
        app.tab_settings, text=" Uygulama ve MEB Fatih Ağı Ayarları ", padding=10
    )
    cfg_box.pack(fill=tk.X, pady=(0, 8))

    r1 = ttk.Frame(cfg_box, style="Card.TFrame")
    r1.pack(fill=tk.X, pady=(0, 6))
    app.ssl_bypass_var = tk.BooleanVar(value=app.settings.meb_ssl_bypass)
    ttk.Checkbutton(
        r1,
        text="MEB Fatih Ağı SSL Uyumluluk Modu (Sertifika hatası alıyorsanız açık bırakın)",
        variable=app.ssl_bypass_var,
    ).pack(side=tk.LEFT)

    r2 = ttk.Frame(cfg_box, style="Card.TFrame")
    r2.pack(fill=tk.X, pady=(0, 6))
    ttk.Label(r2, text="Tarayıcı Çerez Kaynağı:", style="Card.TLabel").pack(
        side=tk.LEFT, padx=(0, 8)
    )
    app.browser_cookie_var = tk.StringVar(value=app.settings.browser_cookies)
    ttk.Combobox(
        r2,
        textvariable=app.browser_cookie_var,
        state="readonly",
        width=16,
        values=("auto", "edge", "chrome", "firefox", "none"),
    ).pack(side=tk.LEFT, padx=(0, 20))

    ttk.Label(r2, text="Tema:", style="Card.TLabel").pack(side=tk.LEFT, padx=(0, 8))
    app.theme_var = tk.StringVar(value=app.settings.theme)
    ttk.Combobox(
        r2,
        textvariable=app.theme_var,
        state="readonly",
        width=12,
        values=("light", "dark"),
    ).pack(side=tk.LEFT, padx=(0, 20))

    app.clipboard_watch_var = tk.BooleanVar(value=app.settings.clipboard_watch)
    ttk.Checkbutton(
        r2, text="Pano YouTube Linkini Otomatik Yakala", variable=app.clipboard_watch_var
    ).pack(side=tk.LEFT)

    r_extra = ttk.Frame(cfg_box, style="Card.TFrame")
    r_extra.pack(fill=tk.X, pady=(0, 6))
    app.auto_check_engines_var = tk.BooleanVar(value=app.settings.auto_check_engines)
    ttk.Checkbutton(
        r_extra,
        text="Açılışta eksik motorları kontrol et",
        variable=app.auto_check_engines_var,
    ).pack(side=tk.LEFT, padx=(0, 14))

    app.auto_check_app_updates_var = tk.BooleanVar(value=app.settings.auto_check_app_updates)
    ttk.Checkbutton(
        r_extra,
        text="Açılışta yeni program sürümünü kontrol et",
        variable=app.auto_check_app_updates_var,
    ).pack(side=tk.LEFT, padx=(0, 14))

    app.open_folder_prompt_var = tk.BooleanVar(value=app.settings.open_folder_prompt)
    ttk.Checkbutton(
        r_extra,
        text="İndirme bitince klasörü açmayı sor",
        variable=app.open_folder_prompt_var,
    ).pack(side=tk.LEFT)

    r_net = ttk.Frame(cfg_box, style="Card.TFrame")
    r_net.pack(fill=tk.X, pady=(0, 6))
    ttk.Label(r_net, text="Okul Proxy (Opsiyonel):", style="Card.TLabel").pack(
        side=tk.LEFT, padx=(0, 8)
    )
    app.proxy_url_var = tk.StringVar(value=app.settings.proxy_url)
    ttk.Entry(r_net, textvariable=app.proxy_url_var).pack(
        side=tk.LEFT, fill=tk.X, expand=True, padx=(0, 14)
    )
    ttk.Label(r_net, text="Hız Limiti:", style="Card.TLabel").pack(side=tk.LEFT, padx=(0, 6))
    default_rate_label = RATE_LIMIT_BY_KBPS.get(app.settings.rate_limit_kbps, "Sınırsız")
    app.rate_limit_var = tk.StringVar(value=default_rate_label)
    ttk.Combobox(
        r_net,
        textvariable=app.rate_limit_var,
        state="readonly",
        width=12,
        values=tuple(RATE_LIMIT_BY_LABEL.keys()),
    ).pack(side=tk.RIGHT)

    r_audio = ttk.Frame(cfg_box, style="Card.TFrame")
    r_audio.pack(fill=tk.X, pady=(0, 6))
    ttk.Label(r_audio, text="Varsayılan Format:", style="Card.TLabel").pack(
        side=tk.LEFT, padx=(0, 6)
    )
    app.default_output_format_var = tk.StringVar(
        value=OUTPUT_FORMAT_LABEL_BY_VALUE.get(
            app.settings.default_output_format, OutputFormat.MP4.display_label
        )
    )
    ttk.Combobox(
        r_audio,
        textvariable=app.default_output_format_var,
        state="readonly",
        width=28,
        values=tuple(OUTPUT_FORMAT_BY_LABEL.keys()),
    ).pack(side=tk.LEFT, padx=(0, 14))

    ttk.Label(r_audio, text="Varsayılan Ses / Dublaj:", style="Card.TLabel").pack(
        side=tk.LEFT, padx=(0, 6)
    )
    saved_audio_langs, saved_audio_multi = parse_audio_lang_spec(app.settings.default_audio_lang)
    saved_audio_label = format_audio_selection_label(
        saved_audio_langs, multi_audio=saved_audio_multi
    )
    audio_values = list(DEFAULT_AUDIO_BY_LABEL.keys())
    if saved_audio_label not in audio_values:
        audio_values.append(saved_audio_label)
    app.default_audio_lang_var = tk.StringVar(value=saved_audio_label)
    ttk.Combobox(
        r_audio,
        textvariable=app.default_audio_lang_var,
        state="readonly",
        values=tuple(audio_values),
    ).pack(side=tk.LEFT, fill=tk.X, expand=True)

    r3 = ttk.Frame(cfg_box, style="Card.TFrame")
    r3.pack(fill=tk.X, pady=(0, 6))
    ttk.Label(r3, text="Dosya Adı Şablonu:", style="Card.TLabel").pack(side=tk.LEFT, padx=(0, 8))
    app.template_var = tk.StringVar(value=app.settings.filename_template)
    ttk.Entry(r3, textvariable=app.template_var).pack(
        side=tk.LEFT, fill=tk.X, expand=True, padx=(0, 8)
    )

    app._make_button(
        r3,
        "Ayarları Kaydet",
        app._save_settings,
        role="success",
        pady=4,
    ).pack(side=tk.RIGHT)

    r_upd = ttk.Frame(cfg_box, style="Card.TFrame")
    r_upd.pack(fill=tk.X)
    app.app_update_status_lbl = ttk.Label(
        r_upd,
        text=f"Program Sürümü: v{__version__}  ·  GitHub Releases üzerinden güncel sürüm kontrol edilebilir.",
        style="CardMuted.TLabel",
    )
    app.app_update_status_lbl.pack(side=tk.LEFT)
    app.btn_check_app_update = app._make_button(
        r_upd,
        "Program Güncellemesini Denetle",
        lambda: app.start_app_update_check(silent=False),
        role="accent",
        padx=10,
        pady=4,
        lockable=True,
    )
    app.btn_check_app_update.pack(side=tk.RIGHT)
    app.btn_release_notes = app._make_button(
        r_upd,
        "Yenilikler",
        app.show_current_release_notes,
        role="muted",
        padx=10,
        pady=4,
    )
    app.btn_release_notes.pack(side=tk.RIGHT, padx=(0, 6))

    # 2) Yardımcı Motor Yönetimi
    eng_box = ttk.LabelFrame(app.tab_settings, text=" Yardımcı Motor Yönetimi ", padding=10)
    eng_box.pack(fill=tk.X, pady=(0, 8))

    eng_hdr = ttk.Frame(eng_box, style="Card.TFrame")
    eng_hdr.pack(fill=tk.X, pady=(0, 6))
    app.embedded_ytdlp_lbl = ttk.Label(
        eng_hdr,
        text=f"Gömülü yt-dlp kütüphanesi: v{get_embedded_ytdlp_version()}",
        style="CardMuted.TLabel",
    )
    app.embedded_ytdlp_lbl.pack(side=tk.LEFT)
    app.engine_check_summary_lbl = ttk.Label(
        eng_hdr,
        text="Açılışta sürüm kontrolü bekleniyor...",
        style="CardMuted.TLabel",
    )
    app.engine_check_summary_lbl.pack(side=tk.RIGHT)

    app.engine_tree = ttk.Treeview(
        eng_box,
        columns=("name", "status", "installed", "latest", "size", "path"),
        show="headings",
        height=5,
    )
    app.engine_tree.heading("name", text="Motor")
    app.engine_tree.heading("status", text="Durum")
    app.engine_tree.heading("installed", text="Kurulu Sürüm")
    app.engine_tree.heading("latest", text="Güncel Sürüm")
    app.engine_tree.heading("size", text="Boyut")
    app.engine_tree.heading("path", text="Konum")
    app.engine_tree.column("name", width=120)
    app.engine_tree.column("status", width=110, anchor="center")
    app.engine_tree.column("installed", width=115, anchor="center")
    app.engine_tree.column("latest", width=115, anchor="center")
    app.engine_tree.column("size", width=75, anchor="e")
    app.engine_tree.column("path", width=260)
    app.engine_tree.pack(fill=tk.X, pady=(0, 8))

    eng_btns = ttk.Frame(eng_box, style="Card.TFrame")
    eng_btns.pack(fill=tk.X)

    app.btn_check_engine_versions = app._make_button(
        eng_btns,
        "Sürümleri Sorgula",
        lambda: app.start_engine_version_check(silent=False),
        role="accent",
        padx=10,
        pady=5,
        lockable=True,
    )
    app.btn_check_engine_versions.pack(side=tk.LEFT, padx=(0, 6))

    app.btn_update_outdated_engines = app._make_button(
        eng_btns,
        "Güncel Olmayanları Güncelle",
        app.start_update_outdated_engines,
        role="success",
        padx=10,
        pady=5,
        lockable=True,
    )
    app.btn_update_outdated_engines.pack(side=tk.LEFT, padx=(0, 6))

    app.btn_install_missing = app._make_button(
        eng_btns,
        "Eksik Motorları Kur",
        app.start_missing_engine_check,
        role="muted",
        padx=10,
        pady=5,
        lockable=True,
    )
    app.btn_install_missing.pack(side=tk.LEFT, padx=(0, 6))

    app.btn_update_driver = app._make_button(
        eng_btns,
        "ChromeDriver",
        app.start_update_chromedriver,
        role="warning",
        padx=9,
        pady=5,
        lockable=True,
    )
    app.btn_update_driver.pack(side=tk.LEFT, padx=(0, 6))

    app.btn_update_ytdlp = app._make_button(
        eng_btns,
        "yt-dlp.exe",
        app.start_update_ytdlp,
        role="warning",
        padx=9,
        pady=5,
        lockable=True,
    )
    app.btn_update_ytdlp.pack(side=tk.LEFT)

    # 3) MEB Ağ ve Sistem Tanılayıcı
    diag_box = ttk.LabelFrame(
        app.tab_settings, text=" MEB Fatih Ağı & Sistem Tanılayıcı ", padding=10
    )
    diag_box.pack(fill=tk.BOTH, expand=True)

    diag_top = ttk.Frame(diag_box, style="Card.TFrame")
    diag_top.pack(fill=tk.X, pady=(0, 6))
    ttk.Label(
        diag_top,
        text="Ağ erişimi, SSL sertifikası, Chrome ve motor durumlarını tek tıkla doğrulayın.",
        style="CardMuted.TLabel",
    ).pack(side=tk.LEFT)
    app.btn_run_diag = app._make_button(
        diag_top,
        "Tanılamayı Çalıştır",
        app.start_diagnostics,
        role="accent",
        pady=4,
        lockable=True,
    )
    app.btn_run_diag.pack(side=tk.RIGHT)

    app.diag_tree = ttk.Treeview(
        diag_box, columns=("check", "result", "detail"), show="headings", height=6
    )
    app.diag_tree.heading("check", text="Kontrol")
    app.diag_tree.heading("result", text="Sonuç")
    app.diag_tree.heading("detail", text="Detay / Öneri")
    app.diag_tree.column("check", width=220)
    app.diag_tree.column("result", width=85, anchor="center")
    app.diag_tree.column("detail", width=480)
    app.diag_tree.pack(fill=tk.BOTH, expand=True)
