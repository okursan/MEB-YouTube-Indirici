"""Standart Python logging yapılandırması (dönen dosya + UI kuyruk entegrasyonu)."""

from __future__ import annotations

import logging
from collections.abc import Callable
from logging.handlers import RotatingFileHandler
from pathlib import Path

from meb_ytd.infra.os_utils import strip_ansi


class CallbackLogHandler(logging.Handler):
    """Log kayıtlarını temizleyerek UI EventBus'a veya geri çağırmaya iletir."""

    def __init__(self, sink: Callable[[str], None]) -> None:
        super().__init__()
        self._sink = sink

    def emit(self, record: logging.LogRecord) -> None:
        try:
            message = strip_ansi(self.format(record))
            self._sink(message)
        except Exception:
            self.handleError(record)


def setup_logging(logs_dir: Path, ui_sink: Callable[[str], None] | None = None) -> logging.Logger:
    """Dönen dosya loglayıcı ve opsiyonel UI log akışını yapılandırır."""
    logs_dir.mkdir(parents=True, exist_ok=True)
    logger = logging.getLogger("meb_ytd")
    logger.setLevel(logging.INFO)
    logger.handlers.clear()
    logger.propagate = False

    file_handler = RotatingFileHandler(
        logs_dir / "meb_ytd.log",
        maxBytes=2 * 1024 * 1024,
        backupCount=3,
        encoding="utf-8",
    )
    file_handler.setFormatter(
        logging.Formatter("%(asctime)s [%(levelname)s] %(name)s: %(message)s")
    )
    logger.addHandler(file_handler)

    if ui_sink is not None:
        ui_handler = CallbackLogHandler(ui_sink)
        ui_handler.setFormatter(logging.Formatter("%(message)s"))
        logger.addHandler(ui_handler)

    return logger
