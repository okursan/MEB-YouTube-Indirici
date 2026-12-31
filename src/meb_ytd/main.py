"""Uygulama başlangıç (Composition Root / Dependency Injection) modülü."""

from __future__ import annotations

import contextlib
import logging
import tempfile
import tkinter as tk
import traceback
from pathlib import Path
from tkinter import messagebox

from meb_ytd.config import AppPaths
from meb_ytd.core.app_updater import AppUpdater
from meb_ytd.core.diagnostics import SystemDiagnostics
from meb_ytd.core.downloader import DownloaderService
from meb_ytd.core.engine_manager import EngineManager
from meb_ytd.infra.history_store import HistoryStore
from meb_ytd.infra.http_client import HttpClient, configure_global_ssl
from meb_ytd.infra.logging_cfg import setup_logging
from meb_ytd.infra.os_utils import (
    enable_windows_dpi_awareness,
    enable_windows_silent_error_mode,
)
from meb_ytd.infra.queue_store import QueueStore
from meb_ytd.infra.settings_store import SettingsStore
from meb_ytd.ui.app import YouTubeDownloaderApp
from meb_ytd.ui.event_bus import EventBus


def _show_startup_crash_dialog(exc: BaseException, logs_dir: Path | None) -> None:
    """Penceresiz (console=False) EXE başlangıç hatalarını loglar ve kullanıcıya gösterir."""
    tb_text = traceback.format_exc()
    logging.getLogger("meb_ytd").exception("Uygulama başlatılırken kritik hata oluştu: %s", exc)
    crash_dir = logs_dir or Path(tempfile.gettempdir())
    crash_log = crash_dir / "meb_ytd_crash.log"
    with contextlib.suppress(OSError):
        crash_dir.mkdir(parents=True, exist_ok=True)
        crash_log.write_text(tb_text, encoding="utf-8")

    with contextlib.suppress(Exception):
        err_root = tk.Tk()
        try:
            err_root.withdraw()
            messagebox.showerror(
                "Başlatma Hatası",
                f"Uygulama başlatılırken beklenmeyen bir hata oluştu:\n\n{exc}\n\n"
                f"Ayrıntılı kayıt: {crash_log}",
            )
        finally:
            with contextlib.suppress(Exception):
                err_root.destroy()


def main() -> None:
    """Bağımlılıkları birleştirir ve Windows masaüstü uygulamasını başlatır."""
    logs_dir: Path | None = None
    try:
        enable_windows_dpi_awareness()
        enable_windows_silent_error_mode()

        paths = AppPaths.resolve()
        paths.ensure_directories()
        logs_dir = paths.logs_dir
        paths.inject_bin_into_path()

        event_bus = EventBus()
        setup_logging(paths.logs_dir, ui_sink=lambda msg: event_bus.publish("log", msg))

        settings_store = SettingsStore(paths.settings_file, paths.default_downloads_dir)
        initial_settings = settings_store.load()
        configure_global_ssl(initial_settings.meb_ssl_bypass)

        history_store = HistoryStore(paths.history_db)
        queue_store = QueueStore(paths.history_db)
        http_client = HttpClient(
            ignore_ssl_errors=initial_settings.meb_ssl_bypass,
            proxy_url=initial_settings.proxy_url,
        )
        engine_manager = EngineManager(paths=paths, http_client=http_client)
        app_updater = AppUpdater(paths=paths, http_client=http_client)
        downloader = DownloaderService(paths=paths)
        diagnostics = SystemDiagnostics(paths=paths, http_client=http_client)

        root = tk.Tk()
        YouTubeDownloaderApp(
            root,
            paths=paths,
            settings_store=settings_store,
            history_store=history_store,
            queue_store=queue_store,
            http_client=http_client,
            engine_manager=engine_manager,
            app_updater=app_updater,
            downloader=downloader,
            diagnostics=diagnostics,
            event_bus=event_bus,
        )
        root.mainloop()
    except Exception as exc:
        _show_startup_crash_dialog(exc, logs_dir)
        raise


if __name__ == "__main__":
    main()
