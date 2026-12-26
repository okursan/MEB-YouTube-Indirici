"""Sekme arayüz bileşenlerini oluşturan modüler UI paketi."""

from __future__ import annotations

from meb_ytd.ui.tabs.downloader_tab import build_downloader_tab
from meb_ytd.ui.tabs.history_tab import build_history_tab
from meb_ytd.ui.tabs.queue_tab import build_queue_tab
from meb_ytd.ui.tabs.settings_tab import build_settings_tab

__all__ = [
    "build_downloader_tab",
    "build_queue_tab",
    "build_history_tab",
    "build_settings_tab",
]
