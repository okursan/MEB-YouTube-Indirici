"""SQLite tabanlı kalıcı indirme geçmişi deposu."""

from __future__ import annotations

import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

from meb_ytd.domain.models import HistoryEntry, extract_youtube_video_id


class HistoryStore:
    """İndirilen video ve seslerin geçmişini yerel SQLite veritabanında tutar."""

    def __init__(self, db_path: Path) -> None:
        self.db_path = db_path
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._init_schema()

    @contextmanager
    def _connect(self) -> Iterator[sqlite3.Connection]:
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        try:
            with conn:
                yield conn
        finally:
            conn.close()

    def _init_schema(self) -> None:
        with self._connect() as conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS download_history (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    url TEXT NOT NULL,
                    title TEXT NOT NULL,
                    mode TEXT NOT NULL,
                    quality TEXT NOT NULL,
                    output_path TEXT NOT NULL,
                    status TEXT NOT NULL,
                    created_at TEXT NOT NULL
                )
                """
            )
            conn.execute(
                "CREATE INDEX IF NOT EXISTS idx_history_url ON download_history(url)"
            )

    def add(self, entry: HistoryEntry) -> int:
        with self._connect() as conn:
            cursor = conn.execute(
                """
                INSERT INTO download_history
                    (url, title, mode, quality, output_path, status, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    entry.url,
                    entry.title,
                    entry.mode,
                    entry.quality,
                    entry.output_path,
                    entry.status,
                    entry.created_at,
                ),
            )
            return int(cursor.lastrowid or 0)

    def list_recent(self, limit: int = 100, query: str = "") -> list[HistoryEntry]:
        q = query.strip().lower()
        with self._connect() as conn:
            if q:
                like = f"%{q}%"
                rows = conn.execute(
                    """
                    SELECT id, url, title, mode, quality, output_path, status, created_at
                    FROM download_history
                    WHERE lower(title) LIKE ? OR lower(url) LIKE ? OR lower(mode) LIKE ?
                    ORDER BY id DESC
                    LIMIT ?
                    """,
                    (like, like, like, limit),
                ).fetchall()
            else:
                rows = conn.execute(
                    """
                    SELECT id, url, title, mode, quality, output_path, status, created_at
                    FROM download_history
                    ORDER BY id DESC
                    LIMIT ?
                    """,
                    (limit,),
                ).fetchall()

        return [
            HistoryEntry(
                entry_id=row["id"],
                url=row["url"],
                title=row["title"],
                mode=row["mode"],
                quality=row["quality"],
                output_path=row["output_path"],
                status=row["status"],
                created_at=row["created_at"],
            )
            for row in rows
        ]

    def has_downloaded(self, url: str) -> bool:
        video_id = extract_youtube_video_id(url)
        with self._connect() as conn:
            row = conn.execute(
                "SELECT 1 FROM download_history WHERE url = ? AND status = 'Tamamlandı' LIMIT 1",
                (url,),
            ).fetchone()
            if row is not None:
                return True

            if not video_id:
                return False

            candidates = conn.execute(
                "SELECT url FROM download_history WHERE status = 'Tamamlandı' AND url LIKE ?",
                (f"%{video_id}%",),
            ).fetchall()
            return any(extract_youtube_video_id(r["url"]) == video_id for r in candidates)

    def delete(self, entry_id: int) -> None:
        with self._connect() as conn:
            conn.execute("DELETE FROM download_history WHERE id = ?", (entry_id,))

    def clear_all(self) -> None:
        with self._connect() as conn:
            conn.execute("DELETE FROM download_history")
