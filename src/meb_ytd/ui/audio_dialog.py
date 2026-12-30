"""Tek veya çoklu ses / dublaj dili seçimi için modal onay kutusu diyaloğu."""

from __future__ import annotations

import tkinter as tk
from tkinter import messagebox, ttk

from meb_ytd.core.format_parser import get_language_display_name
from meb_ytd.domain.models import AudioTrackOption
from meb_ytd.ui.theme import ThemePalette


def _clean_choice_label(opt: AudioTrackOption) -> str:
    if opt.code == "orig":
        return "Orijinal Ses [orig]"
    return opt.label


def _short_lang_display(code: str) -> str:
    lower = (code or "").strip().lower()
    if lower == "orig":
        return "Orijinal Ses [orig]"
    if lower.endswith("-desc"):
        base = lower[: -len("-desc")]
        return f"{get_language_display_name(base)} (Betimleme) [{lower}]"
    return f"{get_language_display_name(lower)} [{lower}]"


class AudioMultiSelectDialog:
    """
    Kullanıcının tek MP4 dosyasına gömmek istediği bir veya birden fazla dublaj dilini
    (ve 1. sıradaki varsayılan ses izini) seçmesini sağlayan pencere.
    """

    def __init__(
        self,
        parent: tk.Misc,
        options: tuple[AudioTrackOption, ...],
        initial_langs: tuple[str, ...],
        palette: ThemePalette,
    ) -> None:
        self.parent = parent
        self.palette = palette
        self.result: tuple[str, ...] | None = None

        # Yalnızca tekil dil seçeneklerini (default ve önceden birleştirilmiş multi hariç) listele
        self._single_options: list[AudioTrackOption] = [
            opt for opt in options if opt.code and not opt.is_multi and opt.source != "default"
        ]
        self._vars: list[tuple[AudioTrackOption, tk.BooleanVar]] = []

        self.win = tk.Toplevel(parent)
        self.win.title("Çoklu Ses / Dublaj Dili Seç")
        self.win.geometry("520x460")
        self.win.minsize(470, 400)
        self.win.configure(bg=palette.bg)
        self.win.transient(parent)  # type: ignore[call-overload]
        self.win.grab_set()
        self.win.protocol("WM_DELETE_WINDOW", self._on_cancel)

        self._initial_langs = tuple(c.strip().lower() for c in initial_langs if c.strip())
        self._build_ui()
        self._sync_primary_combo()

    def _build_ui(self) -> None:
        p = self.palette
        container = ttk.Frame(self.win, padding=14)
        container.pack(fill=tk.BOTH, expand=True)

        ttk.Label(
            container,
            text="MP4 dosyasına eklenecek ses / dublaj dillerini işaretleyin:",
            style="Heading.TLabel",
        ).pack(anchor=tk.W, pady=(0, 6))

        ttk.Label(
            container,
            text=(
                "• 1 dil işaretlerseniz yalnızca o dublaj indirilir.\n"
                "• 2 veya daha fazla dil işaretlerseniz tüm seçili ses izleri aynı MP4 içine gömülür."
            ),
            style="Muted.TLabel",
            justify=tk.LEFT,
        ).pack(anchor=tk.W, pady=(0, 8))

        # Alt butonları önce yerleştir ki pencere küçülse bile asla kırpılmasın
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
            text="Not: VLC / Akıllı Tahta'da ses izleri arasında geçiş yapılabilir; PowerPoint 1. izi çalar.",
            style="Muted.TLabel",
            wraplength=480,
        ).pack(side=tk.BOTTOM, anchor=tk.W, pady=(0, 6))

        # Birincil (1. sıradaki) ses izi seçimi
        primary_row = ttk.Frame(container)
        primary_row.pack(side=tk.BOTTOM, fill=tk.X, pady=(6, 6))
        ttk.Label(primary_row, text="1. Ses İzi (Varsayılan / PowerPoint):").pack(
            side=tk.LEFT, padx=(0, 8)
        )
        self.primary_var = tk.StringVar()
        self.primary_combo = ttk.Combobox(
            primary_row,
            textvariable=self.primary_var,
            state="readonly",
            width=26,
        )
        self.primary_combo.pack(side=tk.LEFT, fill=tk.X, expand=True)

        # Kaydırılabilir onay kutusu listesi
        list_outer = ttk.Frame(container, style="Card.TFrame")
        list_outer.pack(fill=tk.BOTH, expand=True, pady=(0, 4))

        canvas = tk.Canvas(
            list_outer,
            height=175,
            bg=p.surface,
            highlightthickness=1,
            highlightbackground=p.border,
        )
        vscroll = ttk.Scrollbar(list_outer, orient=tk.VERTICAL, command=canvas.yview)
        inner = ttk.Frame(canvas, style="Card.TFrame", padding=8)

        inner.bind(
            "<Configure>",
            lambda _e: canvas.configure(scrollregion=canvas.bbox("all")),
        )
        canvas.create_window((0, 0), window=inner, anchor="nw")
        canvas.configure(yscrollcommand=vscroll.set)

        canvas.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        vscroll.pack(side=tk.RIGHT, fill=tk.Y)

        def _on_mousewheel(event: tk.Event) -> None:
            try:
                num = getattr(event, "num", None)
                if num == 4:
                    canvas.yview_scroll(-1, "units")
                elif num == 5:
                    canvas.yview_scroll(1, "units")
                else:
                    delta = getattr(event, "delta", 0)
                    if delta:
                        step = int(-1 * (delta / 120)) if abs(delta) >= 120 else (-1 if delta > 0 else 1)
                        canvas.yview_scroll(step, "units")
            except tk.TclError:
                pass

        self.win.bind("<MouseWheel>", _on_mousewheel)
        self.win.bind("<Button-4>", _on_mousewheel)
        self.win.bind("<Button-5>", _on_mousewheel)

        initial_set = set(self._initial_langs)
        for opt in self._single_options:
            checked = opt.code.lower() in initial_set
            var = tk.BooleanVar(value=checked)
            self._vars.append((opt, var))
            ttk.Checkbutton(
                inner,
                text=_clean_choice_label(opt),
                variable=var,
                command=self._sync_primary_combo,
            ).pack(anchor=tk.W, pady=2)

    def _checked_codes(self) -> list[str]:
        return [opt.code.lower() for opt, var in self._vars if var.get()]

    def _sync_primary_combo(self) -> None:
        codes = self._checked_codes()
        self._display_to_code: dict[str, str] = {}
        displays: list[str] = []
        for code in codes:
            disp = _short_lang_display(code)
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
        if self._initial_langs and self._initial_langs[0] in codes:
            first_disp = _short_lang_display(self._initial_langs[0])
            if first_disp in self._display_to_code:
                self.primary_var.set(first_disp)
                return
        self.primary_var.set(displays[0])

    def _on_confirm(self) -> None:
        codes = self._checked_codes()
        if not codes:
            messagebox.showwarning(
                "Seçim Boş",
                "Lütfen en az bir ses / dublaj dili işaretleyin.",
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
