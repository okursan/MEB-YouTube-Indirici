"""SQLite WAL modu, iş parçacığı kilidi ve Türkçe küçük harf yardımcıları."""

from __future__ import annotations

import sqlite3
import threading
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

_LOCK_GUARD = threading.Lock()
_DB_LOCKS: dict[Path, threading.RLock] = {}
_WAL_INITIALIZED: set[Path] = set()


def _get_db_lock(db_path: Path) -> threading.RLock:
    resolved = db_path.resolve()
    with _LOCK_GUARD:
        lock = _DB_LOCKS.get(resolved)
        if lock is None:
            lock = threading.RLock()
            _DB_LOCKS[resolved] = lock
        return lock


def turkish_lower(text: str | None) -> str:
    """Türkçe I/ı ve İ/i dönüşümlerini doğru yapan küçük harf fonksiyonu."""
    return (text or "").replace("I", "ı").replace("İ", "i").lower()


@contextmanager
def open_sqlite_connection(db_path: Path, *, timeout: float = 10.0) -> Iterator[sqlite3.Connection]:
    """Paylaşılan SQLite veritabanına WAL modu, busy_timeout ve süreç-içi kilitle bağlanır."""
    resolved = db_path.resolve()
    lock = _get_db_lock(resolved)
    with lock:
        needs_wal = resolved not in _WAL_INITIALIZED or not db_path.exists()
        conn = sqlite3.connect(db_path, timeout=timeout)
        conn.row_factory = sqlite3.Row
        try:
            conn.execute("PRAGMA busy_timeout = 5000")
            if needs_wal:
                conn.execute("PRAGMA journal_mode = WAL").fetchone()
                conn.execute("PRAGMA synchronous = NORMAL")
                _WAL_INITIALIZED.add(resolved)
            with conn:
                yield conn
        finally:
            conn.close()
