"""Worker thread'lerden UI ana thread'ine tip güvenli, thread-safe olay veri yolu."""

from __future__ import annotations

import queue
from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True)
class UiEvent:
    """Arka plan thread'lerinin UI kuyruğuna bıraktığı tekil olay."""

    kind: str
    payload: Any = None


class EventBus:
    """Thread-safe queue.Queue tabanlı olay yöneticisi."""

    def __init__(self) -> None:
        self._queue: queue.Queue[UiEvent] = queue.Queue()

    def publish(self, kind: str, payload: Any = None) -> None:
        self._queue.put(UiEvent(kind=kind, payload=payload))

    def drain(self, max_items: int = 100) -> list[UiEvent]:
        events: list[UiEvent] = []
        for _ in range(max_items):
            try:
                events.append(self._queue.get_nowait())
            except queue.Empty:
                break
        return events

    def clear(self) -> None:
        self.drain(max_items=10_000)
