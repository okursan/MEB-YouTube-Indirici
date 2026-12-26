"""URL doğrulama, zaman aralığı ayrıştırma ve yt-dlp format/kalite çözümleme."""

from __future__ import annotations

import re
from urllib.parse import urlparse

from meb_ytd.domain.exceptions import InvalidClipRangeError, InvalidUrlError
from meb_ytd.domain.models import (
    AppSettings,
    ClipCutMode,
    ClipRange,
    DownloadMode,
    MediaFormat,
    PlaylistEntry,
    PlaylistItemConfig,
    QueueItem,
    SubtitleOption,
    VideoPreview,
    VideoProfile,
    extract_youtube_video_id,
)
from meb_ytd.infra.os_utils import format_bytes

ALLOWED_YOUTUBE_HOSTS = {
    "youtube.com",
    "www.youtube.com",
    "m.youtube.com",
    "music.youtube.com",
    "youtu.be",
    "www.youtu.be",
    "youtube-nocookie.com",
    "www.youtube-nocookie.com",
}

TIME_TOKEN_RE = re.compile(r"^\d{1,2}(:\d{1,2}){1,2}$")
RESOLUTION_RE = re.compile(r"(\d{3,4})p\b")

LANGUAGE_NAMES_TR: dict[str, str] = {
    "tr": "Türkçe",
    "en": "İngilizce",
    "de": "Almanca",
    "fr": "Fransızca",
    "es": "İspanyolca",
    "ar": "Arapça",
    "ru": "Rusça",
    "it": "İtalyanca",
    "pt": "Portekizce",
    "nl": "Felemenkçe",
    "az": "Azerbaycanca",
    "ja": "Japonca",
    "ko": "Korece",
    "zh": "Çince",
    "zh-hans": "Çince (Basitleştirilmiş)",
    "zh-hant": "Çince (Geleneksel)",
    "fa": "Farsça",
    "el": "Yunanca",
    "pl": "Lehçe",
    "uk": "Ukraynaca",
    "sv": "İsveççe",
    "hi": "Hintçe",
    "id": "Endonezce",
}

PRIORITY_LANG_ORDER: tuple[str, ...] = ("tr", "en", "de", "fr", "es", "ar", "ru", "az", "it", "pt")

DEFAULT_SUBTITLE_OPTIONS: tuple[SubtitleOption, ...] = (
    SubtitleOption(code="tr,en", label="Otomatik (Varsa Türkçe, yoksa İngilizce)", source="default", is_auto=True),
    SubtitleOption(code="tr", label="Türkçe [tr]", source="default", is_auto=True),
    SubtitleOption(code="en", label="İngilizce [en]", source="default", is_auto=True),
    SubtitleOption(code="de", label="Almanca [de]", source="default", is_auto=True),
    SubtitleOption(code="fr", label="Fransızca [fr]", source="default", is_auto=True),
    SubtitleOption(code="es", label="İspanyolca [es]", source="default", is_auto=True),
    SubtitleOption(code="ar", label="Arapça [ar]", source="default", is_auto=True),
    SubtitleOption(code="ru", label="Rusça [ru]", source="default", is_auto=True),
)

DEFAULT_MP4_LABELS: tuple[str, ...] = (
    "MP4 - En İyi Kalite (Otomatik)",
    "MP4 - 1080p (Varsa)",
    "MP4 - 720p (Varsa)",
    "MP4 - 480p (Varsa)",
    "MP4 - 360p (Düşük Boyut)",
)

DEFAULT_MP3_LABELS: tuple[str, ...] = (
    "MP3 - 320 kbps (En Yüksek)",
    "MP3 - 192 kbps (Standart)",
    "MP3 - 128 kbps (Düşük Boyut)",
)

RATE_LIMIT_CHOICES: tuple[tuple[str, int], ...] = (
    ("Sınırsız", 0),
    ("500 KB/s", 500),
    ("1 MB/s", 1024),
    ("2 MB/s", 2048),
    ("5 MB/s", 5120),
    ("10 MB/s", 10240),
)


