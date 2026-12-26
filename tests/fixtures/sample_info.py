"""Gerçekçi yt-dlp video ve oynatma listesi test fixture verileri."""

SAMPLE_VIDEO_INFO = {
    "id": "dQw4w9WgXcQ",
    "title": "Python ile Algoritma Dersleri - Bölüm 1",
    "uploader": "BilgisayarBilisim Akademi",
    "duration": 754,
    "language": "tr",
    "thumbnail": "https://i.ytimg.com/vi/dQw4w9WgXcQ/hqdefault.jpg",
    "subtitles": {"tr": [{"ext": "srt"}], "en": [{"ext": "vtt"}]},
    "automatic_captions": {
        "aa": [{"ext": "vtt", "url": "https://www.youtube.com/api/timedtext?v=dQw4w9WgXcQ&lang=tr&tlang=aa"}],
        "ab": [{"ext": "vtt", "url": "https://www.youtube.com/api/timedtext?v=dQw4w9WgXcQ&lang=tr&tlang=ab"}],
        "tr": [{"ext": "vtt", "url": "https://www.youtube.com/api/timedtext?v=dQw4w9WgXcQ&lang=tr"}],
        "de": [{"ext": "vtt", "url": "https://www.youtube.com/api/timedtext?v=dQw4w9WgXcQ&lang=tr&tlang=de"}],
    },
    "formats": [
        {
            "format_id": "139",
            "ext": "m4a",
            "vcodec": "none",
            "acodec": "mp4a.40.5",
            "abr": 48.8,
            "filesize": 4_500_000,
        },
        {
            "format_id": "140",
            "ext": "m4a",
            "vcodec": "none",
            "acodec": "mp4a.40.2",
            "abr": 129.4,
            "filesize": 12_100_000,
        },
        {
            "format_id": "251",
            "ext": "webm",
            "vcodec": "none",
            "acodec": "opus",
            "abr": 160.0,
            "filesize_approx": 14_800_000,
        },
        {
            "format_id": "18",
            "ext": "mp4",
            "vcodec": "avc1.42001E",
            "acodec": "mp4a.40.2",
            "height": 360,
            "fps": 30,
            "filesize": 28_000_000,
        },
        {
            "format_id": "136",
            "ext": "mp4",
            "vcodec": "avc1.64001f",
            "acodec": "none",
            "height": 720,
            "fps": 30,
            "filesize": 64_000_000,
        },
        {
            "format_id": "299",
            "ext": "mp4",
            "vcodec": "avc1.64002a",
            "acodec": "none",
            "height": 1080,
            "fps": 60,
            "filesize": 142_000_000,
        },
        {
            "format_id": "399",
            "ext": "mp4",
            "vcodec": "av01.0.08M.08",
            "acodec": "none",
            "height": 1080,
            "fps": 60,
            "filesize": 98_000_000,
        },
    ],
}

SAMPLE_PLAYLIST_INFO = {
    "id": "PL123456",
    "title": "Bilişim Teknolojileri Ders Serisi",
    "entries": [
        {"id": "abc11111111", "title": "1. Ders: Giriş", "duration": 320},
        {"id": "def22222222", "title": "2. Ders: Değişkenler", "duration": 540},
        {"url": "https://www.youtube.com/watch?v=ghi33333333", "title": "3. Ders: Döngüler", "duration": 610},
    ],
}
