"""format_parser modülü birim testleri."""

from __future__ import annotations

import unittest

from meb_ytd.core.format_parser import (
    apply_audio_lang_tag,
    apply_bulk_playlist_settings,
    build_default_playlist_configs,
    build_fallback_format,
    check_disk_space_sufficient,
    classify_clipboard_youtube_url,
    extract_youtube_video_id,
    find_smartboard_alternative,
    format_audio_lang_code,
    format_audio_selection_label,
    format_duration_seconds,
    format_extras_summary,
    format_quality_with_profile,
    format_subtitle_selection_label,
    get_default_audio_track_options,
    get_default_labels,
    get_default_subtitle_options,
    get_language_display_name,
    get_output_formats_for_mode,
    is_playlist_url,
    is_smartboard_compatible_format,
    normalize_playlist_quality_label,
    parse_audio_lang_spec,
    parse_audio_track_options,
    parse_clip_range,
    parse_index_selection,
    parse_subtitle_lang_spec,
    parse_subtitle_options,
    parse_timestamp_to_seconds,
    parse_video_preview,
    resolve_format_selection,
    select_preferred_video_format,
    validate_clip_against_duration,
    validate_youtube_url,
)
from meb_ytd.domain.exceptions import InvalidClipRangeError, InvalidUrlError
from meb_ytd.domain.models import (
    AppSettings,
    ClipCutMode,
    ClipRange,
    DownloadMode,
    MediaFormat,
    OutputFormat,
    PlaylistEntry,
    VideoProfile,
)
from tests.fixtures.sample_info import SAMPLE_VIDEO_INFO


