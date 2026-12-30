"""SettingsStore, HistoryStore ve AppPaths birim testleri."""

from __future__ import annotations

import json
import os
import sqlite3
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from meb_ytd.config import AppPaths
from meb_ytd.domain.models import (
    AppSettings,
    ClipCutMode,
    ClipRange,
    DownloadMode,
    HistoryEntry,
    MediaFormat,
    OutputFormat,
    QueueItem,
    QueueStatus,
    VideoProfile,
)
from meb_ytd.infra.history_store import HistoryStore
from meb_ytd.infra.queue_store import QueueStore
from meb_ytd.infra.settings_store import SettingsStore


class TestSettingsAndHistory(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def test_settings_store_roundtrip_and_corrupt_recovery(self) -> None:
        settings_path = self.root / "settings.json"
        default_dl = self.root / "Indirilenler"
        store = SettingsStore(settings_path, default_dl)

        loaded = store.load()
        self.assertEqual(loaded.output_dir, str(default_dl))
        self.assertTrue(loaded.meb_ssl_bypass)
        self.assertEqual(loaded.last_seen_release_notes_version, "")

        custom = AppSettings(
            output_dir=str(self.root / "Dersler"),
            default_output_format="mkv",
            theme="dark",
            meb_ssl_bypass=False,
            browser_cookies="edge",
            clipboard_watch=True,
            default_audio_lang="tr+orig",
            last_seen_release_notes_version="2.2.3",
        )
        store.save(custom)
        reloaded = store.load()
        self.assertEqual(reloaded.default_output_format, "mkv")
        self.assertEqual(reloaded.theme, "dark")
        self.assertFalse(reloaded.meb_ssl_bypass)
        self.assertEqual(reloaded.browser_cookies, "edge")
        self.assertTrue(reloaded.clipboard_watch)
        self.assertEqual(reloaded.default_audio_lang, "tr+orig")
        self.assertEqual(reloaded.last_seen_release_notes_version, "2.2.3")

        # Bozuk JSON durumunda varsayılanlara güvenli düşmeli
        settings_path.write_text("{not valid json", encoding="utf-8")
        recovered = store.load()
        self.assertEqual(recovered.output_dir, str(default_dl))

        # Geçersiz enum ve yanlış tipli alanlar varsayılana düşmeli
        settings_path.write_text(
            json.dumps(
                {
                    "output_dir": "",
                    "default_mode": "avi",
                    "default_profile": "unknown",
                    "theme": "neon",
                    "browser_cookies": "safari",
                    "meb_ssl_bypass": "evet",
                    "filename_template": "   ",
                    "rate_limit_kbps": -50,
                    "clip_cut_mode": "turbo",
                    "auto_check_app_updates": "hayir",
                    "last_seen_release_notes_version": 223,
                }
            ),
            encoding="utf-8",
        )
        sanitized = store.load()
        self.assertEqual(sanitized.output_dir, str(default_dl))
        self.assertEqual(sanitized.default_mode, "mp4")
        self.assertEqual(sanitized.default_profile, "standard")
        self.assertEqual(sanitized.theme, "light")
        self.assertEqual(sanitized.browser_cookies, "auto")
        self.assertTrue(sanitized.meb_ssl_bypass)
        self.assertEqual(sanitized.filename_template, "%(title)s.%(ext)s")
        self.assertEqual(sanitized.rate_limit_kbps, 0)
        self.assertEqual(sanitized.clip_cut_mode, "accurate")
        self.assertTrue(sanitized.auto_check_app_updates)
        self.assertEqual(sanitized.last_seen_release_notes_version, "")

    def test_history_store_crud_search_and_duplicate_check(self) -> None:
        store = HistoryStore(self.root / "history.db")
        url1 = "https://www.youtube.com/watch?v=vid1"
        url2 = "https://www.youtube.com/watch?v=vid2"

        id1 = store.add(
            HistoryEntry(
                entry_id=None,
                url=url1,
                title="Fizik Deneyi 1080p",
                mode="MP4",
                quality="1080p",
                output_path="C:\\Videos\\fizik.mp4",
                status="Tamamlandı",
            )
        )
        store.add(
            HistoryEntry(
                entry_id=None,
                url=url2,
                title="İstiklal Marşı Enstrümantal",
                mode="MP3",
                quality="320 kbps",
                output_path="C:\\Videos\\mars.mp3",
                status="Hata",
            )
        )

        self.assertTrue(store.has_downloaded(url1))
        # Aynı videonun farklı URL biçimleri (youtu.be, zaman parametreli, shorts) de yakalanmalı
        self.assertTrue(store.has_downloaded("https://youtu.be/vid1"))
        self.assertTrue(store.has_downloaded("https://www.youtube.com/watch?v=vid1&t=42s"))
        self.assertTrue(store.has_downloaded("https://www.youtube.com/shorts/vid1"))
        self.assertFalse(store.has_downloaded("https://www.youtube.com/watch?v=vid1999"))
        self.assertFalse(store.has_downloaded(url2))

        found = store.list_recent(query="fizik")
        self.assertEqual(len(found), 1)
        self.assertEqual(found[0].entry_id, id1)

        # Türkçe büyük/küçük harf duyarsız arama ve WAL modu kontrolü
        with store._connect() as conn:
            journal_mode = conn.execute("PRAGMA journal_mode").fetchone()[0]
            self.assertEqual(str(journal_mode).lower(), "wal")

        self.assertEqual(len(store.list_recent(query="istiklal")), 1)
        self.assertEqual(len(store.list_recent(query="İSTİKLAL")), 1)
        self.assertEqual(len(store.list_recent(query="MARŞI")), 1)
        self.assertEqual(len(store.list_recent(query="marşı")), 1)

        store.add(
            HistoryEntry(
                entry_id=None,
                url="https://www.youtube.com/watch?v=vid3",
                title="Şehir Öğrenci Güneş Üzüm Çağrı",
                mode="MP4",
                quality="720p",
                output_path="C:\\Videos\\tr.mp4",
                status="Tamamlandı",
            )
        )
        for tr_q in ("şehir", "ŞEHİR", "öğrenci", "güneş", "üzüm", "çağrı"):
            self.assertEqual(len(store.list_recent(query=tr_q)), 1, tr_q)

        # Aynı history.db üzerinde eşzamanlı HistoryStore + QueueStore yazma testi
        import threading

        db_path = self.root / "history.db"
        qstore = QueueStore(db_path)
        errors: list[Exception] = []

        def _write_history() -> None:
            try:
                for i in range(15):
                    store.add(
                        HistoryEntry(
                            entry_id=None,
                            url=f"https://www.youtube.com/watch?v=conc{i}",
                            title=f"Eşzamanlı {i}",
                            mode="MP4",
                            quality="720p",
                            output_path=f"C:\\Videos\\c{i}.mp4",
                            status="Tamamlandı",
                        )
                    )
            except Exception as exc:
                errors.append(exc)

        def _write_queue() -> None:
            try:
                for i in range(15):
                    qstore.save_all(
                        [
                            QueueItem(
                                item_id=f"qi-{i}",
                                url=f"https://www.youtube.com/watch?v=q{i}",
                                title=f"Kuyruk {i}",
                                mode=DownloadMode.MP4,
                                quality_label="720p",
                            )
                        ]
                    )
            except Exception as exc:
                errors.append(exc)

        t1 = threading.Thread(target=_write_history)
        t2 = threading.Thread(target=_write_queue)
        t1.start()
        t2.start()
        t1.join(timeout=10)
        t2.join(timeout=10)
        self.assertEqual(errors, [])

        store.delete(id1)
        self.assertFalse(store.has_downloaded(url1))

        store.clear_all()
        self.assertEqual(store.list_recent(), [])

    def test_app_paths_portable_resolution(self) -> None:
        paths = AppPaths.resolve(base_dir=self.root, force_portable=True)
        paths.ensure_directories()
        self.assertTrue(paths.portable_mode)
        self.assertTrue(paths.default_downloads_dir.exists())
        self.assertTrue(paths.logs_dir.exists())

    def test_app_paths_appdata_resolution_and_path_injection(self) -> None:
        fake_local = self.root / "LocalAppData"
        with mock.patch.dict(os.environ, {"LOCALAPPDATA": str(fake_local), "PATH": ""}):
            paths = AppPaths.resolve(base_dir=self.root, force_portable=False)
            self.assertFalse(paths.portable_mode)
            self.assertEqual(paths.data_dir, fake_local / "MebYouTubeIndirici")
            self.assertEqual(paths.bin_dir, fake_local / "MebYouTubeIndirici" / "bin")
            paths.inject_bin_into_path()
            self.assertIn(str(paths.bin_dir), os.environ["PATH"].split(os.pathsep))

    def test_queue_store_persistence_ordering_and_downloading_recovery(self) -> None:
        qstore = QueueStore(self.root / "history.db")
        fmt = MediaFormat(
            label="720p (mp4, H.264) [136]",
            mode=DownloadMode.MP4,
            format_selector="136+ba/136",
            height=720,
            vcodec="avc1.64001f",
            format_id="136",
        )
        items = [
            QueueItem(
                item_id="q1",
                url="https://www.youtube.com/watch?v=vid1",
                title="1. Ders",
                mode=DownloadMode.MP4,
                quality_label=fmt.label,
                profile=VideoProfile.SMARTBOARD_H264,
                status=QueueStatus.DOWNLOADING,
                audio_langs=("tr", "en"),
                multi_audio=True,
                download_subtitles=True,
                embed_subtitles=True,
                subtitle_langs=("tr",),
                clip_range=ClipRange(15, 90),
                clip_cut_mode=ClipCutMode.FAST_COPY,
                selected_format=fmt,
            ),
            QueueItem(
                item_id="q2",
                url="https://www.youtube.com/watch?v=vid2",
                title="2. Ders",
                mode=DownloadMode.MP3,
                output_format=OutputFormat.FLAC,
                quality_label="FLAC - Kayıpsız Sıkıştırma (En Yüksek Kalite)",
                status=QueueStatus.FAILED,
                error_message="Ağ koptu",
            ),
        ]
        qstore.save_all(items)

        loaded = qstore.load_all(recover_downloading=True)
        self.assertEqual([it.item_id for it in loaded], ["q1", "q2"])
        # Yarım kalmış DOWNLOADING öğesi açılışta PENDING olarak kurtarılmalı
        self.assertEqual(loaded[0].status, QueueStatus.PENDING)
        self.assertEqual(loaded[0].profile, VideoProfile.SMARTBOARD_H264)
        self.assertEqual(loaded[0].audio_langs, ("tr", "en"))
        self.assertTrue(loaded[0].multi_audio)
        self.assertEqual(loaded[0].clip_range, ClipRange(15, 90))
        self.assertEqual(loaded[0].clip_cut_mode, ClipCutMode.FAST_COPY)
        self.assertEqual(loaded[0].selected_format, fmt)
        self.assertEqual(loaded[1].status, QueueStatus.FAILED)
        self.assertEqual(loaded[1].effective_output_format, OutputFormat.FLAC)
        self.assertEqual(loaded[1].error_message, "Ağ koptu")

        qstore.clear()
        self.assertEqual(qstore.load_all(), [])

    def test_queue_store_migrates_legacy_table_without_profile_column(self) -> None:
        db_path = self.root / "legacy_queue.db"
        conn = sqlite3.connect(db_path)
        with conn:
            conn.execute(
                """
                CREATE TABLE download_queue (
                    position INTEGER NOT NULL,
                    item_id TEXT PRIMARY KEY,
                    url TEXT NOT NULL,
                    title TEXT NOT NULL,
                    mode TEXT NOT NULL,
                    quality_label TEXT NOT NULL,
                    status TEXT NOT NULL,
                    error_message TEXT NOT NULL,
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
            conn.execute(
                """
                INSERT INTO download_queue VALUES
                (0, 'old1', 'https://youtu.be/abc', 'Eski Kayıt', 'mp4',
                 'MP4 - 720p (Varsa)', 'Bekliyor', '', 0, 0, '', 0, '', 'accurate', '')
                """
            )
        conn.close()

        qstore = QueueStore(db_path)
        loaded = qstore.load_all()
        self.assertEqual(len(loaded), 1)
        self.assertEqual(loaded[0].item_id, "old1")
        self.assertEqual(loaded[0].profile, VideoProfile.STANDARD)
        self.assertEqual(loaded[0].effective_output_format, OutputFormat.MP4)
        self.assertEqual(loaded[0].audio_langs, ())
        self.assertFalse(loaded[0].multi_audio)

        # Göç sonrası MKV + çoklu dublajlı yeni kayıt da sorunsuz saklanabilmeli
        loaded.append(
            QueueItem(
                item_id="new2",
                url="https://youtu.be/xyz",
                title="Yeni Çift Sesli Kayıt",
                mode=DownloadMode.MP4,
                output_format=OutputFormat.MKV,
                quality_label="MKV - 1080p (Varsa)",
                audio_langs=("tr", "orig"),
                multi_audio=True,
            )
        )
        qstore.save_all(loaded)
        reloaded = qstore.load_all()
        self.assertEqual(len(reloaded), 2)
        self.assertEqual(reloaded[1].effective_output_format, OutputFormat.MKV)
        self.assertEqual(reloaded[1].audio_langs, ("tr", "orig"))
        self.assertTrue(reloaded[1].multi_audio)


if __name__ == "__main__":
    unittest.main()
