"""Kuyruk & Oynatma Listesi (Playlist) sekmesinin Tkinter arayüz kurulumu."""

from __future__ import annotations

import tkinter as tk
from tkinter import ttk
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from meb_ytd.ui.app import YouTubeDownloaderApp


def build_queue_tab(app: YouTubeDownloaderApp) -> None:
    """Playlist çözümleme ve toplu indirme kuyruğu sekmesini kurar."""
    pl_box = ttk.LabelFrame(
        app.tab_queue, text=" Oynatma Listesi (Playlist) Çözümle ", padding=10
    )
    pl_box.pack(fill=tk.X, pady=(0, 8))

    pl_row = ttk.Frame(pl_box, style="Card.TFrame")
    pl_row.pack(fill=tk.X)

    app.playlist_url_var = tk.StringVar()
    app.playlist_url_entry = ttk.Entry(
        pl_row, textvariable=app.playlist_url_var, font=("Segoe UI", 10)
    )
    app.playlist_url_entry.pack(side=tk.LEFT, fill=tk.X, expand=True, padx=(0, 6))
    app.playlist_url_entry.bind("<Return>", lambda _e: app.start_load_playlist())

    app.btn_paste_playlist = app._make_button(
        pl_row,
        "Yapıştır",
        app._paste_playlist_from_clipboard,
        role="muted",
        padx=10,
        pady=4,
    )
    app.btn_paste_playlist.pack(side=tk.LEFT, padx=(0, 6))

    app.btn_load_playlist = app._make_button(
        pl_row,
        "Listeyi Getir ve Kuyruğa Ekle",
        app.start_load_playlist,
        role="accent",
        pady=4,
        lockable=True,
    )
    app.btn_load_playlist.pack(side=tk.RIGHT)

    columns = ("title", "mode", "quality", "extras", "status")
    app.queue_tree = ttk.Treeview(app.tab_queue, columns=columns, show="headings", height=14)
    app.queue_tree.heading("title", text="Video / URL")
    app.queue_tree.heading("mode", text="Mod")
    app.queue_tree.heading("quality", text="Kalite / Profil")
    app.queue_tree.heading("extras", text="Ses · Altyazı · Klip")
    app.queue_tree.heading("status", text="Durum")
    app.queue_tree.column("title", width=275)
    app.queue_tree.column("mode", width=55, anchor="center")
    app.queue_tree.column("quality", width=165)
    app.queue_tree.column("extras", width=215)
    app.queue_tree.column("status", width=130, anchor="center")
    app.queue_tree.bind("<Double-1>", lambda _e: app._edit_selected_queue_item())
    app.queue_tree.pack(fill=tk.BOTH, expand=True, pady=(0, 8))

    q_btns = ttk.Frame(app.tab_queue)
    q_btns.pack(fill=tk.X)

    app.btn_start_queue = app._make_button(
        q_btns,
        "Kuyruğu İndirmeye Başla",
        app.start_queue_processing,
        role="success",
        pady=7,
        lockable=True,
    )
    app.btn_start_queue.pack(side=tk.LEFT, padx=(0, 6))

    app.btn_retry_failed = app._make_button(
        q_btns,
        "Hatalıları Tekrar Dene",
        app.retry_failed_queue_items,
        role="warning",
        pady=7,
        lockable=True,
    )
    app.btn_retry_failed.pack(side=tk.LEFT, padx=(0, 6))

    app.btn_edit_queue_item = app._make_button(
        q_btns,
        "Seçiliyi Düzenle",
        app._edit_selected_queue_item,
        role="accent",
        padx=10,
        pady=7,
        lockable=True,
    )
    app.btn_edit_queue_item.pack(side=tk.LEFT, padx=(0, 6))

    app.btn_move_queue_up = app._make_button(
        q_btns,
        "Yukarı ▲",
        lambda: app._move_selected_queue_item(-1),
        role="muted",
        padx=8,
        pady=7,
        lockable=True,
    )
    app.btn_move_queue_up.pack(side=tk.LEFT, padx=(0, 4))

    app.btn_move_queue_down = app._make_button(
        q_btns,
        "Aşağı ▼",
        lambda: app._move_selected_queue_item(1),
        role="muted",
        padx=8,
        pady=7,
        lockable=True,
    )
    app.btn_move_queue_down.pack(side=tk.LEFT, padx=(0, 6))

    app.btn_remove_queue = app._make_button(
        q_btns,
        "Seçiliyi Çıkar",
        app._remove_selected_queue_item,
        role="muted",
        pady=7,
        lockable=True,
    )
    app.btn_remove_queue.pack(side=tk.LEFT, padx=(0, 8))

    app.btn_clear_queue = app._make_button(
        q_btns,
        "Kuyruğu Temizle",
        app._clear_queue,
        role="danger",
        pady=7,
        lockable=True,
    )
    app.btn_clear_queue.pack(side=tk.RIGHT)