def validate_youtube_url(raw_url: str) -> str:
    """URL'yi temizler ve geçerli bir YouTube bağlantısı olduğunu doğrular."""
    url = (raw_url or "").strip()
    if not url:
        raise InvalidUrlError("Lütfen geçerli bir YouTube bağlantısı girin.")

    if not re.match(r"^https?://", url, re.IGNORECASE):
        if any(host in url.lower() for host in ("youtube.com", "youtu.be")):
            url = "https://" + url
        else:
            raise InvalidUrlError("Bağlantı http:// veya https:// ile başlamalıdır.")

    parsed = urlparse(url)
    host = (parsed.hostname or "").lower()
    if host not in ALLOWED_YOUTUBE_HOSTS:
        raise InvalidUrlError(
            f"Desteklenmeyen alan adı: '{host or url}'. Lütfen bir YouTube bağlantısı girin."
        )

    return url


def is_playlist_url(url: str) -> bool:
    """URL'nin bir oynatma listesi içerip içermediğini kontrol eder."""
    parsed = urlparse(url)
    return "list=" in (parsed.query or "") or "/playlist" in (parsed.path or "")


def classify_clipboard_youtube_url(text: str) -> tuple[str, str] | None:
    """
    Panodaki metin geçerli bir YouTube bağlantısıysa ('playlist' | 'video', temiz_url) döndürür;
    aksi halde None döner.
    """
    raw = (text or "").strip()
    if not raw or "\n" in raw or "\r" in raw:
        return None
    lower = raw.lower()
    if "youtube.com" not in lower and "youtu.be/" not in lower:
        return None
    try:
        valid_url = validate_youtube_url(raw)
    except InvalidUrlError:
        return None
    kind = "playlist" if is_playlist_url(valid_url) else "video"
    return (kind, valid_url)


def parse_timestamp_to_seconds(value: str) -> int:
    """'MM:SS', 'HH:MM:SS' veya düz saniye metnini tamsayı saniyeye dönüştürür."""
    cleaned = (value or "").strip()
    if not cleaned:
        raise InvalidClipRangeError("Zaman değeri boş olamaz.")

    if cleaned.isdigit():
        return int(cleaned)

    if not TIME_TOKEN_RE.match(cleaned):
        raise InvalidClipRangeError(
            f"Geçersiz zaman biçimi: '{cleaned}'. Örnek kullanım: 01:30 veya 00:05:45"
        )

    parts = [int(p) for p in cleaned.split(":")]
    if len(parts) == 2:
        minutes, seconds = parts
        if seconds >= 60:
            raise InvalidClipRangeError("Saniye değeri 0-59 arasında olmalıdır.")
        return minutes * 60 + seconds

    hours, minutes, seconds = parts
    if minutes >= 60 or seconds >= 60:
        raise InvalidClipRangeError("Dakika ve saniye değerleri 0-59 arasında olmalıdır.")
    return hours * 3600 + minutes * 60 + seconds


def parse_clip_range(start_text: str, end_text: str) -> ClipRange | None:
    """Başlangıç ve bitiş metinlerinden ClipRange üretir; ikisi de boşsa None döner."""
    s = (start_text or "").strip()
    e = (end_text or "").strip()
    if not s and not e:
        return None
    if not s or not e:
        raise InvalidClipRangeError("Klip kesme için hem başlangıç hem bitiş zamanı girilmelidir.")

    start_sec = parse_timestamp_to_seconds(s)
    end_sec = parse_timestamp_to_seconds(e)
    try:
        return ClipRange(start_seconds=start_sec, end_seconds=end_sec)
    except ValueError as exc:
        raise InvalidClipRangeError(str(exc)) from exc


def get_default_labels(mode: DownloadMode) -> tuple[str, ...]:
    """Canlı format listesi çekilmeden önce gösterilecek varsayılan kalite seçenekleri."""
    return DEFAULT_MP3_LABELS if mode == DownloadMode.MP3 else DEFAULT_MP4_LABELS


