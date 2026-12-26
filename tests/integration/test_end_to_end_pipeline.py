"""Uçtan uca önizleme -> indirme -> geçmiş kaydı -> tekrar kontrolü entegrasyon testi."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from meb_ytd.config import AppPaths
from meb_ytd.core.cookie_providers import AuthContext
from meb_ytd.core.downloader import DownloaderService
from meb_ytd.domain.models import (
    DownloadMode,
    DownloadRequest,
    HistoryEntry,
    ProgressInfo,
    VideoProfile,
)
from meb_ytd.infra.history_store import HistoryStore
from tests.fixtures.sample_info import SAMPLE_VIDEO_INFO


class _StrategyStub:
    def __init__(self, name: str) -> None:
        self.name = name

    def is_available(self) -> bool:
        return True

    def acquire(self, url: str, ignore_ssl_errors: bool = True, cancel_event=None) -> AuthContext:
        return AuthContext(name=self.name)


class _EndToEndYdl:
    def __init__(self, options: dict) -> None:
        self.options = options

    def __enter__(self):
        return self

    def __exit__(self, *_args):
        return False

    def extract_info(self, url: str, download: bool = False):
        if download:
            hooks = self.options.get("progress_hooks") or []
            for hook in hooks:
                hook(
                    {
                        "status": "downloading",
                        "downloaded_bytes": 500,
                        "total_bytes": 1000,
                        "_speed_str": "2.4MiB/s",
                        "_eta_str": "00:10",
                    }
                )
                hook({"status": "finished", "filename": str(Path(self.options["outtmpl"]).parent / "ders.mp4")})
        return SAMPLE_VIDEO_INFO


class TestEndToEndPipeline(unittest.TestCase):
    def test_preview_download_progress_and_history_flow(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            paths = AppPaths.resolve(base_dir=Path(tmp), force_portable=True)
            paths.ensure_directories()

            history = HistoryStore(paths.history_db)
            service = DownloaderService(
                paths,
                ydl_factory=_EndToEndYdl,
                strategies_factory=lambda _pref: [_StrategyStub("Çerezsiz varsayılan istemci")],
                progress_throttle_seconds=0.0,
            )

            url = "https://www.youtube.com/watch?v=dQw4w9WgXcQ"
            preview = service.fetch_preview(url)
            chosen_fmt = preview.video_formats[0]

            progress_events: list[ProgressInfo] = []
            req = DownloadRequest(
                url=url,
                output_dir=paths.default_downloads_dir,
                mode=DownloadMode.MP4,
                selected_label=chosen_fmt.label,
                selected_format=chosen_fmt,
                profile=VideoProfile.SMARTBOARD_H264,
            )
            result = service.download(req, progress_cb=progress_events.append)

            self.assertEqual(result.title, SAMPLE_VIDEO_INFO["title"])
            self.assertGreaterEqual(len(progress_events), 2)
            self.assertEqual(progress_events[-1].percent, 100.0)

            history.add(
                HistoryEntry(
                    entry_id=None,
                    url=result.url,
                    title=result.title,
                    mode=result.mode.value.upper(),
                    quality=result.quality_label,
                    output_path=str(result.output_file),
                    status="Tamamlandı",
                )
            )
            self.assertTrue(history.has_downloaded(url))
            recent = history.list_recent()
            self.assertEqual(len(recent), 1)
            self.assertEqual(recent[0].title, SAMPLE_VIDEO_INFO["title"])


if __name__ == "__main__":
    unittest.main()
