"""İndirme Geçmişi sekmesinin Tkinter arayüz kurulumu."""

from __future__ import annotations

import tkinter as tk
from tkinter import ttk
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from meb_ytd.ui.app import YouTubeDownloaderApp


def build_history_tab(app: YouTubeDownloaderApp) -> None:
    """Aranabilir SQLite indirme geçmişi sekmesini kurar."""
    search_row = ttk.Frame(app.tab_history)
    search_row.pack(fill=tk.X, pady=(0, 8))

    ttk.Label(search_row, text="Geçmişte Ara:").pack(side=tk.LEFT, padx=(0, 8))
    app.history_search_var = tk.StringVar()
    app.history_search_var.trace_add("write", lambda *_: app._refresh_history_table())
    ttk.Entry(search_row, textvariable=app.history_search_var).pack(
        side=tk.LEFT, fill=tk.X, expand=True, padx=(0, 8)
    )
    ttk.Button(search_row, text="Yenile", command=app._refresh_history_table).pack(side=tk.LEFT)

    columns = ("date", "title", "mode", "quality", "status")
    app.history_tree = ttk.Treeview(
        app.tab_history, columns=columns, show="headings", height=16
    )
    app.history_tree.heading("date", text="Tarih")
    app.history_tree.heading("title", text="Başlık")
    app.history_tree.heading("mode", text="Mod")
    app.history_tree.heading("quality", text="Kalite")
    app.history_tree.heading("status", text="Durum")
    app.history_tree.column("date", width=125)
    app.history_tree.column("title", width=360)
    app.history_tree.column("mode", width=65, anchor="center")
    app.history_tree.column("quality", width=155)
    app.history_tree.column("status", width=95, anchor="center")
    app.history_tree.bind("<Double-1>", lambda _e: app._open_selected_history_file())
    app.history_tree.pack(fill=tk.BOTH, expand=True, pady=(0, 8))

    h_btns = ttk.Frame(app.tab_history)
    h_btns.pack(fill=tk.X)

    app._make_button(
        h_btns,
        "Dosyayı Aç",
        app._open_selected_history_file,
        role="success",
        pady=6,
    ).pack(side=tk.LEFT, padx=(0, 8))

    app._make_button(
        h_btns,
        "Klasörde Göster",
        app._reveal_selected_history_file,
        role="warning",
        pady=6,
    ).pack(side=tk.LEFT, padx=(0, 8))

    app._make_button(
        h_btns,
        "Seçili URL'yi İndiriciye Aktar",
        app._load_selected_history_url,
        role="accent",
        pady=6,
    ).pack(side=tk.LEFT, padx=(0, 8))

    app._make_button(
        h_btns,
        "Geçmişi Temizle",
        app._clear_history,
        role="danger",
        pady=6,
    ).pack(side=tk.RIGHT)