def get_default_subtitle_options() -> tuple[SubtitleOption, ...]:
    """Video önizlemesi çekilmeden önce sunulan varsayılan altyazı dili seçenekleri."""
    return DEFAULT_SUBTITLE_OPTIONS


def get_language_display_name(lang_code: str) -> str:
    """Dil kodunu (örn. 'en-orig', 'tr', 'en-US') Türkçe okunabilir ada çevirir."""
    raw = (lang_code or "").strip()
    lower = raw.lower()
    if lower in LANGUAGE_NAMES_TR:
        return LANGUAGE_NAMES_TR[lower]
    base = lower.split("-")[0]
    if base in LANGUAGE_NAMES_TR:
        return LANGUAGE_NAMES_TR[base]
    return raw.upper()


def _lang_sort_key(lang_code: str) -> tuple[int, str]:
    base = lang_code.lower().split("-")[0]
    try:
        rank = PRIORITY_LANG_ORDER.index(base)
    except ValueError:
        rank = len(PRIORITY_LANG_ORDER)
    return (rank, lang_code.lower())


def _is_original_auto_track(lang_code: str, tracks: object, video_language: str) -> bool:
    """YouTube automatic_captions girdisinin çeviri değil orijinal konuşma dili olup olmadığını anlar."""
    lower = lang_code.lower()
    if lower.endswith("-orig"):
        return True
    if video_language and lower.split("-")[0] == video_language.lower().split("-")[0]:
        return True
    if isinstance(tracks, list) and tracks:
        urls = [str(t.get("url") or "") for t in tracks if isinstance(t, dict) and t.get("url")]
        if urls and all("tlang=" not in u for u in urls):
            return True
    return False


def parse_subtitle_options(info: dict) -> tuple[tuple[SubtitleOption, ...], str]:
    """
    Video meta verisindeki altyazıları üç öncelikli gruba ayırır:
    1) Manuel yüklenmiş gerçek altyazılar (en güvenilir)
    2) Videonun kendi konuşma dilindeki otomatik altyazılar
    3) YouTube otomatik çeviri dilleri (isteğe bağlı seçilebilir)
    """
    subtitles_dict = info.get("subtitles") or {}
    auto_caps_dict = info.get("automatic_captions") or {}
    video_lang = str(info.get("language") or "")

    manual_opts: list[SubtitleOption] = []
    auto_orig_opts: list[SubtitleOption] = []
    auto_trans_opts: list[SubtitleOption] = []

    manual_codes: set[str] = set()
    for code in sorted(subtitles_dict.keys(), key=_lang_sort_key):
        if code.lower() == "live_chat" or not subtitles_dict.get(code):
            continue
        manual_codes.add(code.lower())
        name = get_language_display_name(code)
        manual_opts.append(
            SubtitleOption(
                code=code,
                label=f"{name} (Manuel) [{code}]",
                source="manual",
                is_auto=False,
            )
        )

    for code in sorted(auto_caps_dict.keys(), key=_lang_sort_key):
        if code.lower() == "live_chat":
            continue
        tracks = auto_caps_dict.get(code)
        if not tracks:
            continue
        is_orig = _is_original_auto_track(code, tracks, video_lang)
        name = get_language_display_name(code)
        if is_orig:
            auto_orig_opts.append(
                SubtitleOption(
                    code=code,
                    label=f"{name} (Otomatik - Orijinal) [{code}]",
                    source="auto_orig",
                    is_auto=True,
                )
            )
        else:
            auto_trans_opts.append(
                SubtitleOption(
                    code=code,
                    label=f"{name} (Otomatik Çeviri) [{code}]",
                    source="auto_trans",
                    is_auto=True,
                )
            )

    all_opts = tuple(manual_opts + auto_orig_opts + auto_trans_opts)

    summary_parts: list[str] = []
    if manual_opts:
        codes = ", ".join(o.code for o in manual_opts[:4])
        extra = f" +{len(manual_opts) - 4}" if len(manual_opts) > 4 else ""
        summary_parts.append(f"Manuel: {codes}{extra}")
    if auto_orig_opts:
        codes = ", ".join(o.code for o in auto_orig_opts[:3])
        summary_parts.append(f"Otomatik: {codes}")
    if auto_trans_opts:
        summary_parts.append(f"+{len(auto_trans_opts)} otomatik çeviri")

    summary = " · ".join(summary_parts) if summary_parts else "Altyazı yok"
    return all_opts, summary