class TestFormatParser(unittest.TestCase):
    def test_validate_youtube_url_accepts_valid_links(self) -> None:
        self.assertEqual(
            validate_youtube_url("https://www.youtube.com/watch?v=dQw4w9WgXcQ"),
            "https://www.youtube.com/watch?v=dQw4w9WgXcQ",
        )
        self.assertEqual(
            validate_youtube_url("youtu.be/dQw4w9WgXcQ"),
            "https://youtu.be/dQw4w9WgXcQ",
        )
        self.assertEqual(
            validate_youtube_url("https://music.youtube.com/watch?v=abc"),
            "https://music.youtube.com/watch?v=abc",
        )

    def test_validate_youtube_url_rejects_empty_and_non_youtube(self) -> None:
        with self.assertRaises(InvalidUrlError):
            validate_youtube_url("   ")
        with self.assertRaises(InvalidUrlError):
            validate_youtube_url("https://example.com/video")
        with self.assertRaises(InvalidUrlError):
            validate_youtube_url("ftp://youtube.com/watch?v=123")

    def test_is_playlist_url(self) -> None:
        self.assertTrue(is_playlist_url("https://www.youtube.com/playlist?list=PL123"))
        self.assertTrue(is_playlist_url("https://www.youtube.com/watch?v=abc&list=PL123"))
        self.assertFalse(is_playlist_url("https://www.youtube.com/watch?v=abc"))

    def test_classify_clipboard_youtube_url(self) -> None:
        self.assertEqual(
            classify_clipboard_youtube_url("https://www.youtube.com/playlist?list=PL123"),
            ("playlist", "https://www.youtube.com/playlist?list=PL123"),
        )
        self.assertEqual(
            classify_clipboard_youtube_url("youtube.com/watch?v=abc&list=PL999"),
            ("playlist", "https://youtube.com/watch?v=abc&list=PL999"),
        )
        self.assertEqual(
            classify_clipboard_youtube_url("https://youtu.be/dQw4w9WgXcQ"),
            ("video", "https://youtu.be/dQw4w9WgXcQ"),
        )
        self.assertEqual(
            classify_clipboard_youtube_url("https://www.youtube.com/shorts/xyz123"),
            ("video", "https://www.youtube.com/shorts/xyz123"),
        )
        self.assertIsNone(classify_clipboard_youtube_url("https://example.com/playlist?list=1"))
        self.assertIsNone(classify_clipboard_youtube_url("satir1\nhttps://youtu.be/abc"))

    def test_parse_timestamp_and_clip_range(self) -> None:
        self.assertEqual(parse_timestamp_to_seconds("45"), 45)
        self.assertEqual(parse_timestamp_to_seconds("02:15"), 135)
        self.assertEqual(parse_timestamp_to_seconds("01:02:05"), 3725)

        self.assertIsNone(parse_clip_range("", ""))
        clip = parse_clip_range("01:10", "03:00")
        assert clip is not None
        self.assertEqual(clip.start_seconds, 70)
        self.assertEqual(clip.end_seconds, 180)

    def test_parse_clip_range_invalid_inputs(self) -> None:
        with self.assertRaises(InvalidClipRangeError):
            parse_clip_range("01:00", "")
        with self.assertRaises(InvalidClipRangeError):
            parse_clip_range("03:00", "01:00")
        with self.assertRaises(InvalidClipRangeError):
            parse_clip_range("01:75", "02:00")

    def test_resolve_format_selection_standard_and_smartboard(self) -> None:
        mode, sel, br = resolve_format_selection(DownloadMode.MP3, "MP3 - 320 kbps (En Yüksek)")
        self.assertEqual((mode, sel, br), (DownloadMode.MP3, "ba/b", 320))

        mode, sel, br = resolve_format_selection(
            DownloadMode.MP4, "MP4 - 1080p (Varsa)", profile=VideoProfile.STANDARD
        )
        self.assertEqual(mode, DownloadMode.MP4)
        self.assertEqual(
            sel, "bv*[height<=1080]+ba[ext=m4a]/bv*[height<=1080]+ba/b[height<=1080]"
        )
        self.assertIsNone(br)

        mode, mkv_sel, _ = resolve_format_selection(
            DownloadMode.MP4,
            "MKV - 1080p (Varsa)",
            profile=VideoProfile.STANDARD,
            output_format=OutputFormat.MKV,
        )
        self.assertEqual(mode, DownloadMode.MP4)
        self.assertEqual(mkv_sel, "bv*[height<=1080]+ba/b[height<=1080]")

        mode, sel, _ = resolve_format_selection(
            DownloadMode.MP4, "MP4 - 720p (Varsa)", profile=VideoProfile.SMARTBOARD_H264
        )
        self.assertEqual(mode, DownloadMode.MP4)
        self.assertIn("vcodec^=avc1", sel)
        self.assertIn("height<=720", sel)

    def test_build_fallback_format_has_no_duplicate_branch(self) -> None:
        fb = build_fallback_format(DownloadMode.MP4, "1080p (mp4, 60fps) [299]")
        self.assertEqual(
            fb, "bv*[height<=1080]+ba[ext=m4a]/bv*[height<=1080]+ba/b[height<=1080]"
        )
        self.assertEqual(build_fallback_format(DownloadMode.MP3, "Ses - MP3"), "ba/b")

    def test_parse_video_preview_extracts_sorted_streams_and_metadata(self) -> None:
        preview = parse_video_preview("https://www.youtube.com/watch?v=dQw4w9WgXcQ", SAMPLE_VIDEO_INFO)
        self.assertEqual(preview.title, "Python ile Algoritma Dersleri - Bölüm 1")
        self.assertEqual(preview.duration_text, "12:34")
        # Öncelik sırası: Manuel (tr, en) -> Otomatik Orijinal (tr) -> Otomatik Çeviri (de, aa, ab)
        self.assertEqual(preview.available_subtitles[:3], ("tr", "en", "de"))
        self.assertIn("Manuel: tr, en", preview.subtitle_summary)
        self.assertIn("Otomatik: tr", preview.subtitle_summary)

        # Video akışları yüksekten düşüğe sıralı olmalı
        heights = [f.height for f in preview.video_formats]
        self.assertEqual(heights, [1080, 1080, 720, 360])
        # Sesli akış (18) tek ID, sessiz akış (299) AAC öncelikli +ba ile birleştirilmiş olmalı (sessiz /299 yok!)
        by_id = {f.format_id: f for f in preview.video_formats}
        self.assertEqual(by_id["18"].format_selector, "18")
        self.assertEqual(by_id["299"].format_selector, "299+ba[ext=m4a]/299+ba")
        self.assertNotIn("299", by_id["299"].format_selector.split("/"))
        self.assertIn("H.264", by_id["299"].label)
        self.assertIn("AV1", by_id["399"].label)

        # Ses akışları bitrate'e göre yüksekten düşüğe sıralı olmalı
        bitrates = [f.bitrate for f in preview.audio_formats]
        self.assertEqual(bitrates, [160, 129, 49])

    def test_parse_subtitle_options_separates_original_auto_from_translations(self) -> None:
        info = {
            "language": "en",
            "subtitles": {},
            "automatic_captions": {
                "aa": [{"ext": "vtt", "url": "https://yt/timedtext?lang=en&tlang=aa"}],
                "ab": [{"ext": "vtt", "url": "https://yt/timedtext?lang=en&tlang=ab"}],
                "en": [{"ext": "vtt", "url": "https://yt/timedtext?lang=en"}],
                "tr": [{"ext": "vtt", "url": "https://yt/timedtext?lang=en&tlang=tr"}],
                "de": [{"ext": "vtt", "url": "https://yt/timedtext?lang=en&tlang=de"}],
                "live_chat": [{"ext": "json"}],
            },
        }
        options, summary = parse_subtitle_options(info)
        # İlk seçenek orijinal İngilizce otomatik altyazı olmalı (aa, ab değil!)
        self.assertEqual(options[0].code, "en")
        self.assertEqual(options[0].source, "auto_orig")
        self.assertTrue(options[0].is_auto)
        self.assertIn("İngilizce", options[0].label)

        # Otomatik çeviri grubunda akıllı yedek ('tr,en') ardından tr ve de öncelikli sırada gelmeli
        trans = [o for o in options if o.source == "auto_trans"]
        self.assertEqual([o.code for o in trans], ["tr,en", "tr", "de", "aa", "ab"])
        self.assertIn("+4 otomatik çeviri", summary)

        # Hem en hem en-orig varsa en-orig ham orijinal olarak en önde gelmeli
        multi_orig_info = {
            "language": "en",
            "subtitles": {},
            "automatic_captions": {
                "en": [{"ext": "vtt", "url": "https://yt/timedtext?lang=en"}],
                "en-orig": [{"ext": "vtt", "url": "https://yt/timedtext?lang=en"}],
                "fr-orig": [{"ext": "vtt", "url": "https://yt/timedtext?lang=fr"}],
                "tr": [{"ext": "vtt", "url": "https://yt/timedtext?lang=en&tlang=tr"}],
            },
        }
        mo_opts, _ = parse_subtitle_options(multi_orig_info)
        orig_codes = [o.code for o in mo_opts if o.source == "auto_orig"]
        self.assertEqual(orig_codes[0], "en-orig")
        trans_codes = [o.code for o in mo_opts if o.source == "auto_trans"]
        self.assertEqual(trans_codes[0], "tr,en-orig")
        self.assertNotIn("live_chat", [o.code for o in options])
        self.assertEqual(summary, "Otomatik: en · +4 otomatik çeviri")

    def test_parse_subtitle_options_handles_video_without_subtitles(self) -> None:
        options, summary = parse_subtitle_options({"subtitles": {}, "automatic_captions": {}})
        self.assertEqual(options, ())
        self.assertEqual(summary, "Altyazı yok")
        self.assertEqual(get_language_display_name("en-orig"), "İngilizce")
        self.assertEqual(get_language_display_name("de"), "Almanca")
        self.assertGreaterEqual(len(get_default_subtitle_options()), 5)

    def test_normalize_playlist_quality_label_strips_single_video_format_ids(self) -> None:
        self.assertEqual(
            normalize_playlist_quality_label(
                DownloadMode.MP4, "720p (mp4, 30fps, AV1) · ~3.1 MB [398]"
            ),
            "MP4 - 720p (Varsa)",
        )
        self.assertEqual(
            normalize_playlist_quality_label(
                DownloadMode.MP4, "1080p (mp4, 60fps, H.264) [299]"
            ),
            "MP4 - 1080p (Varsa)",
        )
        self.assertEqual(
            normalize_playlist_quality_label(DownloadMode.MP3, "Ses - MP3 (m4a, 320kbps) [140]"),
            "MP3 - 320 kbps (En Yüksek)",
        )

    def test_extract_youtube_video_id_handles_all_url_variants(self) -> None:
        self.assertEqual(extract_youtube_video_id("https://www.youtube.com/watch?v=dQw4w9WgXcQ&t=12"), "dQw4w9WgXcQ")
        self.assertEqual(extract_youtube_video_id("https://youtu.be/dQw4w9WgXcQ?si=xyz"), "dQw4w9WgXcQ")
        self.assertEqual(extract_youtube_video_id("https://www.youtube.com/shorts/abc123XYZ"), "abc123XYZ")
        self.assertEqual(extract_youtube_video_id("https://www.youtube.com/live/live9876"), "live9876")
        self.assertIsNone(extract_youtube_video_id("https://example.com/watch?v=abc"))

    def test_smartboard_format_compatibility_and_selection(self) -> None:
        preview = parse_video_preview("https://www.youtube.com/watch?v=dQw4w9WgXcQ", SAMPLE_VIDEO_INFO)
        by_id = {f.format_id: f for f in preview.video_formats}

        self.assertTrue(is_smartboard_compatible_format(by_id["299"]))
        self.assertFalse(is_smartboard_compatible_format(by_id["399"]))

        # İlk sırada AV1 olsa bile Akıllı Tahta profilinde H.264 akışı tercih edilmeli
        reordered = (by_id["399"], by_id["299"], by_id["136"])
        preferred = select_preferred_video_format(reordered, VideoProfile.SMARTBOARD_H264)
        self.assertIsNotNone(preferred)
        assert preferred is not None
        self.assertEqual(preferred.format_id, "299")

        alt = find_smartboard_alternative(reordered, by_id["399"])
        self.assertIsNotNone(alt)
        assert alt is not None
        self.assertEqual(alt.format_id, "299")

    def test_parse_index_selection_and_duration_formatting(self) -> None:
        self.assertEqual(parse_index_selection("1-3, 5, 7-8", 10), {1, 2, 3, 5, 7, 8})
        self.assertEqual(format_duration_seconds(125), "02:05")
        self.assertEqual(format_duration_seconds(3665), "01:01:05")
        self.assertEqual(format_duration_seconds(None), "Bilinmiyor")

        with self.assertRaises(ValueError):
            parse_index_selection("", 5)
        with self.assertRaises(ValueError):
            parse_index_selection("5-2", 10)
        with self.assertRaises(ValueError):
            parse_index_selection("12", 10)
        with self.assertRaises(ValueError):
            parse_index_selection("abc", 10)

    def test_disk_space_and_clip_duration_validation(self) -> None:
        ok, req_mb = check_disk_space_sufficient(500.0, 200 * 1024 * 1024)
        self.assertTrue(ok)
        self.assertAlmostEqual(req_mb, 350.0, places=1)

        low, _ = check_disk_space_sufficient(200.0, 200 * 1024 * 1024)
        self.assertFalse(low)

        status_ok, c1 = validate_clip_against_duration(ClipRange(10, 40), 100)
        self.assertEqual(status_ok, "ok")
        self.assertEqual(c1, ClipRange(10, 40))

        status_clamp, c2 = validate_clip_against_duration(ClipRange(10, 150), 100)
        self.assertEqual(status_clamp, "clamp_end")
        self.assertEqual(c2, ClipRange(10, 100))

        status_oob, c3 = validate_clip_against_duration(ClipRange(120, 150), 100)
        self.assertEqual(status_oob, "out_of_range")
        self.assertIsNone(c3)

    def test_playlist_default_configs_and_bulk_apply_with_clamping(self) -> None:
        entries = [
            PlaylistEntry(index=1, title="Uzun Ders", url="https://youtu.be/aaa", duration_seconds=600),
            PlaylistEntry(index=2, title="Orta Ders", url="https://youtu.be/bbb", duration_seconds=180),
            PlaylistEntry(index=3, title="Kısa Giriş", url="https://youtu.be/ccc", duration_seconds=40),
        ]
        settings = AppSettings(
            default_mode="mp4",
            default_profile="smartboard_h264",
            download_subtitles=True,
            embed_subtitles=True,
            subtitle_langs="tr,en",
        )
        configs = build_default_playlist_configs(entries, settings)
        self.assertEqual(len(configs), 3)
        self.assertEqual(configs[0].quality_label, "MP4 - En İyi Kalite (Otomatik)")
        self.assertEqual(configs[0].profile, VideoProfile.SMARTBOARD_H264)
        self.assertTrue(configs[0].download_subtitles)
        self.assertTrue(configs[0].embed_subtitles)

        # Tümüne 720p + 01:00-05:00 klip uygula -> 2. video 03:00'a kırpılmalı, 3. videoda klip atlanmalı
        updated, clamped, skipped = apply_bulk_playlist_settings(
            configs,
            only_selected=False,
            mode=DownloadMode.MP4,
            quality_label="MP4 - 720p (Varsa)",
            profile=VideoProfile.SMARTBOARD_H264,
            download_subtitles=True,
            embed_subtitles=True,
            subtitle_langs=("tr",),
            include_auto_subtitles=True,
            clip_range=ClipRange(60, 300),
            clip_cut_mode=ClipCutMode.FAST_COPY,
        )
        self.assertEqual((updated, clamped, skipped), (3, 1, 1))
        self.assertEqual(configs[0].clip_range, ClipRange(60, 300))
        self.assertEqual(configs[1].clip_range, ClipRange(60, 180))
        self.assertIsNone(configs[2].clip_range)

        # Sadece işaretlilere (1. ve 2. işaretli, 3. işaretsiz) MP3 320 uygula
        configs[2].selected = False
        upd2, _, _ = apply_bulk_playlist_settings(
            configs,
            only_selected=True,
            mode=DownloadMode.MP3,
            quality_label="MP3 - 320 kbps (En Yüksek)",
            profile=VideoProfile.SMARTBOARD_H264,
            download_subtitles=True,
            embed_subtitles=True,
            subtitle_langs=("tr",),
            include_auto_subtitles=True,
            clip_range=None,
            clip_cut_mode=ClipCutMode.ACCURATE_H264,
        )
        self.assertEqual(upd2, 2)
        self.assertEqual(configs[0].mode, DownloadMode.MP3)
        self.assertFalse(configs[0].embed_subtitles)
        self.assertEqual(configs[0].profile, VideoProfile.STANDARD)
        # İşaretsiz 3. video MP4 olarak kalmalı
        self.assertEqual(configs[2].mode, DownloadMode.MP4)

    def test_quality_profile_and_extras_summary_formatting(self) -> None:
        self.assertEqual(
            format_quality_with_profile(
                DownloadMode.MP4, "MP4 - 720p (Varsa)", VideoProfile.SMARTBOARD_H264
            ),
            "MP4 - 720p (Varsa) [H.264]",
        )
        self.assertEqual(
            format_quality_with_profile(
                DownloadMode.MP3, "MP3 - 192 kbps (Standart)", VideoProfile.SMARTBOARD_H264
            ),
            "MP3 - 192 kbps (Standart)",
        )
        summary = format_extras_summary(
            download_subtitles=True,
            embed_subtitles=True,
            subtitle_langs=("tr", "en"),
            clip_range=ClipRange(60, 180),
            clip_cut_mode=ClipCutMode.FAST_COPY,
        )
        self.assertIn("Altyazı:tr,en+Göm", summary)
        self.assertIn("Klip:01:00-03:00(Hızlı)", summary)
        self.assertEqual(
            format_extras_summary(
                download_subtitles=False,
                embed_subtitles=False,
                subtitle_langs=(),
                clip_range=None,
                clip_cut_mode=ClipCutMode.ACCURATE_H264,
            ),
            "-",
        )

    def test_parse_audio_track_options_multilingual_auto_dub_and_descriptive(self) -> None:
        info = {
            "id": "dub123",
            "title": "Kara Delikler",
            "uploader": "Bilim Kanalı",
            "duration": 420,
            "language": "en",
            "formats": [
                {
                    "format_id": "137",
                    "vcodec": "avc1.640028",
                    "acodec": "none",
                    "ext": "mp4",
                    "height": 1080,
                    "fps": 30,
                },
                {
                    "format_id": "140-0",
                    "vcodec": "none",
                    "acodec": "mp4a.40.2",
                    "ext": "m4a",
                    "abr": 128,
                    "language": "en",
                    "language_preference": 10,
                    "format_note": "English original (default)",
                },
                {
                    "format_id": "140-1",
                    "vcodec": "none",
                    "acodec": "mp4a.40.2",
                    "ext": "m4a",
                    "abr": 128,
                    "language": "tr",
                    "language_preference": -1,
                    "format_note": "Turkish (dubbed)",
                },
                {
                    "format_id": "140-2",
                    "vcodec": "none",
                    "acodec": "mp4a.40.2",
                    "ext": "m4a",
                    "abr": 128,
                    "language": "de",
                    "language_preference": -2,
                    "format_note": "German (auto-dubbed)",
                },
                {
                    "format_id": "140-desc",
                    "vcodec": "none",
                    "acodec": "mp4a.40.2",
                    "ext": "m4a",
                    "abr": 128,
                    "language": "en",
                    "language_preference": -10,
                    "format_note": "English - descriptive",
                },
            ],
        }
        opts, summary = parse_audio_track_options(info)
        self.assertIn("Ses: 3 dil", summary)
        self.assertIn("Orijinal: İngilizce", summary)
        self.assertIn("Türkçe", summary)

        codes = [o.code for o in opts]
        self.assertIn("en", codes)
        self.assertIn("tr", codes)
        self.assertIn("de", codes)
        self.assertIn("en-desc", codes)
        # Türkçe dublaj + Orijinal çift ses otomatik üretilmeli
        self.assertIn("tr+en", codes)
        # 3 dilli videoda tüm dublajları birlikte gömme seçeneği sunulmalı
        self.assertTrue(any(o.is_multi and len(o.code.split("+")) == 3 for o in opts))

        tr_opt = next(o for o in opts if o.code == "tr")
        self.assertEqual(tr_opt.source, "dubbed")
        de_opt = next(o for o in opts if o.code == "de")
        self.assertEqual(de_opt.source, "auto_dubbed")
        desc_opt = next(o for o in opts if o.code == "en-desc")
        self.assertTrue(desc_opt.is_descriptive)

        # Tek dilli videoda özet boş dönmeli
        single_info = {
            "language": "tr",
            "formats": [
                {
                    "format_id": "140",
                    "vcodec": "none",
                    "acodec": "mp4a.40.2",
                    "ext": "m4a",
                    "abr": 128,
                    "language": "tr",
                }
            ],
        }
        single_opts, single_summary = parse_audio_track_options(single_info)
        self.assertEqual(len(single_opts), 1)
        self.assertEqual(single_summary, "")

    def test_audio_lang_spec_formatting_and_filename_tag(self) -> None:
        self.assertGreaterEqual(len(get_default_audio_track_options()), 10)
        self.assertEqual(parse_audio_lang_spec(""), ((), False))
        self.assertEqual(parse_audio_lang_spec("orig"), (("orig",), False))
        self.assertEqual(parse_audio_lang_spec("tr"), (("tr",), False))
        self.assertEqual(parse_audio_lang_spec("tr+en+tr"), (("tr", "en"), True))
        self.assertEqual(parse_audio_lang_spec("tr,orig,de"), (("tr", "orig", "de"), True))

        self.assertEqual(format_audio_lang_code(("tr", "en"), multi_audio=True), "tr+en")
        self.assertEqual(format_audio_lang_code(("tr", "en"), multi_audio=False), "tr")
        self.assertIn("Türkçe + İngilizce + Almanca", format_audio_selection_label(("tr", "en", "de"), multi_audio=True))

        # Dosya adı etiketi: varsayılan ve tekli orig için değişmemeli
        self.assertEqual(apply_audio_lang_tag("%(title)s.%(ext)s", ()), "%(title)s.%(ext)s")
        self.assertEqual(apply_audio_lang_tag("%(title)s.%(ext)s", ("orig",)), "%(title)s.%(ext)s")
        self.assertEqual(
            apply_audio_lang_tag("%(title)s.%(ext)s", ("tr",)),
            "%(title)s [tr].%(ext)s",
        )
        self.assertEqual(
            apply_audio_lang_tag("%(title)s.%(ext)s", ("tr", "en"), multi_audio=True),
            "%(title)s [tr+en].%(ext)s",
        )
        # Şablonda zaten %(language)s varsa ikinci etiket eklenmemeli
        self.assertEqual(
            apply_audio_lang_tag("%(title)s_%(language)s.%(ext)s", ("tr",)),
            "%(title)s_%(language)s.%(ext)s",
        )

    def test_resolve_format_selection_single_and_multi_dubbing_with_live_ytdlp(self) -> None:
        import yt_dlp

        formats = [
            {
                "format_id": "137",
                "url": "https://example.com/137",
                "vcodec": "avc1.640028",
                "acodec": "none",
                "ext": "mp4",
                "height": 1080,
                "fps": 30,
            },
            {
                "format_id": "140-en",
                "url": "https://example.com/140-en",
                "vcodec": "none",
                "acodec": "mp4a.40.2",
                "ext": "m4a",
                "abr": 128,
                "language": "en",
                "language_preference": 10,
                "format_note": "English original (default)",
            },
            {
                "format_id": "140-tr",
                "url": "https://example.com/140-tr",
                "vcodec": "none",
                "acodec": "mp4a.40.2",
                "ext": "m4a",
                "abr": 128,
                "language": "tr",
                "language_preference": -1,
                "format_note": "Turkish (dubbed)",
            },
            {
                "format_id": "140-desc",
                "url": "https://example.com/140-desc",
                "vcodec": "none",
                "acodec": "mp4a.40.2",
                "ext": "m4a",
                "abr": 192,
                "language": "tr",
                "language_preference": -10,
                "format_note": "Turkish - descriptive",
            },
        ]

        def _pick(selector: str, *, multi: bool, fmts: list[dict] = formats) -> list[str]:
            ydl = yt_dlp.YoutubeDL({"quiet": True, "allow_multiple_audio_streams": multi})
            fn = ydl.build_format_selector(selector)
            res = list(fn({"formats": fmts, "incomplete_formats": False}))
            self.assertTrue(res, f"Selector eşleşmedi: {selector}")
            if "requested_formats" in res[0]:
                return [str(f["format_id"]) for f in res[0]["requested_formats"]]
            return [str(res[0]["format_id"])]

        # 0) Standart MP4 yüksek bitrate Opus (251) yerine AAC (140-en) seçmeli; MKV Opus (251) alabilir
        std_formats = [
            formats[0],  # 137 (1080p mp4 video-only)
            formats[1],  # 140-en (128k m4a AAC)
            {
                "format_id": "251",
                "url": "https://example.com/251",
                "vcodec": "none",
                "acodec": "opus",
                "ext": "webm",
                "abr": 160,
                "language": "en",
                "language_preference": 10,
                "format_note": "English original",
            },
        ]
        _m, sel_mp4_std, _b = resolve_format_selection(
            DownloadMode.MP4,
            "MP4 - 1080p (Varsa)",
            profile=VideoProfile.STANDARD,
            output_format=OutputFormat.MP4,
        )
        self.assertEqual(_pick(sel_mp4_std, multi=False, fmts=std_formats), ["137", "140-en"])

        _m, sel_mkv_std, _b = resolve_format_selection(
            DownloadMode.MP4,
            "MKV - 1080p (Varsa)",
            profile=VideoProfile.STANDARD,
            output_format=OutputFormat.MKV,
        )
        self.assertEqual(_pick(sel_mkv_std, multi=False, fmts=std_formats), ["137", "251"])

        # 1) Tekil Türkçe dublaj (betimleme akışı daha yüksek bitrate olsa da atlanmalı!)
        _m, sel_tr, _b = resolve_format_selection(
            DownloadMode.MP4,
            "MP4 - 1080p (Varsa)",
            profile=VideoProfile.SMARTBOARD_H264,
            audio_langs=("tr",),
            multi_audio=False,
        )
        self.assertEqual(_pick(sel_tr, multi=False), ["137", "140-tr"])

        # 2) Çift ses MP4: Türkçe (1.) + İngilizce (2.)
        _m, sel_dual, _b = resolve_format_selection(
            DownloadMode.MP4,
            "MP4 - 1080p (Varsa)",
            profile=VideoProfile.SMARTBOARD_H264,
            audio_langs=("tr", "en"),
            multi_audio=True,
        )
        self.assertEqual(_pick(sel_dual, multi=True), ["137", "140-tr", "140-en"])

        # 3) Çift ses MP4: tr+orig (İngilizce orijinal videoda ikisi birden, Türkçe orijinal videoda tekil)
        _m, sel_tr_orig, _b = resolve_format_selection(
            DownloadMode.MP4,
            "MP4 - 1080p (Varsa)",
            profile=VideoProfile.STANDARD,
            audio_langs=("tr", "orig"),
            multi_audio=True,
        )
        self.assertEqual(_pick(sel_tr_orig, multi=True), ["137", "140-tr", "140-en"])

        tr_only_formats = [
            formats[0],
            {
                "format_id": "140-tr-orig",
                "url": "https://example.com/140-tr-orig",
                "vcodec": "none",
                "acodec": "mp4a.40.2",
                "ext": "m4a",
                "abr": 128,
                "language": "tr",
                "language_preference": 10,
                "format_note": "Turkish original",
            },
        ]
        self.assertEqual(_pick(sel_tr_orig, multi=True, fmts=tr_only_formats), ["137", "140-tr-orig"])

        # 4) Eksik dil (fr+tr): Fransızca yoksa zarifçe Türkçe ile indirmeli
        _m, sel_missing, _b = resolve_format_selection(
            DownloadMode.MP4,
            "MP4 - 1080p (Varsa)",
            audio_langs=("fr", "tr"),
            multi_audio=True,
        )
        self.assertEqual(_pick(sel_missing, multi=True), ["137", "140-tr"])

        # 5) MP3 modunda Türkçe dublaj (multi_audio=True verilse bile tek ses seçmeli)
        m_mp3, sel_mp3, br_mp3 = resolve_format_selection(
            DownloadMode.MP3,
            "MP3 - 320 kbps (En Yüksek)",
            audio_langs=("tr", "en"),
            multi_audio=True,
        )
        self.assertEqual(m_mp3, DownloadMode.MP3)
        self.assertEqual(br_mp3, 320)
        self.assertEqual(_pick(sel_mp3, multi=False), ["140-tr"])

    def test_playlist_bulk_audio_dubbing_and_extras_summary(self) -> None:
        entries = [
            PlaylistEntry(index=1, title="Ders 1", url="https://youtu.be/aaa", duration_seconds=300),
            PlaylistEntry(index=2, title="Ders 2", url="https://youtu.be/bbb", duration_seconds=300),
        ]
        settings = AppSettings(default_mode="mp4", default_audio_lang="tr+orig")
        configs = build_default_playlist_configs(entries, settings)
        self.assertEqual(configs[0].audio_langs, ("tr", "orig"))
        self.assertTrue(configs[0].multi_audio)

        # MP4 modunda tüm listeye 3'lü dublaj uygula
        apply_bulk_playlist_settings(
            configs,
            only_selected=False,
            mode=DownloadMode.MP4,
            quality_label="MP4 - 720p (Varsa)",
            profile=VideoProfile.SMARTBOARD_H264,
            audio_langs=("tr", "en", "de"),
            multi_audio=True,
            download_subtitles=False,
            embed_subtitles=False,
            subtitle_langs=(),
            include_auto_subtitles=False,
            clip_range=None,
            clip_cut_mode=ClipCutMode.ACCURATE_H264,
        )
        self.assertEqual(configs[0].audio_langs, ("tr", "en", "de"))
        self.assertTrue(configs[0].multi_audio)

        summary = format_extras_summary(
            download_subtitles=True,
            embed_subtitles=True,
            subtitle_langs=("tr",),
            clip_range=None,
            clip_cut_mode=ClipCutMode.ACCURATE_H264,
            audio_langs=("tr", "en"),
            multi_audio=True,
        )
        self.assertIn("Ses:tr+en(Çoklu)", summary)
        self.assertIn("Altyazı:tr+Göm", summary)

        # MP3'e geçildiğinde çoklu dublaj otomatik tek birincil dile inebilmeli
        apply_bulk_playlist_settings(
            configs,
            only_selected=False,
            mode=DownloadMode.MP3,
            quality_label="MP3 - 192 kbps (Standart)",
            profile=VideoProfile.STANDARD,
            audio_langs=("tr", "en"),
            multi_audio=True,
            download_subtitles=False,
            embed_subtitles=False,
            subtitle_langs=(),
            include_auto_subtitles=False,
            clip_range=None,
            clip_cut_mode=ClipCutMode.ACCURATE_H264,
        )
        self.assertEqual(configs[0].audio_langs, ("tr",))
        self.assertFalse(configs[0].multi_audio)

    def test_extended_output_formats_and_multi_subtitle_helpers(self) -> None:
        self.assertEqual(
            get_output_formats_for_mode(DownloadMode.MP4),
            (OutputFormat.MP4, OutputFormat.MKV),
        )
        self.assertEqual(
            get_output_formats_for_mode(DownloadMode.MP3),
            (OutputFormat.MP3, OutputFormat.M4A, OutputFormat.WAV, OutputFormat.FLAC),
        )
        self.assertTrue(OutputFormat.MKV.supports_subtitle_embed)
        self.assertTrue(OutputFormat.MKV.supports_multi_audio)
        self.assertFalse(OutputFormat.MKV.supports_smartboard_h264)
        self.assertIn("Kayıpsız Remux", get_default_labels(DownloadMode.MP4, OutputFormat.MKV)[0])
        self.assertIn("Kayıpsız Hızlı", get_default_labels(DownloadMode.MP3, OutputFormat.M4A)[0])
        self.assertIn("PCM", get_default_labels(DownloadMode.MP3, OutputFormat.WAV)[0])
        self.assertIn("FLAC", get_default_labels(DownloadMode.MP3, OutputFormat.FLAC)[0])

        # MKV seçildiğinde SMARTBOARD_H264 zorlanmamalı (kayıpsız remux)
        m_mkv, sel_mkv, _ = resolve_format_selection(
            DownloadMode.MP4,
            "MKV - 1080p (Varsa)",
            profile=VideoProfile.SMARTBOARD_H264,
            output_format=OutputFormat.MKV,
        )
        self.assertEqual(m_mkv, DownloadMode.MP4)
        self.assertNotIn("avc1", sel_mkv)
        self.assertIn("height<=1080", sel_mkv)

        # M4A seçildiğinde yeniden kodlamasız hız için ba[ext=m4a] öncelikli olmalı
        m_m4a, sel_m4a, _ = resolve_format_selection(
            DownloadMode.MP3,
            "M4A - En İyi Kalite (Kayıpsız Hızlı Remux)",
            output_format=OutputFormat.M4A,
        )
        self.assertEqual(m_m4a, DownloadMode.MP3)
        self.assertTrue(sel_m4a.startswith("ba[ext=m4a]"))

        # Normalize & format_quality_with_profile
        self.assertEqual(
            normalize_playlist_quality_label(
                DownloadMode.MP4, "1080p (webm, VP9) [248]", OutputFormat.MKV
            ),
            "MKV - 1080p (Varsa)",
        )
        self.assertEqual(
            format_quality_with_profile(
                DownloadMode.MP4, "1080p (webm, VP9)", VideoProfile.STANDARD, OutputFormat.MKV
            ),
            "1080p (webm, VP9) [MKV]",
        )

        # Çoklu altyazı ayrıştırma & etiketleme
        self.assertEqual(parse_subtitle_lang_spec("tr, en; de, tr"), ("tr", "en", "de"))
        lbl = format_subtitle_selection_label(("tr", "en", "de"))
        self.assertIn("Çoklu Altyazı", lbl)
        self.assertIn("Türkçe + İngilizce + Almanca", lbl)
        self.assertIn("[tr,en,de]", lbl)

        # Playlist toplu uygulamada MKV + çoklu altyazı + çoklu dublaj korunmalı
        entries = [
            PlaylistEntry(index=1, title="Belgesel 1", url="https://youtu.be/aaa", duration_seconds=600)
        ]
        configs = build_default_playlist_configs(
            entries, AppSettings(default_output_format="mkv", download_subtitles=True, embed_subtitles=True)
        )
        self.assertEqual(configs[0].effective_output_format, OutputFormat.MKV)
        self.assertTrue(configs[0].embed_subtitles)
        self.assertEqual(configs[0].profile, VideoProfile.STANDARD)

        apply_bulk_playlist_settings(
            configs,
            only_selected=False,
            mode=DownloadMode.MP4,
            output_format=OutputFormat.MKV,
            quality_label="MKV - 1080p (Varsa)",
            profile=VideoProfile.SMARTBOARD_H264,
            audio_langs=("tr", "en"),
            multi_audio=True,
            download_subtitles=True,
            embed_subtitles=True,
            subtitle_langs=("tr", "en", "de"),
            include_auto_subtitles=True,
            clip_range=None,
            clip_cut_mode=ClipCutMode.FAST_COPY,
        )
        self.assertEqual(configs[0].output_format, OutputFormat.MKV)
        self.assertEqual(configs[0].profile, VideoProfile.STANDARD)
        self.assertEqual(configs[0].subtitle_langs, ("tr", "en", "de"))
        self.assertTrue(configs[0].embed_subtitles)
        self.assertTrue(configs[0].multi_audio)

    def test_mp4_prefers_aac_audio_never_falls_back_to_silent_video_and_audio_mode_ignores_video_fmt(
        self,
    ) -> None:
        vp9_616 = MediaFormat(
            label="1080p (mp4, 30fps, VP9) [616]",
            mode=DownloadMode.MP4,
            format_selector="616+ba/616",
            height=1080,
            fps=30,
            ext="mp4",
            vcodec="vp09.00.40.08",
            acodec="none",
            format_id="616",
        )
        # Eski serileştirilmiş formatta "/616" olsa bile yeni çözümleyici asla sessiz yedeğe düşmemeli
        mode, sel_mp4, _ = resolve_format_selection(
            DownloadMode.MP4,
            vp9_616.label,
            selected_format=vp9_616,
            output_format=OutputFormat.MP4,
        )
        self.assertEqual(mode, DownloadMode.MP4)
        self.assertEqual(sel_mp4, "616+ba[ext=m4a]/616+ba")
        self.assertNotIn("616", sel_mp4.split("/"))

        _, sel_mkv, _ = resolve_format_selection(
            DownloadMode.MP4,
            vp9_616.label,
            selected_format=vp9_616,
            output_format=OutputFormat.MKV,
        )
        self.assertEqual(sel_mkv, "616+ba")
        self.assertNotIn("616", sel_mkv.split("/"))

        # Dublaj seçiliyse de sessiz tekil "616" dalı eklenmemeli
        _, sel_dub, _ = resolve_format_selection(
            DownloadMode.MP4,
            vp9_616.label,
            selected_format=vp9_616,
            audio_langs=("tr",),
            output_format=OutputFormat.MP4,
        )
        self.assertNotIn("616", sel_dub.split("/"))
        self.assertIn("616+ba[ext=m4a]", sel_dub.split("/"))

        # Video akışı seçiliyken kullanıcı MP3 moduna geçerse video indirilmemeli
        audio_mode, audio_sel, br = resolve_format_selection(
            DownloadMode.MP3,
            "MP3 - 192 kbps (Standart)",
            selected_format=vp9_616,
            output_format=OutputFormat.MP3,
        )
        self.assertEqual((audio_mode, audio_sel, br), (DownloadMode.MP3, "ba/b", 192))

    def test_evil_youtube_host_rejected_and_audio_exclusion_optional_flag(self) -> None:
        from meb_ytd.core.format_parser import _build_single_audio_term

        self.assertIsNone(extract_youtube_video_id("https://evil-youtube.com/watch?v=dQw4w9WgXcQ"))
        self.assertIsNone(extract_youtube_video_id("https://fakeyoutube-nocookie.com/embed/dQw4w9WgXcQ"))
        self.assertEqual(
            extract_youtube_video_id("https://m.youtube.com/watch?v=dQw4w9WgXcQ"),
            "dQw4w9WgXcQ",
        )
        term = _build_single_audio_term("orig", prefer_m4a=True, exclude_langs=("tr",))
        self.assertIn("[language!^=?tr]", term)


if __name__ == "__main__":
    unittest.main()
