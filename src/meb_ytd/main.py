"""Uygulama başlangıç (Composition Root / Dependency Injection) modülü."""

from __future__ import annotations

import tkinter as tk

from meb_ytd.config import AppPaths
from meb_ytd.core.app_updater import AppUpdater
from meb_ytd.core.diagnostics import SystemDiagnostics
from meb_ytd.core.downloader import DownloaderService
from meb_ytd.core.engine_manager import EngineManager
from meb_ytd.infra.history_store import HistoryStore
from meb_ytd.infra.http_client import HttpClient, configure_global_ssl
from meb_ytd.infra.logging_cfg import setup_logging
from meb_ytd.infra.os_utils import enable_windows_dpi_awareness
from meb_ytd.infra.queue_store import QueueStore
from meb_ytd.infra.settings_store import SettingsStore
from meb_ytd.ui.app import YouTubeDownloaderApp
from meb_ytd.ui.event_bus import EventBus


def main() -> None:
    """Bağımlılıkları birleştirir ve Windows masaüstü uygulamasını başlatır."""
    enable_windows_dpi_awareness()

    paths = AppPaths.resolve()
    paths.ensure_directories()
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


if __name__ == "__main__":
    main()