def resolve_format_selection(
    mode: DownloadMode,
    selected_label: str,
    selected_format: MediaFormat | None = None,
    profile: VideoProfile = VideoProfile.STANDARD,
) -> tuple[DownloadMode, str, int | None]:
    """
    Kullanıcı seçimi ve uyumluluk profiline göre (mode, yt-dlp format_selector, bitrate) üretir.
    Akıllı Tahta / PowerPoint profili seçiliyse H.264 (avc1) + AAC (m4a) önceliklendirilir.
    """
    if selected_format is not None:
        if selected_format.mode == DownloadMode.MP3:
            return (DownloadMode.MP3, selected_format.format_selector, selected_format.bitrate or 192)
        return (DownloadMode.MP4, selected_format.format_selector, None)

    label = (selected_label or "").strip()

    if mode == DownloadMode.MP3:
        if "320" in label:
            return (DownloadMode.MP3, "ba/b", 320)
        if "128" in label:
            return (DownloadMode.MP3, "ba/b", 128)
        return (DownloadMode.MP3, "ba/b", 192)

    match = RESOLUTION_RE.search(label)
    height = int(match.group(1)) if match else None

    if profile == VideoProfile.SMARTBOARD_H264:
        if height:
            selector = (
                f"bv*[vcodec^=avc1][height<={height}]+ba[ext=m4a]/"
                f"bv*[vcodec^=avc1][height<={height}]+ba/"
                f"bv*[height<={height}]+ba/b[height<={height}]"
            )
            return (DownloadMode.MP4, selector, None)
        return (
            DownloadMode.MP4,
            "bv*[vcodec^=avc1]+ba[ext=m4a]/bv*[vcodec^=avc1]+ba/bv*+ba/b",
            None,
        )

    if height:
        return (DownloadMode.MP4, f"bv*[height<={height}]+ba/b[height<={height}]", None)
    return (DownloadMode.MP4, "bv*+ba/b", None)


def build_fallback_format(
    mode: DownloadMode,
    selected_label: str,
    profile: VideoProfile = VideoProfile.STANDARD,
) -> str:
    """Seçilen çözünürlüğü aşmayan temiz yedek format ifadesi üretir."""
    if mode == DownloadMode.MP3:
        return "ba/b"

    match = RESOLUTION_RE.search(selected_label or "")
    if match:
        height = int(match.group(1))
        if profile == VideoProfile.SMARTBOARD_H264:
            return (
                f"bv*[vcodec^=avc1][height<={height}]+ba/"
                f"bv*[height<={height}]+ba/b[height<={height}]"
            )
        return f"bv*[height<={height}]+ba/b[height<={height}]"

    if profile == VideoProfile.SMARTBOARD_H264:
        return "bv*[vcodec^=avc1]+ba/bv*+ba/b"
    return "bv*+ba/b"


def normalize_playlist_quality_label(mode: DownloadMode, selected_label: str) -> str:
    """
    Tekil video önizlemesinden kalan format ID / dosya boyutu etiketlerini (örn. '720p (mp4, AV1) · ~3.1 MB [398]')
    oynatma listesi için temiz genel kalite etiketine ('MP4 - 720p (Varsa)') dönüştürür.
    """
    label = (selected_label or "").strip()
    if mode == DownloadMode.MP3:
        if "320" in label:
            return DEFAULT_MP3_LABELS[0]
        if "128" in label:
            return DEFAULT_MP3_LABELS[2]
        return DEFAULT_MP3_LABELS[1]

    if label in DEFAULT_MP4_LABELS:
        return label

    match = RESOLUTION_RE.search(label)
    if match:
        height = int(match.group(1))
        if height >= 1080:
            return "MP4 - 1080p (Varsa)"
        if height >= 720:
            return "MP4 - 720p (Varsa)"
        if height >= 480:
            return "MP4 - 480p (Varsa)"
        return "MP4 - 360p (Düşük Boyut)"

    return DEFAULT_MP4_LABELS[0]


