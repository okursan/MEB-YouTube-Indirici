"""SQLite tabanlı kalıcı indirme kuyruğu deposu."""

from __future__ import annotations

import json
import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import asdict
from pathlib import Path

from meb_ytd.domain.models import (
    ClipCutMode,
    ClipRange,
    DownloadMode,
    MediaFormat,
    OutputFormat,
    QueueItem,
    QueueStatus,
    VideoProfile,
    resolve_output_format,
)


def _serialize_clip(clip: ClipRange | None) -> str:
    if clip is None:
        return ""
    return json.dumps({"start": clip.start_seconds, "end": clip.end_seconds})


def _deserialize_clip(raw: str) -> ClipRange | None:
    if not raw:
        return None
    try:
        data = json.loads(raw)
        return ClipRange(start_seconds=int(data["start"]), end_seconds=int(data["end"]))
    except Exception:
        return None


def _serialize_format(fmt: MediaFormat | None) -> str:
    if fmt is None:
        return ""
    payload = asdict(fmt)
    payload["mode"] = fmt.mode.value
    return json.dumps(payload, ensure_ascii=False)


def _deserialize_format(raw: str) -> MediaFormat | None:
    if not raw:
        return None
    try:
        data = json.loads(raw)
        mode = DownloadMode(data["mode"])
        return MediaFormat(
            label=str(data["label"]),
            mode=mode,
            format_selector=str(data["format_selector"]),
            bitrate=data.get("bitrate"),
            height=data.get("height"),
            fps=data.get("fps"),
            ext=str(data.get("ext") or ""),
            vcodec=str(data.get("vcodec") or ""),
            acodec=str(data.get("acodec") or ""),
            filesize_bytes=data.get("filesize_bytes"),
            format_id=str(data.get("format_id") or ""),
            language=str(data.get("language") or ""),
            format_note=str(data.get("format_note") or ""),
        )
    except Exception:
        return None


