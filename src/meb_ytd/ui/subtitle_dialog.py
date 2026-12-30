"""Tek veya çoklu altyazı dili seçimi için aranabilir modal onay kutusu diyaloğu."""

from __future__ import annotations

import tkinter as tk
from tkinter import messagebox, ttk

from meb_ytd.core.format_parser import get_language_display_name
from meb_ytd.domain.models import SubtitleOption
from meb_ytd.ui.theme import ThemePalette


def _short_sub_display(code: str) -> str:
    cleaned = (code or "").strip()
    return f"{get_language_display_name(cleaned)} [{cleaned}]"


class SubtitleMultiSelectDialog:
    """
    Kullanıcının indirmek veya MP4/MKV içine birden fazla dilde gömmek istediği
    altyazı dillerini (ve 1. sıradaki varsayılan altyazıyı) seçmesini sağlayan pencere.
    """

    def __init__(
        self,
        parent: tk.Misc,
        options: tuple[SubtitleOption, ...],
        initial_langs: tuple[str, ...],
        palette: ThemePalette,
    ) -> None:
        self.parent = parent
        self.palette = palette
        self.result: tuple[str, ...] | None = None

        # Yalnızca tekil dil kodlu seçenekleri listele (tr,en gibi birleşik ön ayarları çıkar)
        seen_codes: set[str] = set()
        self._single_options: list[SubtitleOption] = []
        for opt in options:
            code = (opt.code or "").strip()
            if not code or "," in code or "+" in code:
                continue
            key = code.lower()
            if key in seen_codes:
                continue
            seen_codes.add(key)
            self._single_options.append(opt)

        self._vars: list[tuple[SubtitleOption, tk.BooleanVar]] = []
        self._check_widgets: list[tuple[SubtitleOption, ttk.Checkbutton]] = []
        self._initial_langs = tuple(c.strip() for c in initial_langs if c.strip())

        self.win = tk.Toplevel(parent)
        self.win.title("Çoklu Altyazı Dili Seç (MP4 / MKV)")
        self.win.geometry("540x500")
        self.win.minsize(480, 420)
        self.win.configure(bg=palette.bg)
        self.win.transient(parent)  # type: ignore[call-overload]
        self.win.grab_set()
        self.win.protocol("WM_DELETE_WINDOW", self._on_cancel)

        self._build_ui()
        self._sync_primary_combo()

    def _build_ui(self) -> None:
        p = self.palette
        container = ttk.Frame(self.win, padding=14)
        container.pack(fill=tk.BOTH, expand=True)

        ttk.Label(
            container,
            text="İndirilecek / videoya gömülecek altyazı dillerini işaretleyin:",
            style="Heading.TLabel",
        ).pack(anchor=tk.W, pady=(0, 4))

        ttk.Label(
            container,
            text=(
                "• 1 dil işaretlerseniz yalnızca o altyazı indirilir.\n"
                "• 2+ dil işaretlerseniz seçili tüm diller (MP4 veya MKV içine çoklu iz olarak) eklenir."
            ),
            style="Muted.TLabel",
            justify=tk.LEFT,
        ).pack(anchor=tk.W, pady=(0, 8))

        # Hızlı dil arama kutusu (özellikle 150+ çeviri dili olan videolarda)
        search_row = ttk.Frame(container)
        search_row.pack(fill=tk.X, pady=(0, 6))
        ttk.Label(search_row, text="Dil Ara:").pack(side=tk.LEFT, padx=(0, 6))
        self.search_var = tk.StringVar()
        self.search_var.trace_add("write", lambda *_a: self._filter_list())
        ttk.Entry(search_row, textvariable=self.search_var).pack(
            side=tk.LEFT, fill=tk.X, expand=True
        )

        # Alt bileşenleri önce side=BOTTOM ile yerleştir ki asla kırpılmasın
        footer = ttk.Frame(container)
        footer.pack(side=tk.BOTTOM, fill=tk.X, pady=(6, 0))

        tk.Button(
            footer,
            text="İptal",
            command=self._on_cancel,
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
            footer,
            text="Seçimi Uygula",
            command=self._on_confirm,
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

        ttk.Label(
            container,
            text="Not: VLC / Akıllı Tahta'da gömülü altyazılar arasında tek tıkla dil değiştirilebilir.",
            style="Muted.TLabel",
            wraplength=500,
        ).pack(side=tk.BOTTOM, anchor=tk.W, pady=(0, 6))

        primary_row = ttk.Frame(container)
        primary_row.pack(side=tk.BOTTOM, fill=tk.X, pady=(6, 6))
        ttk.Label(primary_row, text="1. Altyazı (Varsayılan):").pack(side=tk.LEFT, padx=(0, 8))
        self.primary_var = tk.StringVar()
        self.primary_combo = ttk.Combobox(
            primary_row,
            textvariable=self.primary_var,
            state="readonly",
            width=28,
        )
        self.primary_combo.pack(side=tk.LEFT, fill=tk.X, expand=True)

        # Kaydırılabilir onay kutusu listesi
        list_outer = ttk.Frame(container, style="Card.TFrame")
        list_outer.pack(fill=tk.BOTH, expand=True, pady=(0, 4))

        self._canvas = tk.Canvas(
            list_outer,
            height=210,
            bg=p.surface,
            highlightthickness=1,
            highlightbackground=p.border,
        )
        vscroll = ttk.Scrollbar(list_outer, orient=tk.VERTICAL, command=self._canvas.yview)
        self._inner = ttk.Frame(self._canvas, style="Card.TFrame", padding=8)

        self._inner.bind(
            "<Configure>",
            lambda _e: self._canvas.configure(scrollregion=self._canvas.bbox("all")),
        )
        self._canvas.create_window((0, 0), window=self._inner, anchor="nw")
        self._canvas.configure(yscrollcommand=vscroll.set)

        self._canvas.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        vscroll.pack(side=tk.RIGHT, fill=tk.Y)

        def _on_mousewheel(event: tk.Event) -> None:
            try:
                num = getattr(event, "num", None)
                if num == 4:
                    self._canvas.yview_scroll(-1, "units")
                elif num == 5:
                    self._canvas.yview_scroll(1, "units")
                else:
                    delta = getattr(event, "delta", 0)
                    if delta:
                        step = int(-1 * (delta / 120)) if abs(delta) >= 120 else (-1 if delta > 0 else 1)
                        self._canvas.yview_scroll(step, "units")
            except tk.TclError:
                pass

        self.win.bind("<MouseWheel>", _on_mousewheel)
        self.win.bind("<Button-4>", _on_mousewheel)
        self.win.bind("<Button-5>", _on_mousewheel)

        initial_lower = {c.lower() for c in self._initial_langs}
        for opt in self._single_options:
            checked = opt.code.lower() in initial_lower
            var = tk.BooleanVar(value=checked)
            self._vars.append((opt, var))
            cb = ttk.Checkbutton(
                self._inner,
                text=opt.label,
                variable=var,
                command=self._sync_primary_combo,
            )
            cb.pack(anchor=tk.W, pady=2)
            self._check_widgets.append((opt, cb))

    def _filter_list(self) -> None:
        query = self.search_var.get().strip().lower()
        for opt, cb in self._check_widgets:
            matches = (
                not query
                or query in opt.label.lower()
                or query in opt.code.lower()
            )
            if matches:
                cb.pack(anchor=tk.W, pady=2)
            else:
                cb.pack_forget()
        self._canvas.yview_moveto(0.0)

    def _checked_codes(self) -> list[str]:
        return [opt.code for opt, var in self._vars if var.get()]

    def _sync_primary_combo(self) -> None:
        codes = self._checked_codes()
        self._display_to_code: dict[str, str] = {}
        displays: list[str] = []
        for code in codes:
            disp = _short_sub_display(code)
            self._display_to_code[disp] = code
            displays.append(disp)

        if not displays:
            self.primary_combo["values"] = ("(En az 1 dil seçin)",)
            self.primary_var.set("(En az 1 dil seçin)")
            return

        current = self.primary_var.get()
        self.primary_combo["values"] = tuple(displays)
        if current in self._display_to_code:
            self.primary_var.set(current)
            return
        if self._initial_langs:
            first_lower = self._initial_langs[0].lower()
            for code in codes:
                if code.lower() == first_lower:
                    disp = _short_sub_display(code)
                    if disp in self._display_to_code:
                        self.primary_var.set(disp)
                        return
        self.primary_var.set(displays[0])

    def _on_confirm(self) -> None:
        codes = self._checked_codes()
        if not codes:
            messagebox.showwarning(
                "Seçim Boş",
                "Lütfen en az bir altyazı dili işaretleyin.",
                parent=self.win,
            )
            return

        primary_code = self._display_to_code.get(self.primary_var.get(), codes[0])
        ordered = [primary_code] + [c for c in codes if c != primary_code]
        self.result = tuple(ordered)
        self.win.destroy()

    def _on_cancel(self) -> None:
        self.result = None
        self.win.destroy()

    def show(self) -> tuple[str, ...] | None:
        self.win.wait_window()
        return self.result