def parse_video_preview(url: str, info: dict) -> VideoPreview:
    """yt-dlp extract_info çıktısından temiz VideoPreview + video/ses akış listesi üretir."""
    formats = info.get("formats") or []
    video_formats: list[MediaFormat] = []
    audio_formats: list[MediaFormat] = []
    seen_video_labels: set[str] = set()
    seen_audio_labels: set[str] = set()

    for fmt in reversed(formats):
        vcodec = fmt.get("vcodec")
        acodec = fmt.get("acodec")
        fid = str(fmt.get("format_id") or "").strip()
        if not fid:
            continue

        filesize = fmt.get("filesize") or fmt.get("filesize_approx")
        size_part = f" · ~{format_bytes(filesize)}" if filesize else ""

        # Video akışları
        if vcodec and vcodec != "none":
            height = fmt.get("height")
            if not height:
                continue
            ext = str(fmt.get("ext") or "mp4")
            fps = fmt.get("fps")
            fps_int = int(round(fps)) if fps else None
            fps_part = f", {fps_int}fps" if fps_int else ""
            codec_short = _short_video_codec(str(vcodec))
            codec_part = f", {codec_short}" if codec_short else ""
            selector = fid if (acodec and acodec != "none") else f"{fid}+ba/{fid}"
            label = f"{int(height)}p ({ext}{fps_part}{codec_part}){size_part} [{fid}]"
            if label not in seen_video_labels:
                seen_video_labels.add(label)
                video_formats.append(
                    MediaFormat(
                        label=label,
                        mode=DownloadMode.MP4,
                        format_selector=selector,
                        height=int(height),
                        fps=fps_int,
                        ext=ext,
                        vcodec=str(vcodec),
                        acodec=str(acodec or "none"),
                        filesize_bytes=int(filesize) if filesize else None,
                        format_id=fid,
                    )
                )
            continue

        # Sadece ses akışları
        if vcodec == "none" and acodec and acodec != "none":
            abr = fmt.get("abr") or fmt.get("tbr")
            ext = str(fmt.get("ext") or "m4a")
            bitrate = int(round(abr)) if abr else 192
            abr_part = f", {bitrate}kbps" if abr else ""
            label = f"Ses - MP3 ({ext}{abr_part}){size_part} [{fid}]"
            if label not in seen_audio_labels:
                seen_audio_labels.add(label)
                audio_formats.append(
                    MediaFormat(
                        label=label,
                        mode=DownloadMode.MP3,
                        format_selector=fid,
                        bitrate=bitrate,
                        ext=ext,
                        vcodec="none",
                        acodec=str(acodec),
                        filesize_bytes=int(filesize) if filesize else None,
                        format_id=fid,
                    )
                )

    # Video formatlarını çözünürlüğe ve FPS'e göre yüksekten düşüğe sırala
    video_formats.sort(key=lambda f: (f.height or 0, f.fps or 0), reverse=True)
    audio_formats.sort(key=lambda f: f.bitrate or 0, reverse=True)

    subtitle_options, subtitle_summary = parse_subtitle_options(info)
    available_codes = tuple(dict.fromkeys(opt.code for opt in subtitle_options))

    return VideoPreview(
        url=url,
        video_id=str(info.get("id") or ""),
        title=str(info.get("title") or "Başlıksız Video"),
        uploader=str(info.get("uploader") or info.get("channel") or "Bilinmeyen Kanal"),
        duration_seconds=int(info["duration"]) if info.get("duration") is not None else None,
        thumbnail_url=info.get("thumbnail"),
        video_formats=tuple(video_formats),
        audio_formats=tuple(audio_formats),
        available_subtitles=available_codes,
        subtitle_options=subtitle_options,
        subtitle_summary=subtitle_summary,
    )