class QueueStore:
    """Toplu indirme kuyruğunu uygulama kapanışları arasında SQLite veritabanında saklar."""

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
                CREATE TABLE IF NOT EXISTS download_queue (
                    position INTEGER NOT NULL,
                    item_id TEXT PRIMARY KEY,
                    url TEXT NOT NULL,
                    title TEXT NOT NULL,
                    mode TEXT NOT NULL,
                    output_format TEXT NOT NULL DEFAULT '',
                    quality_label TEXT NOT NULL,
                    profile TEXT NOT NULL DEFAULT 'standard',
                    status TEXT NOT NULL,
                    error_message TEXT NOT NULL,
                    audio_langs TEXT NOT NULL DEFAULT '',
                    multi_audio INTEGER NOT NULL DEFAULT 0,
                    download_subtitles INTEGER NOT NULL,
                    embed_subtitles INTEGER NOT NULL,
                    subtitle_langs TEXT NOT NULL,
                    include_auto_subtitles INTEGER NOT NULL,
                    clip_range_json TEXT NOT NULL,
                    clip_cut_mode TEXT NOT NULL,
                    selected_format_json TEXT NOT NULL
                )
                """
            )
            cols = {
                row["name"]
                for row in conn.execute("PRAGMA table_info(download_queue)").fetchall()
            }
            if "profile" not in cols:
                conn.execute(
                    "ALTER TABLE download_queue ADD COLUMN profile TEXT NOT NULL DEFAULT 'standard'"
                )
            if "audio_langs" not in cols:
                conn.execute(
                    "ALTER TABLE download_queue ADD COLUMN audio_langs TEXT NOT NULL DEFAULT ''"
                )
            if "multi_audio" not in cols:
                conn.execute(
                    "ALTER TABLE download_queue ADD COLUMN multi_audio INTEGER NOT NULL DEFAULT 0"
                )
            if "output_format" not in cols:
                conn.execute(
                    "ALTER TABLE download_queue ADD COLUMN output_format TEXT NOT NULL DEFAULT ''"
                )

    def save_all(self, items: list[QueueItem]) -> None:
        """Kuyruğun güncel sırasını ve durumunu atomik olarak diske kaydeder."""
        with self._connect() as conn:
            conn.execute("DELETE FROM download_queue")
            for pos, item in enumerate(items):
                conn.execute(
                    """
                    INSERT INTO download_queue (
                        position, item_id, url, title, mode, output_format, quality_label, profile,
                        status, error_message, audio_langs, multi_audio,
                        download_subtitles, embed_subtitles,
                        subtitle_langs, include_auto_subtitles, clip_range_json,
                        clip_cut_mode, selected_format_json
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        pos,
                        item.item_id,
                        item.url,
                        item.title,
                        item.mode.value,
                        item.effective_output_format.value,
                        item.quality_label,
                        item.profile.value,
                        item.status.value,
                        item.error_message,
                        "+".join(item.audio_langs),
                        1 if item.multi_audio else 0,
                        1 if item.download_subtitles else 0,
                        1 if item.embed_subtitles else 0,
                        ",".join(item.subtitle_langs),
                        1 if item.include_auto_subtitles else 0,
                        _serialize_clip(item.clip_range),
                        item.clip_cut_mode.value,
                        _serialize_format(item.selected_format),
                    ),
                )

    def load_all(self, *, recover_downloading: bool = True) -> list[QueueItem]:
        """Kaydedilmiş kuyruğu sırasıyla yükler; yarım kalan 'İndiriliyor' öğelerini kurtarır."""
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT * FROM download_queue ORDER BY position ASC"
            ).fetchall()

        items: list[QueueItem] = []
        for row in rows:
            try:
                mode = DownloadMode(row["mode"])
            except ValueError:
                mode = DownloadMode.MP4
            try:
                profile = VideoProfile(row["profile"])
            except (ValueError, KeyError, IndexError):
                profile = VideoProfile.STANDARD
            try:
                status = QueueStatus(row["status"])
            except ValueError:
                status = QueueStatus.PENDING
            if recover_downloading and status == QueueStatus.DOWNLOADING:
                status = QueueStatus.PENDING
            try:
                cut_mode = ClipCutMode(row["clip_cut_mode"])
            except ValueError:
                cut_mode = ClipCutMode.ACCURATE_H264

            langs = tuple(
                part.strip() for part in str(row["subtitle_langs"] or "").split(",") if part.strip()
            )
            row_cols = set(row.keys())
            raw_out_fmt = str(row["output_format"] or "").strip().lower() if "output_format" in row_cols else ""
            try:
                out_fmt = OutputFormat(raw_out_fmt) if raw_out_fmt else resolve_output_format(mode)
            except ValueError:
                out_fmt = resolve_output_format(mode)
            raw_audio = str(row["audio_langs"] or "") if "audio_langs" in row_cols else ""
            audio_langs = tuple(
                part.strip().lower() for part in raw_audio.replace(",", "+").split("+") if part.strip()
            )
            multi_audio = (
                bool(row["multi_audio"])
                if "multi_audio" in row_cols
                else (len(audio_langs) >= 2)
            )
            items.append(
                QueueItem(
                    item_id=str(row["item_id"]),
                    url=str(row["url"]),
                    title=str(row["title"]),
                    mode=mode,
                    quality_label=str(row["quality_label"]),
                    profile=profile,
                    status=status,
                    error_message=str(row["error_message"] or ""),
                    audio_langs=audio_langs,
                    multi_audio=multi_audio,
                    download_subtitles=bool(row["download_subtitles"]),
                    embed_subtitles=bool(row["embed_subtitles"]),
                    subtitle_langs=langs,
                    include_auto_subtitles=bool(row["include_auto_subtitles"]),
                    clip_range=_deserialize_clip(str(row["clip_range_json"] or "")),
                    clip_cut_mode=cut_mode,
                    selected_format=_deserialize_format(str(row["selected_format_json"] or "")),
                    output_format=out_fmt,
                )
            )
        return items

    def clear(self) -> None:
        with self._connect() as conn:
            conn.execute("DELETE FROM download_queue")
