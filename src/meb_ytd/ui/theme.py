"""Aydınlık ve koyu tema paletleri ile modern ttk stil yöneticisi."""

from __future__ import annotations

import contextlib
from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True)
class ThemePalette:
    name: str
    bg: str
    surface: str
    surface_alt: str
    border: str
    fg: str
    fg_muted: str
    accent: str
    accent_hover: str
    success: str
    success_hover: str
    warning: str
    warning_hover: str
    danger: str
    danger_hover: str
    disabled_bg: str
    log_bg: str
    log_fg: str


LIGHT_PALETTE = ThemePalette(
    name="light",
    bg="#F4F6F9",
    surface="#FFFFFF",
    surface_alt="#EAEFF5",
    border="#D5DCE6",
    fg="#0F172A",
    fg_muted="#475569",
    accent="#1D4ED8",
    accent_hover="#1E40AF",
    success="#15803D",
    success_hover="#166534",
    warning="#C2410C",
    warning_hover="#9A3412",
    danger="#B91C1C",
    danger_hover="#991B1B",
    disabled_bg="#94A3B8",
    log_bg="#0F172A",
    log_fg="#E2E8F0",
)

DARK_PALETTE = ThemePalette(
    name="dark",
    bg="#0F172A",
    surface="#1E293B",
    surface_alt="#273549",
    border="#334155",
    fg="#F1F5F9",
    fg_muted="#94A3B8",
    accent="#3B82F6",
    accent_hover="#2563EB",
    success="#22C55E",
    success_hover="#16A34A",
    warning="#EA580C",
    warning_hover="#C2410C",
    danger="#EF4444",
    danger_hover="#DC2626",
    disabled_bg="#475569",
    log_bg="#020617",
    log_fg="#CBD5E1",
)


def get_palette(theme_name: str) -> ThemePalette:
    return DARK_PALETTE if (theme_name or "").lower() == "dark" else LIGHT_PALETTE


def apply_ttk_theme(root: Any, palette: ThemePalette) -> None:
    """Tkinter ttk bileşenlerine seçili paleti uygular."""
    from tkinter import ttk

    style = ttk.Style(root)
    with contextlib.suppress(Exception):
        style.theme_use("clam")

    root.configure(bg=palette.bg)

    style.configure(".", background=palette.bg, foreground=palette.fg, font=("Segoe UI", 9))
    style.configure("TFrame", background=palette.bg)
    style.configure("Card.TFrame", background=palette.surface, relief="flat")
    style.configure("TLabel", background=palette.bg, foreground=palette.fg)
    style.configure("Card.TLabel", background=palette.surface, foreground=palette.fg)
    style.configure("Muted.TLabel", background=palette.bg, foreground=palette.fg_muted, font=("Segoe UI", 8))
    style.configure("CardMuted.TLabel", background=palette.surface, foreground=palette.fg_muted, font=("Segoe UI", 8))
    style.configure("Heading.TLabel", background=palette.bg, foreground=palette.fg, font=("Segoe UI", 11, "bold"))
    style.configure("CardHeading.TLabel", background=palette.surface, foreground=palette.fg, font=("Segoe UI", 10, "bold"))

    style.configure("TLabelframe", background=palette.surface, bordercolor=palette.border, relief="solid")
    style.configure(
        "TLabelframe.Label",
        background=palette.surface,
        foreground=palette.fg,
        font=("Segoe UI", 9, "bold"),
    )

    style.configure("TNotebook", background=palette.bg, borderwidth=0)
    style.configure(
        "TNotebook.Tab",
        background=palette.surface_alt,
        foreground=palette.fg_muted,
        padding=(14, 7),
        font=("Segoe UI", 9, "bold"),
    )
    style.map(
        "TNotebook.Tab",
        background=[("selected", palette.surface)],
        foreground=[("selected", palette.accent)],
    )

    style.configure("TRadiobutton", background=palette.surface, foreground=palette.fg)
    style.configure("TCheckbutton", background=palette.surface, foreground=palette.fg)

    style.configure(
        "TEntry",
        fieldbackground=palette.surface,
        foreground=palette.fg,
        bordercolor=palette.border,
        insertcolor=palette.fg,
    )
    style.map(
        "TEntry",
        fieldbackground=[("readonly", palette.surface_alt)],
        foreground=[("readonly", palette.fg)],
    )
    style.configure(
        "TCombobox",
        fieldbackground=palette.surface,
        background=palette.surface_alt,
        foreground=palette.fg,
        arrowcolor=palette.fg,
        bordercolor=palette.border,
    )
    style.map(
        "TCombobox",
        fieldbackground=[("readonly", palette.surface), ("disabled", palette.surface_alt)],
        foreground=[("readonly", palette.fg), ("disabled", palette.fg_muted)],
        selectbackground=[("readonly", palette.surface)],
        selectforeground=[("readonly", palette.fg)],
    )
    style.configure(
        "TButton",
        background=palette.surface_alt,
        foreground=palette.fg,
        bordercolor=palette.border,
    )
    style.map(
        "TButton",
        background=[("active", palette.border)],
        foreground=[("disabled", palette.fg_muted)],
    )
    style.configure(
        "Treeview",
        background=palette.surface,
        fieldbackground=palette.surface,
        foreground=palette.fg,
        rowheight=26,
        bordercolor=palette.border,
    )
    style.configure(
        "Treeview.Heading",
        background=palette.surface_alt,
        foreground=palette.fg,
        font=("Segoe UI", 9, "bold"),
    )
    style.configure(
        "Horizontal.TProgressbar",
        background=palette.accent,
        troughcolor=palette.surface_alt,
        bordercolor=palette.border,
    )