def get_short_video_codec(vcodec: str) -> str:
    lower = (vcodec or "").lower()
    if lower.startswith("avc1") or "h264" in lower:
        return "H.264"
    if lower.startswith("vp9") or lower.startswith("vp09"):
        return "VP9"
    if lower.startswith("av01"):
        return "AV1"
    if lower.startswith("hev1") or lower.startswith("hvc1"):
        return "HEVC"
    return ""


def is_smartboard_compatible_format(fmt: MediaFormat) -> bool:
    """Seçilen akışın Akıllı Tahta / PowerPoint (H.264) uyumlu olup olmadığını döndürür."""
    if fmt.mode == DownloadMode.MP3:
        return True
    if not fmt.vcodec:
        return True
    return get_short_video_codec(fmt.vcodec) == "H.264"


def select_preferred_video_format(
    formats: tuple[MediaFormat, ...],
    profile: VideoProfile,
) -> MediaFormat | None:
    """Profil tercihine göre önizlemede varsayılan seçilecek video akışını belirler."""
    if not formats:
        return None
    if profile == VideoProfile.SMARTBOARD_H264:
        for fmt in formats:
            if is_smartboard_compatible_format(fmt):
                return fmt
    return formats[0]


def find_smartboard_alternative(
    formats: tuple[MediaFormat, ...],
    target: MediaFormat,
) -> MediaFormat | None:
    """Verilen uyumsuz akış için aynı veya en yakın çözünürlükte H.264 eşdeğerini arar."""
    h264_formats = [fmt for fmt in formats if is_smartboard_compatible_format(fmt)]
    if not h264_formats:
        return None
    if target.height is not None:
        same_height = [fmt for fmt in h264_formats if fmt.height == target.height]
        if same_height:
            return same_height[0]
        lower_or_equal = [
            fmt for fmt in h264_formats if fmt.height is not None and fmt.height <= target.height
        ]
        if lower_or_equal:
            return lower_or_equal[0]
    return h264_formats[0]


def _short_video_codec(vcodec: str) -> str:
    return get_short_video_codec(vcodec)


def format_duration_seconds(seconds: int | None) -> str:
    """Saniye cinsinden süreyi 'MM:SS' veya 'HH:MM:SS' biçimine çevirir."""
    if seconds is None or seconds < 0:
        return "Bilinmiyor"
    total = int(seconds)
    hours, rem = divmod(total, 3600)
    minutes, secs = divmod(rem, 60)
    if hours > 0:
        return f"{hours:02d}:{minutes:02d}:{secs:02d}"
    return f"{minutes:02d}:{secs:02d}"


def parse_index_selection(spec: str, total_count: int) -> set[int]:
    """
    '1-5, 8, 10-12' biçimindeki 1-tabanlı seçim ifadesini geçerli indeks kümesine çevirir.
    Geçersiz sözdizimi veya sınır dışı sayı için ValueError fırlatır.
    """
    cleaned = (spec or "").strip()
    if not cleaned:
        raise ValueError("Lütfen seçim aralığı girin (örn. 1-5, 8).")
    if total_count <= 0:
        return set()

    selected: set[int] = set()
    for raw_part in cleaned.split(","):
        part = raw_part.strip()
        if not part:
            continue
        if "-" in part:
            bounds = part.split("-")
            if len(bounds) != 2 or not bounds[0].strip().isdigit() or not bounds[1].strip().isdigit():
                raise ValueError(f"Geçersiz aralık ifadesi: '{part}'")
            start, end = int(bounds[0].strip()), int(bounds[1].strip())
            if start < 1 or end < start or end > total_count:
                raise ValueError(f"Aralık 1-{total_count} sınırları içinde olmalıdır: '{part}'")
            selected.update(range(start, end + 1))
        else:
            if not part.isdigit():
                raise ValueError(f"Geçersiz numara: '{part}'")
            num = int(part)
            if num < 1 or num > total_count:
                raise ValueError(f"Numara 1-{total_count} aralığında olmalıdır: '{part}'")
            selected.add(num)

    if not selected:
        raise ValueError("Geçerli en az bir video numarası girin.")
    return selected


