"""Sürüm yeniliklerini sürüm başına bir kez gösteren temalı modal pencere."""

from __future__ import annotations

import tkinter as tk
from tkinter import ttk

from meb_ytd.release_notes import ReleaseNote
from meb_ytd.ui.theme import ThemePalette


class ReleaseNotesDialog:
    """Geçerli sürümde yapılan yenilik ve iyileştirmeleri gösteren salt okunur pencere."""

    def __init__(self, parent: tk.Misc, note: ReleaseNote, palette: ThemePalette) -> None:
        self.parent = parent
        self.note = note
        self.palette = palette

        self.win = tk.Toplevel(parent)
        self.win.title(f"Yenilikler — v{note.version}")
        self.win.geometry("580x440")
        self.win.minsize(500, 360)
        self.win.configure(bg=palette.bg)
        self.win.transient(parent)  # type: ignore[call-overload]
        self.win.grab_set()
        self.win.protocol("WM_DELETE_WINDOW", self._on_close)

        self._build_ui()
        self.win.bind("<Return>", lambda _e: self._on_close())
        self.win.bind("<Escape>", lambda _e: self._on_close())

    def _build_ui(self) -> None:
        p = self.palette
        container = ttk.Frame(self.win, padding=14)
        container.pack(fill=tk.BOTH, expand=True)

        ttk.Label(
            container,
            text=f"Sürüm v{self.note.version} — {self.note.title}",
            style="Heading.TLabel",
        ).pack(anchor=tk.W, pady=(0, 4))

        ttk.Label(
            container,
            text="Bu sürümde yapılan başlıca yenilikler ve iyileştirmeler:",
            style="Muted.TLabel",
        ).pack(anchor=tk.W, pady=(0, 10))

        # Alt çubuğu önce yerleştir ki yüksek DPI ekranlarda buton kırpılmasın
        footer = ttk.Frame(container)
        footer.pack(side=tk.BOTTOM, fill=tk.X, pady=(10, 0))

        ttk.Label(
            footer,
            text="Bu bilgi ekranı her yeni sürümde yalnızca bir kez otomatik açılır (Ayarlar sekmesinden tekrar açılabilir).",
            style="Muted.TLabel",
            wraplength=400,
            justify=tk.LEFT,
        ).pack(side=tk.LEFT, fill=tk.X, expand=True, padx=(0, 10))

        tk.Button(
            footer,
            text="Tamam, Anladım",
            command=self._on_close,
            font=("Segoe UI", 9, "bold"),
            bg=p.accent,
            fg="#FFFFFF",
            activebackground=p.accent_hover,
            activeforeground="#FFFFFF",
            relief=tk.FLAT,
            cursor="hand2",
            padx=16,
            pady=6,
        ).pack(side=tk.RIGHT)

        body_frame = ttk.Frame(container)
        body_frame.pack(fill=tk.BOTH, expand=True)

        text_widget = tk.Text(
            body_frame,
            wrap=tk.WORD,
            bg=p.surface,
            fg=p.fg,
            padx=14,
            pady=12,
            spacing1=4,
            spacing3=8,
            relief=tk.FLAT,
            highlightthickness=1,
            highlightbackground=p.border,
            font=("Segoe UI", 10),
        )
        vscroll = ttk.Scrollbar(body_frame, orient=tk.VERTICAL, command=text_widget.yview)
        text_widget.configure(yscrollcommand=vscroll.set)

        text_widget.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        vscroll.pack(side=tk.RIGHT, fill=tk.Y)

        for item in self.note.highlights:
            text_widget.insert(tk.END, f"•  {item}\n")
        text_widget.config(state=tk.DISABLED)

    def _on_close(self) -> None:
        self.win.destroy()

    def show(self) -> None:
        self.win.focus_set()
        self.win.wait_window()