def check_disk_space_sufficient(
    free_mb: float,
    estimated_bytes: int | None,
    *,
    safety_margin_mb: float = 150.0,
) -> tuple[bool, float]:
    """
    Hedef diskteki boş alanın tahmini indirme boyutu + güvenlik payı için yeterli olup olmadığını döndürür.
    """
    if estimated_bytes is None or estimated_bytes <= 0:
        return (free_mb >= safety_margin_mb, safety_margin_mb)
    required_mb = (estimated_bytes / (1024 * 1024)) + safety_margin_mb
    return (free_mb >= required_mb, required_mb)


def validate_clip_against_duration(
    clip: ClipRange,
    duration_seconds: int | None,
) -> tuple[str, ClipRange | None]:
    """
    Klip zaman aralığını video toplam süresiyle karşılaştırır:
    - 'ok': aralık geçerli
    - 'clamp_end': bitiş süresi video süresini aşıyor (kırpılmış ClipRange döner)
    - 'out_of_range': başlangıç süresi video süresini aşıyor veya eşit
    """
    if duration_seconds is None or duration_seconds <= 0:
        return ("ok", clip)
    if clip.start_seconds >= duration_seconds:
        return ("out_of_range", None)
    if clip.end_seconds > duration_seconds:
        return (
            "clamp_end",
            ClipRange(start_seconds=clip.start_seconds, end_seconds=int(duration_seconds)),
        )
    return ("ok", clip)


def build_default_playlist_configs(
    entries: list[PlaylistEntry],
    settings: AppSettings,
) -> list[PlaylistItemConfig]:
    """
    Oynatma listesi öğelerini tekil video sekmesindeki bayat seçimlerden tamamen bağımsız olarak
    temiz uygulama varsayılanlarıyla (`AppSettings`) başlatır.
    """
    try:
        default_mode = DownloadMode(settings.default_mode)
    except ValueError:
        default_mode = DownloadMode.MP4
    try:
        default_profile = VideoProfile(settings.default_profile)
    except ValueError:
        default_profile = VideoProfile.STANDARD
    try:
        default_cut_mode = ClipCutMode(settings.clip_cut_mode)
    except ValueError:
        default_cut_mode = ClipCutMode.ACCURATE_H264

    default_quality = get_default_labels(default_mode)[0]
    default_langs = tuple(
        part.strip() for part in (settings.subtitle_langs or "tr,en").split(",") if part.strip()
    ) or ("tr", "en")
    dl_subs = bool(settings.download_subtitles)
    embed_subs = dl_subs and bool(settings.embed_subtitles) and default_mode == DownloadMode.MP4

    return [
        PlaylistItemConfig(
            entry=entry,
            selected=True,
            mode=default_mode,
            quality_label=default_quality,
            profile=default_profile,
            download_subtitles=dl_subs,
            embed_subtitles=embed_subs,
            subtitle_langs=default_langs if dl_subs else (),
            include_auto_subtitles=True,
            clip_range=None,
            clip_cut_mode=default_cut_mode,
        )
        for entry in entries
    ]


def apply_bulk_playlist_settings(
    configs: list[PlaylistItemConfig],
    *,
    only_selected: bool,
    mode: DownloadMode,
    quality_label: str,
    profile: VideoProfile,
    download_subtitles: bool,
    embed_subtitles: bool,
    subtitle_langs: tuple[str, ...],
    include_auto_subtitles: bool,
    clip_range: ClipRange | None,
    clip_cut_mode: ClipCutMode,
) -> tuple[int, int, int]:
    """
    Oynatma listesi öğelerine toplu kalite, profil, altyazı ve klip ayarı uygular.
    Süresi klip bitişinden kısa olan videolarda bitişi otomatik video süresine kırpar;
    başlangıç video süresini aşıyorsa o videoda klip uygulamaz.
    Dönüş: (güncellenen_sayı, bitişi_kırpılan_sayı, süresi_kısa_olduğu_için_klip_atlanılan_sayı)
    """
    clean_quality = normalize_playlist_quality_label(mode, quality_label)
    clean_langs = tuple(c.strip() for c in subtitle_langs if c.strip()) if download_subtitles else ()
    clean_dl_subs = bool(download_subtitles and clean_langs)
    clean_embed = bool(clean_dl_subs and embed_subtitles and mode == DownloadMode.MP4)

    updated = 0
    clamped = 0
    skipped_clip = 0

    for cfg in configs:
        if only_selected and not cfg.selected:
            continue

        cfg.mode = mode
        cfg.quality_label = clean_quality
        cfg.profile = profile if mode == DownloadMode.MP4 else VideoProfile.STANDARD
        cfg.download_subtitles = clean_dl_subs
        cfg.embed_subtitles = clean_embed
        cfg.subtitle_langs = clean_langs
        cfg.include_auto_subtitles = bool(include_auto_subtitles) if clean_dl_subs else False
        cfg.clip_cut_mode = clip_cut_mode

        if clip_range is None:
            cfg.clip_range = None
        else:
            status, adjusted = validate_clip_against_duration(
                clip_range, cfg.entry.duration_seconds
            )
            if status == "out_of_range":
                cfg.clip_range = None
                skipped_clip += 1
            elif status == "clamp_end":
                cfg.clip_range = adjusted
                clamped += 1
            else:
                cfg.clip_range = adjusted
        updated += 1

    return (updated, clamped, skipped_clip)


def format_quality_with_profile(
    mode: DownloadMode,
    quality_label: str,
    profile: VideoProfile,
) -> str:
    """Kalite etiketine Akıllı Tahta H.264 profili aktifse belirgin etiket ekler."""
    if mode == DownloadMode.MP4 and profile == VideoProfile.SMARTBOARD_H264:
        return f"{quality_label} [H.264]"
    return quality_label


def format_extras_summary(
    *,
    download_subtitles: bool,
    embed_subtitles: bool,
    subtitle_langs: tuple[str, ...],
    clip_range: ClipRange | None,
    clip_cut_mode: ClipCutMode,
) -> str:
    """Altyazı ve klip ayarlarını tablo hücresi için kısa özete dönüştürür."""
    parts: list[str] = []
    if download_subtitles and subtitle_langs:
        langs_txt = ",".join(subtitle_langs)
        embed_txt = "+Göm" if embed_subtitles else ""
        parts.append(f"Altyazı:{langs_txt}{embed_txt}")
    if clip_range is not None:
        start_txt = format_duration_seconds(clip_range.start_seconds)
        end_txt = format_duration_seconds(clip_range.end_seconds)
        mode_tag = "Hızlı" if clip_cut_mode == ClipCutMode.FAST_COPY else "H.264"
        parts.append(f"Klip:{start_txt}-{end_txt}({mode_tag})")
    return " · ".join(parts) if parts else "-"


def format_queue_extras_summary(item: QueueItem) -> str:
    """QueueItem için altyazı/klip özet metni üretir."""
    return format_extras_summary(
        download_subtitles=item.download_subtitles,
        embed_subtitles=item.embed_subtitles,
        subtitle_langs=item.subtitle_langs,
        clip_range=item.clip_range,
        clip_cut_mode=item.clip_cut_mode,
    )


__all__ = [
    "RATE_LIMIT_CHOICES",
    "extract_youtube_video_id",
    "validate_youtube_url",
    "is_playlist_url",
    "classify_clipboard_youtube_url",
    "parse_timestamp_to_seconds",
    "parse_clip_range",
    "get_default_labels",
    "get_default_subtitle_options",
    "get_language_display_name",
    "parse_subtitle_options",
    "resolve_format_selection",
    "build_fallback_format",
    "normalize_playlist_quality_label",
    "parse_video_preview",
    "get_short_video_codec",
    "is_smartboard_compatible_format",
    "select_preferred_video_format",
    "find_smartboard_alternative",
    "format_duration_seconds",
    "parse_index_selection",
    "check_disk_space_sufficient",
    "validate_clip_against_duration",
    "build_default_playlist_configs",
    "apply_bulk_playlist_settings",
    "format_quality_with_profile",
    "format_extras_summary",
    "format_queue_extras_summary",
]
