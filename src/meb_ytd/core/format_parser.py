"""URL doğrulama, zaman aralığı ayrıştırma ve yt-dlp format/kalite çözümleme."""

from __future__ import annotations

import re
from urllib.parse import urlparse

from meb_ytd.domain.exceptions import InvalidClipRangeError, InvalidUrlError
from meb_ytd.domain.models import (
    AppSettings,
    AudioTrackOption,
    ClipCutMode,
    ClipRange,
    DownloadMode,
    MediaFormat,
    OutputFormat,
    PlaylistEntry,
    PlaylistItemConfig,
    QueueItem,
    SubtitleOption,
    VideoPreview,
    VideoProfile,
    extract_youtube_video_id,
    resolve_output_format,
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

DEFAULT_AUDIO_TRACK_OPTIONS: tuple[AudioTrackOption, ...] = (
    AudioTrackOption(
        code="",
        label="Varsayılan (YouTube Seçimi)",
        source="default",
    ),
    AudioTrackOption(
        code="orig",
        label="Orijinal Ses (Yapay Zeka Dublajsız)",
        source="original",
        is_original=True,
    ),
    AudioTrackOption(
        code="tr",
        label="Türkçe (Varsa Dublaj, Yoksa Orijinal) [tr]",
        source="dubbed",
    ),
    AudioTrackOption(
        code="en",
        label="İngilizce (Varsa, Yoksa Orijinal) [en]",
        source="dubbed",
    ),
    AudioTrackOption(
        code="de",
        label="Almanca (Varsa, Yoksa Orijinal) [de]",
        source="dubbed",
    ),
    AudioTrackOption(
        code="fr",
        label="Fransızca (Varsa, Yoksa Orijinal) [fr]",
        source="dubbed",
    ),
    AudioTrackOption(
        code="es",
        label="İspanyolca (Varsa, Yoksa Orijinal) [es]",
        source="dubbed",
    ),
    AudioTrackOption(
        code="ar",
        label="Arapça (Varsa, Yoksa Orijinal) [ar]",
        source="dubbed",
    ),
    AudioTrackOption(
        code="ru",
        label="Rusça (Varsa, Yoksa Orijinal) [ru]",
        source="dubbed",
    ),
    AudioTrackOption(
        code="tr+orig",
        label="Çift Ses (MP4): Türkçe + Orijinal [tr+orig]",
        source="multi",
        is_multi=True,
    ),
    AudioTrackOption(
        code="tr+en",
        label="Çift Ses (MP4): Türkçe + İngilizce [tr+en]",
        source="multi",
        is_multi=True,
    ),
    AudioTrackOption(
        code="en+orig",
        label="Çift Ses (MP4): İngilizce + Orijinal [en+orig]",
        source="multi",
        is_multi=True,
    ),
    AudioTrackOption(
        code="de+tr",
        label="Çift Ses (MP4): Almanca + Türkçe [de+tr]",
        source="multi",
        is_multi=True,
    ),
)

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

VIDEO_OUTPUT_FORMATS: tuple[OutputFormat, ...] = (
    OutputFormat.MP4,
    OutputFormat.MKV,
)

AUDIO_OUTPUT_FORMATS: tuple[OutputFormat, ...] = (
    OutputFormat.MP3,
    OutputFormat.M4A,
    OutputFormat.WAV,
    OutputFormat.FLAC,
)

DEFAULT_MP4_LABELS: tuple[str, ...] = (
    "MP4 - En İyi Kalite (Otomatik)",
    "MP4 - 1080p (Varsa)",
    "MP4 - 720p (Varsa)",
    "MP4 - 480p (Varsa)",
    "MP4 - 360p (Düşük Boyut)",
)

DEFAULT_MKV_LABELS: tuple[str, ...] = (
    "MKV - En İyi Kalite (Kayıpsız Remux)",
    "MKV - 1080p (Varsa)",
    "MKV - 720p (Varsa)",
    "MKV - 480p (Varsa)",
    "MKV - 360p (Düşük Boyut)",
)

DEFAULT_MP3_LABELS: tuple[str, ...] = (
    "MP3 - 320 kbps (En Yüksek)",
    "MP3 - 192 kbps (Standart)",
    "MP3 - 128 kbps (Düşük Boyut)",
)

DEFAULT_M4A_LABELS: tuple[str, ...] = (
    "M4A - En İyi Kalite (Kayıpsız Hızlı Remux)",
    "M4A - 192 kbps",
    "M4A - 128 kbps",
)

DEFAULT_WAV_LABELS: tuple[str, ...] = (
    "WAV - Kayıpsız PCM (Ses Düzenleme)",
)

DEFAULT_FLAC_LABELS: tuple[str, ...] = (
    "FLAC - Kayıpsız Sıkıştırma (En Yüksek Kalite)",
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


def get_default_labels(
    mode: DownloadMode,
    output_format: OutputFormat | None = None,
) -> tuple[str, ...]:
    """Canlı format listesi çekilmeden önce gösterilecek varsayılan kalite seçenekleri."""
    out_fmt = resolve_output_format(mode, output_format)
    mapping: dict[OutputFormat, tuple[str, ...]] = {
        OutputFormat.MP4: DEFAULT_MP4_LABELS,
        OutputFormat.MKV: DEFAULT_MKV_LABELS,
        OutputFormat.MP3: DEFAULT_MP3_LABELS,
        OutputFormat.M4A: DEFAULT_M4A_LABELS,
        OutputFormat.WAV: DEFAULT_WAV_LABELS,
        OutputFormat.FLAC: DEFAULT_FLAC_LABELS,
    }
    return mapping.get(out_fmt, DEFAULT_MP4_LABELS)


def get_output_formats_for_mode(mode: DownloadMode) -> tuple[OutputFormat, ...]:
    """Seçilen ana moda (Video / Ses) uygun çıktı formatlarını döndürür."""
    return AUDIO_OUTPUT_FORMATS if mode == DownloadMode.MP3 else VIDEO_OUTPUT_FORMATS


def format_subtitle_selection_label(langs: tuple[str, ...]) -> str:
    """Çoklu veya tekil altyazı dillerini arayüz açılır kutusu için okunabilir etikete çevirir."""
    cleaned = tuple(dict.fromkeys(c.strip() for c in langs if c.strip()))
    if not cleaned:
        return DEFAULT_SUBTITLE_OPTIONS[0].label
    joined = ",".join(cleaned)
    for opt in DEFAULT_SUBTITLE_OPTIONS:
        if opt.code.lower() == joined.lower():
            return opt.label
    names = [get_language_display_name(code) for code in cleaned]
    if len(cleaned) >= 2:
        return f"Çoklu Altyazı: {' + '.join(names)} [{joined}]"
    return f"{names[0]} [{cleaned[0]}]"


def parse_subtitle_lang_spec(spec: str) -> tuple[str, ...]:
    """'tr,en,de' veya 'tr+en' gibi altyazı dil kodlarını temiz tekil demete çevirir."""
    raw = (spec or "").strip()
    if not raw:
        return ()
    parts = [p.strip() for p in re.split(r"[,+;]+", raw) if p.strip()]
    return tuple(dict.fromkeys(parts))


def get_default_subtitle_options() -> tuple[SubtitleOption, ...]:
    """Video önizlemesi çekilmeden önce sunulan varsayılan altyazı dili seçenekleri."""
    return DEFAULT_SUBTITLE_OPTIONS


def get_default_audio_track_options() -> tuple[AudioTrackOption, ...]:
    """Önizleme öncesi, ayarlar ve oynatma listesi için varsayılan ses/dublaj dili seçenekleri."""
    return DEFAULT_AUDIO_TRACK_OPTIONS


def parse_audio_lang_spec(spec: str) -> tuple[tuple[str, ...], bool]:
    """
    'tr', 'orig', 'tr+en', 'tr+orig', 'tr,en,de' gibi ses dili kodunu
    (temiz_diller_demeti, coklu_ses_mi) ikilisine çevirir.
    """
    raw = (spec or "").strip().lower()
    if not raw or raw in {"default", "auto"}:
        return ((), False)

    parts = [p.strip() for p in re.split(r"[+,;]+", raw) if p.strip()]
    unique: list[str] = []
    for part in parts:
        if part in {"default", "auto"}:
            continue
        if part not in unique:
            unique.append(part)
    if not unique:
        return ((), False)
    return (tuple(unique), len(unique) >= 2)


def format_audio_lang_code(
    audio_langs: tuple[str, ...],
    multi_audio: bool = False,
) -> str:
    """Ses dili seçimini saklanabilir kompakt koda dönüştürür (örn. '', 'tr', 'tr+en')."""
    cleaned = tuple(dict.fromkeys(c.strip().lower() for c in audio_langs if c.strip()))
    if not cleaned:
        return ""
    if multi_audio and len(cleaned) >= 2:
        return "+".join(cleaned)
    return cleaned[0]


def format_audio_selection_label(
    audio_langs: tuple[str, ...],
    multi_audio: bool = False,
) -> str:
    """Seçili ses/dublaj dillerini arayüz açılır kutusu için okunabilir etikete çevirir."""
    code = format_audio_lang_code(audio_langs, multi_audio=multi_audio)
    for opt in DEFAULT_AUDIO_TRACK_OPTIONS:
        if opt.code.lower() == code.lower():
            return opt.label
    if not code:
        return DEFAULT_AUDIO_TRACK_OPTIONS[0].label

    langs = [p for p in code.split("+") if p]
    names: list[str] = []
    for lang in langs:
        if lang == "orig":
            names.append("Orijinal")
        elif lang.endswith("-desc"):
            base = lang[: -len("-desc")]
            names.append(f"{get_language_display_name(base)} (Betimleme)")
        else:
            names.append(get_language_display_name(lang))

    if len(langs) >= 2:
        prefix = "Çift Ses (MP4)" if len(langs) == 2 else "Çoklu Dublaj (MP4)"
        return f"{prefix}: {' + '.join(names)} [{code}]"
    return f"{names[0]} [{code}]"


def apply_audio_lang_tag(
    template: str,
    audio_langs: tuple[str, ...],
    *,
    multi_audio: bool = False,
) -> str:
    """
    Aynı videonun farklı dublajları indirildiğinde dosyaların üzerine yazılmasını önlemek için
    şablona temiz dil etiketi (örn. ' [tr]' veya ' [tr+en]') ekler.
    Varsayılan ('') veya tekli 'orig' seçimlerinde dosya adına dokunmaz.
    """
    tpl = (template or "%(title)s.%(ext)s").strip()
    if "%(language)s" in tpl:
        return tpl
    code = format_audio_lang_code(audio_langs, multi_audio=multi_audio)
    if not code or (code == "orig" and not multi_audio):
        return tpl

    tag = f"[{code}]"
    if tag in tpl:
        return tpl

    ext_token = ".%(ext)s"
    if tpl.endswith(ext_token):
        return f"{tpl[: -len(ext_token)]} {tag}{ext_token}"
    return f"{tpl} {tag}"


def _build_single_audio_term(
    lang_code: str,
    *,
    prefer_m4a: bool,
    exclude_langs: tuple[str, ...] = (),
) -> str:
    """Tek bir ses dili için yt-dlp 'ba[...]' akış seçicisi üretir."""
    code = (lang_code or "").strip().lower()
    ext_filter = "[ext=m4a]" if prefer_m4a else ""
    excl = "".join(
        f"[language!^=?{ex}]"
        for ex in exclude_langs
        if ex and ex != "orig" and not ex.endswith("-desc")
    )

    if code == "orig":
        return f"ba{ext_filter}[format_note*=original][format_note!*=?descriptive]{excl}"
    if code.endswith("-desc"):
        base = code[: -len("-desc")]
        return f"ba{ext_filter}[language^={base}][format_note*=descriptive]"
    return f"ba{ext_filter}[language^={code}][format_note!*=?descriptive]"


def _build_audio_selector_variants(
    audio_langs: tuple[str, ...],
    *,
    multi_audio: bool,
    prefer_m4a: bool,
) -> list[str]:
    """
    Seçilen tek veya çoklu ses dilleri için öncelik sıralı yt-dlp ses seçici varyantları üretir.
    Çoklu dublajda tüm dillerin birleşimini önce dener, eksik dil varsa mevcut olanlara zarifçe düşer.
    """
    cleaned = tuple(dict.fromkeys(c.strip().lower() for c in audio_langs if c.strip()))
    if not cleaned:
        return ["ba[ext=m4a]", "ba"] if prefer_m4a else ["ba"]

    variants: list[str] = []
    explicit_non_orig = tuple(c for c in cleaned if c != "orig" and not c.endswith("-desc"))

    def _add(expr: str) -> None:
        if expr and expr not in variants:
            variants.append(expr)

    if multi_audio and len(cleaned) >= 2:
        # 1) Tüm istenen diller birlikte (m4a öncelikli + genel codec)
        for use_m4a in ([True, False] if prefer_m4a else [False]):
            terms = [
                _build_single_audio_term(
                    code,
                    prefer_m4a=use_m4a,
                    exclude_langs=explicit_non_orig if code == "orig" else (),
                )
                for code in cleaned
            ]
            _add("+".join(terms))

        # 2) Dillerden biri o videoda yoksa en azından birincil (veya mevcut) dille devam et
        for code in cleaned:
            if prefer_m4a:
                _add(_build_single_audio_term(code, prefer_m4a=True))
            _add(_build_single_audio_term(code, prefer_m4a=False))
            if code == "orig":
                _add("ba[ext=m4a][language_preference>=5]" if prefer_m4a else "ba[language_preference>=5]")
    else:
        code = cleaned[0]
        if prefer_m4a:
            _add(_build_single_audio_term(code, prefer_m4a=True))
        _add(_build_single_audio_term(code, prefer_m4a=False))
        if code == "orig":
            if prefer_m4a:
                _add("ba[ext=m4a][language_preference>=5]")
            _add("ba[language_preference>=5]")
        elif not code.endswith("-desc"):
            _add(f"ba[language^={code}]")

    if prefer_m4a:
        _add("ba[ext=m4a]")
    _add("ba")
    return variants


def parse_audio_track_options(info: dict) -> tuple[tuple[AudioTrackOption, ...], str]:
    """
    Video meta verisindeki ses/dublaj akışlarını ayrıştırır:
    - Orijinal konuşma dili, manuel dublajlar, yapay zeka (otomatik) dublajlar ve sesli betimleme.
    - Birden fazla dil varsa hazır çift/çoklu ses (MP4) seçeneklerini de ekler.
    """
    formats = info.get("formats") or []
    video_lang = str(info.get("language") or "").strip().lower()

    audio_entries: list[dict] = [
        f
        for f in formats
        if isinstance(f, dict)
        and f.get("acodec")
        and f.get("acodec") != "none"
        and (f.get("vcodec") in (None, "", "none"))
    ]
    if not audio_entries:
        audio_entries = [
            f
            for f in formats
            if isinstance(f, dict) and f.get("acodec") and f.get("acodec") != "none"
        ]

    # (lang_key, is_descriptive) -> best metadata
    grouped: dict[tuple[str, bool], dict] = {}
    for fmt in audio_entries:
        raw_lang = str(fmt.get("language") or "").strip()
        if not raw_lang:
            continue
        lang_key = raw_lang.lower()
        note = str(fmt.get("format_note") or "").strip()
        note_lower = note.lower()
        fid = str(fmt.get("format_id") or "").strip()
        fid_lower = fid.lower()
        lang_pref = fmt.get("language_preference")
        abr = float(fmt.get("abr") or fmt.get("tbr") or 0.0)
        is_drc = "drc" in fid_lower or "drc" in note_lower

        is_desc = (
            "descriptive" in note_lower
            or "audio description" in note_lower
            or fid_lower.endswith("-desc")
        )
        is_auto_dub = (
            "auto-dub" in note_lower
            or "auto dub" in note_lower
            or "autodub" in note_lower
        )
        is_dub_note = "dubbed" in note_lower or is_auto_dub
        is_orig = (
            not is_desc
            and not is_dub_note
            and (
                "original" in note_lower
                or (isinstance(lang_pref, (int, float)) and lang_pref >= 5)
                or (
                    bool(video_lang)
                    and lang_key.split("-")[0] == video_lang.split("-")[0]
                )
            )
        )

        # Aynı temel dil (örn. en vs en-US) varsa tek grupta birleştir; ancak zh-hans/zh-hant ayrı kalsın
        norm_code = lang_key if lang_key in LANGUAGE_NAMES_TR else lang_key.split("-")[0]
        group_key = (norm_code, is_desc)

        rank = (1 if not is_drc else 0, 1 if is_orig else 0, abr)
        prev = grouped.get(group_key)
        if prev is None or rank > prev["rank"]:
            grouped[group_key] = {
                "code": norm_code,
                "is_orig": is_orig,
                "is_auto_dub": is_auto_dub,
                "is_desc": is_desc,
                "fid": fid,
                "rank": rank,
            }

    if not grouped:
        return ((), "")

    orig_opts: list[AudioTrackOption] = []
    dub_opts: list[AudioTrackOption] = []
    desc_opts: list[AudioTrackOption] = []

    non_desc_items = [item for item in grouped.values() if not item["is_desc"]]
    has_multiple_langs = len(non_desc_items) >= 2

    for item in sorted(grouped.values(), key=lambda x: _lang_sort_key(x["code"])):
        code = item["code"]
        name = get_language_display_name(code)
        if item["is_desc"]:
            desc_opts.append(
                AudioTrackOption(
                    code=f"{code}-desc",
                    label=f"{name} (Sesli Betimleme) [{code}-desc]",
                    source="descriptive",
                    is_descriptive=True,
                    sample_format_id=item["fid"],
                )
            )
        elif item["is_orig"] or not has_multiple_langs:
            orig_opts.append(
                AudioTrackOption(
                    code=code,
                    label=f"Orijinal Ses — {name} [{code}]",
                    source="original",
                    is_original=True,
                    sample_format_id=item["fid"],
                )
            )
        elif item["is_auto_dub"]:
            dub_opts.append(
                AudioTrackOption(
                    code=code,
                    label=f"{name} (Otomatik Dublaj) [{code}]",
                    source="auto_dubbed",
                    sample_format_id=item["fid"],
                )
            )
        else:
            dub_opts.append(
                AudioTrackOption(
                    code=code,
                    label=f"{name} (Dublaj) [{code}]",
                    source="dubbed",
                    sample_format_id=item["fid"],
                )
            )

    # Orijinal dil bulunamadıysa ilk gerçek dili orijinal varsay
    if not orig_opts and dub_opts:
        first = dub_opts.pop(0)
        name = get_language_display_name(first.code)
        orig_opts.append(
            AudioTrackOption(
                code=first.code,
                label=f"Orijinal Ses — {name} [{first.code}]",
                source="original",
                is_original=True,
                sample_format_id=first.sample_format_id,
            )
        )

    multi_opts: list[AudioTrackOption] = []
    if has_multiple_langs and orig_opts:
        orig_opt = orig_opts[0]
        orig_name = get_language_display_name(orig_opt.code)
        # Türkçe dublaj + Orijinal kombinasyonunu en üste koy
        tr_dub = next((o for o in dub_opts if o.code == "tr"), None)
        if tr_dub is not None and orig_opt.code != "tr":
            multi_opts.append(
                AudioTrackOption(
                    code=f"tr+{orig_opt.code}",
                    label=f"Çift Ses (MP4): Türkçe + Orijinal ({orig_name}) [tr+{orig_opt.code}]",
                    source="multi",
                    is_multi=True,
                )
            )
        # Diğer dublajlar için Orijinal + ilk alternatif kombinasyonu
        for alt in dub_opts:
            if alt.code == "tr" and orig_opt.code != "tr":
                continue
            alt_name = get_language_display_name(alt.code)
            combo_code = f"{orig_opt.code}+{alt.code}"
            multi_opts.append(
                AudioTrackOption(
                    code=combo_code,
                    label=f"Çift Ses (MP4): Orijinal ({orig_name}) + {alt_name} [{combo_code}]",
                    source="multi",
                    is_multi=True,
                )
            )
            if len(multi_opts) >= 3:
                break

        # 3-4 dilli videolarda hepsini birden gömme seçeneği
        all_real = orig_opts + dub_opts
        if 3 <= len(all_real) <= 4:
            all_codes = "+".join(o.code for o in all_real)
            all_names = " + ".join(get_language_display_name(o.code) for o in all_real)
            multi_opts.append(
                AudioTrackOption(
                    code=all_codes,
                    label=f"Tüm Dublajlar (MP4): {all_names} [{all_codes}]",
                    source="multi",
                    is_multi=True,
                )
            )

    all_opts = tuple(orig_opts + dub_opts + multi_opts + desc_opts)

    if has_multiple_langs:
        orig_code = orig_opts[0].code if orig_opts else ""
        orig_name = get_language_display_name(orig_code) if orig_code else ""
        dub_names = [get_language_display_name(o.code) for o in dub_opts[:3]]
        extra = f" +{len(dub_opts) - 3}" if len(dub_opts) > 3 else ""
        dub_part = f" · Dublaj: {', '.join(dub_names)}{extra}" if dub_names else ""
        summary = f"Ses: {len(non_desc_items)} dil (Orijinal: {orig_name}{dub_part})"
    else:
        summary = ""

    return all_opts, summary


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

    # '-orig' ham orijinal izleri aynı dilin takma adından (örn. 'en-orig' vs 'en') öne al
    auto_orig_opts.sort(key=lambda o: (0 if o.code.lower().endswith("-orig") else 1, _lang_sort_key(o.code)))

    raw_trans_count = len(auto_trans_opts)

    # Manuel Türkçe yoksa ancak otomatik Türkçe çeviri + orijinal otomatik iz varsa akıllı yedek seçeneği ekle
    has_manual_tr = any(c.split("-")[0] == "tr" for c in manual_codes)
    tr_auto_trans = next((o for o in auto_trans_opts if o.code.lower() == "tr"), None)
    if not has_manual_tr and tr_auto_trans is not None and auto_orig_opts:
        orig_primary = auto_orig_opts[0]
        orig_name = get_language_display_name(orig_primary.code)
        smart_combo = SubtitleOption(
            code=f"tr,{orig_primary.code}",
            label=f"Türkçe (Otomatik Çeviri) · 429 Olursa {orig_name} [tr,{orig_primary.code}]",
            source="auto_trans",
            is_auto=True,
        )
        auto_trans_opts.insert(0, smart_combo)

    all_opts = tuple(manual_opts + auto_orig_opts + auto_trans_opts)

    summary_parts: list[str] = []
    if manual_opts:
        codes = ", ".join(o.code for o in manual_opts[:4])
        extra = f" +{len(manual_opts) - 4}" if len(manual_opts) > 4 else ""
        summary_parts.append(f"Manuel: {codes}{extra}")
    if auto_orig_opts:
        codes = ", ".join(o.code for o in auto_orig_opts[:3])
        summary_parts.append(f"Otomatik: {codes}")
    if raw_trans_count:
        summary_parts.append(f"+{raw_trans_count} otomatik çeviri")

    summary = " · ".join(summary_parts) if summary_parts else "Altyazı yok"
    return all_opts, summary


def resolve_format_selection(
    mode: DownloadMode,
    selected_label: str,
    selected_format: MediaFormat | None = None,
    profile: VideoProfile = VideoProfile.STANDARD,
    audio_langs: tuple[str, ...] = (),
    multi_audio: bool = False,
    output_format: OutputFormat | None = None,
) -> tuple[DownloadMode, str, int | None]:
    """
    Kullanıcı seçimi, çıktı kapsayıcısı (MP4/MKV/MP3/M4A/WAV/FLAC), uyumluluk profili ve
    tek/çoklu dublaj dili tercihine göre (mode, yt-dlp format_selector, bitrate) üretir.
    Akıllı Tahta / PowerPoint profili yalnızca MP4 için H.264 (avc1) + AAC (m4a) önceliklendirir.
    """
    out_fmt = resolve_output_format(mode, output_format)
    effective_mode = out_fmt.download_mode
    effective_profile = (
        profile if out_fmt.supports_smartboard_h264 else VideoProfile.STANDARD
    )
    prefer_m4a_audio = (
        out_fmt in {OutputFormat.M4A, OutputFormat.MP4}
        or effective_profile == VideoProfile.SMARTBOARD_H264
    )
    clean_audio_langs = tuple(dict.fromkeys(c.strip().lower() for c in audio_langs if c.strip()))
    use_multi_audio = bool(
        multi_audio and len(clean_audio_langs) >= 2 and out_fmt.supports_multi_audio
    )

    if selected_format is not None and not (
        effective_mode == DownloadMode.MP3 and selected_format.mode != DownloadMode.MP3
    ):
        if selected_format.mode == DownloadMode.MP3:
            if clean_audio_langs:
                fmt_lang = (selected_format.language or "").strip().lower().split("-")[0]
                want_lang = clean_audio_langs[0]
                if want_lang != fmt_lang:
                    audio_variants = _build_audio_selector_variants(
                        (want_lang,),
                        multi_audio=False,
                        prefer_m4a=(out_fmt == OutputFormat.M4A),
                    )
                    return (
                        DownloadMode.MP3,
                        "/".join(audio_variants + ["b"]),
                        selected_format.bitrate or 192,
                    )
            return (DownloadMode.MP3, selected_format.format_selector, selected_format.bitrate or 192)

        has_audio = bool(selected_format.acodec and selected_format.acodec != "none")
        fid = selected_format.format_id or selected_format.format_selector.split("+")[0].split("/")[0]
        if not clean_audio_langs:
            if has_audio:
                return (DownloadMode.MP4, fid, None)
            if out_fmt == OutputFormat.MP4:
                return (DownloadMode.MP4, f"{fid}+ba[ext=m4a]/{fid}+ba", None)
            return (DownloadMode.MP4, f"{fid}+ba", None)

        prefer_m4a = prefer_m4a_audio or (use_multi_audio and out_fmt == OutputFormat.MP4)
        audio_variants = _build_audio_selector_variants(
            clean_audio_langs, multi_audio=use_multi_audio, prefer_m4a=prefer_m4a
        )
        if has_audio and selected_format.height:
            # Progressive/muxed akış seçildiyse istenen dublajı yakalamak için aynı yükseklikteki DASH video ile birleştir
            v_prefix = (
                f"bv*[vcodec^=avc1][height<={selected_format.height}]"
                if effective_profile == VideoProfile.SMARTBOARD_H264
                else f"bv*[height<={selected_format.height}]"
            )
            branches = [f"{v_prefix}+{av}" for av in audio_variants]
            branches.append(fid)
            return (DownloadMode.MP4, "/".join(branches), None)

        branches = [f"{fid}+{av}" for av in audio_variants]
        if out_fmt == OutputFormat.MP4:
            branches.extend([f"{fid}+ba[ext=m4a]", f"{fid}+ba"])
        else:
            branches.append(f"{fid}+ba")
        return (DownloadMode.MP4, "/".join(dict.fromkeys(branches)), None)

    label = (selected_label or "").strip()

    if effective_mode == DownloadMode.MP3:
        bitrate = 320 if "320" in label else (128 if "128" in label else 192)
        if clean_audio_langs:
            audio_variants = _build_audio_selector_variants(
                (clean_audio_langs[0],),
                multi_audio=False,
                prefer_m4a=(out_fmt == OutputFormat.M4A),
            )
            return (DownloadMode.MP3, "/".join(audio_variants + ["b"]), bitrate)
        if out_fmt == OutputFormat.M4A:
            return (DownloadMode.MP3, "ba[ext=m4a]/ba/b", bitrate)
        return (DownloadMode.MP3, "ba/b", bitrate)

    match = RESOLUTION_RE.search(label)
    height = int(match.group(1)) if match else None

    if not clean_audio_langs:
        if effective_profile == VideoProfile.SMARTBOARD_H264:
            if height:
                selector = (
                    f"bv*[vcodec^=avc1][height<={height}]+ba[ext=m4a]/"
                    f"bv*[vcodec^=avc1][height<={height}]+ba/"
                    f"bv*[height<={height}]+ba[ext=m4a]/"
                    f"bv*[height<={height}]+ba/b[height<={height}]"
                )
                return (DownloadMode.MP4, selector, None)
            return (
                DownloadMode.MP4,
                "bv*[vcodec^=avc1]+ba[ext=m4a]/bv*[vcodec^=avc1]+ba/bv*+ba[ext=m4a]/bv*+ba/b",
                None,
            )

        if out_fmt == OutputFormat.MP4:
            if height:
                return (
                    DownloadMode.MP4,
                    f"bv*[height<={height}]+ba[ext=m4a]/bv*[height<={height}]+ba/b[height<={height}]",
                    None,
                )
            return (DownloadMode.MP4, "bv*+ba[ext=m4a]/bv*+ba/b", None)

        if height:
            return (DownloadMode.MP4, f"bv*[height<={height}]+ba/b[height<={height}]", None)
        return (DownloadMode.MP4, "bv*+ba/b", None)

    prefer_m4a = prefer_m4a_audio or (use_multi_audio and out_fmt == OutputFormat.MP4)
    audio_variants = _build_audio_selector_variants(
        clean_audio_langs, multi_audio=use_multi_audio, prefer_m4a=prefer_m4a
    )
    h_filter = f"[height<={height}]" if height else ""
    auto_branches: list[str] = []
    if effective_profile == VideoProfile.SMARTBOARD_H264:
        for av in audio_variants:
            auto_branches.append(f"bv*[vcodec^=avc1]{h_filter}+{av}")
        auto_branches.append(f"bv*{h_filter}+{audio_variants[0]}")
        auto_branches.append(f"bv*{h_filter}+ba")
    else:
        for av in audio_variants:
            auto_branches.append(f"bv*{h_filter}+{av}")
    auto_branches.append(f"b{h_filter}" if height else "b")
    return (DownloadMode.MP4, "/".join(dict.fromkeys(auto_branches)), None)


def build_fallback_format(
    mode: DownloadMode,
    selected_label: str,
    profile: VideoProfile = VideoProfile.STANDARD,
    audio_langs: tuple[str, ...] = (),
    multi_audio: bool = False,
    output_format: OutputFormat | None = None,
) -> str:
    """Seçilen çözünürlüğü, çıktı formatını ve ses/dublaj dilini koruyan temiz yedek format ifadesi üretir."""
    out_fmt = resolve_output_format(mode, output_format)
    effective_mode = out_fmt.download_mode
    effective_profile = (
        profile if out_fmt.supports_smartboard_h264 else VideoProfile.STANDARD
    )
    clean_audio_langs = tuple(dict.fromkeys(c.strip().lower() for c in audio_langs if c.strip()))
    if clean_audio_langs:
        _m, sel, _b = resolve_format_selection(
            mode=effective_mode,
            selected_label=selected_label,
            selected_format=None,
            profile=effective_profile,
            audio_langs=clean_audio_langs,
            multi_audio=multi_audio,
            output_format=out_fmt,
        )
        return sel

    if effective_mode == DownloadMode.MP3:
        return "ba[ext=m4a]/ba/b" if out_fmt == OutputFormat.M4A else "ba/b"

    match = RESOLUTION_RE.search(selected_label or "")
    if match:
        height = int(match.group(1))
        if effective_profile == VideoProfile.SMARTBOARD_H264:
            return (
                f"bv*[vcodec^=avc1][height<={height}]+ba[ext=m4a]/"
                f"bv*[vcodec^=avc1][height<={height}]+ba/"
                f"bv*[height<={height}]+ba[ext=m4a]/"
                f"bv*[height<={height}]+ba/b[height<={height}]"
            )
        if out_fmt == OutputFormat.MP4:
            return (
                f"bv*[height<={height}]+ba[ext=m4a]/"
                f"bv*[height<={height}]+ba/b[height<={height}]"
            )
        return f"bv*[height<={height}]+ba/b[height<={height}]"

    if effective_profile == VideoProfile.SMARTBOARD_H264:
        return "bv*[vcodec^=avc1]+ba[ext=m4a]/bv*[vcodec^=avc1]+ba/bv*+ba[ext=m4a]/bv*+ba/b"
    if out_fmt == OutputFormat.MP4:
        return "bv*+ba[ext=m4a]/bv*+ba/b"
    return "bv*+ba/b"


def normalize_playlist_quality_label(
    mode: DownloadMode,
    selected_label: str,
    output_format: OutputFormat | None = None,
) -> str:
    """
    Tekil video önizlemesinden kalan format ID / dosya boyutu etiketlerini (örn. '720p (mp4, AV1) · ~3.1 MB [398]')
    oynatma listesi için temiz genel kalite etiketine ('MP4 - 720p (Varsa)' veya 'MKV - 720p (Varsa)') dönüştürür.
    """
    out_fmt = resolve_output_format(mode, output_format)
    label = (selected_label or "").strip()
    defaults = get_default_labels(out_fmt.download_mode, out_fmt)

    if out_fmt == OutputFormat.WAV:
        return DEFAULT_WAV_LABELS[0]
    if out_fmt == OutputFormat.FLAC:
        return DEFAULT_FLAC_LABELS[0]
    if out_fmt == OutputFormat.M4A:
        if "192" in label:
            return DEFAULT_M4A_LABELS[1]
        if "128" in label:
            return DEFAULT_M4A_LABELS[2]
        return DEFAULT_M4A_LABELS[0]
    if out_fmt == OutputFormat.MP3:
        if "320" in label:
            return DEFAULT_MP3_LABELS[0]
        if "128" in label:
            return DEFAULT_MP3_LABELS[2]
        return DEFAULT_MP3_LABELS[1]

    if label in defaults:
        return label

    prefix = "MKV" if out_fmt == OutputFormat.MKV else "MP4"
    match = RESOLUTION_RE.search(label)
    if match:
        height = int(match.group(1))
        if height >= 1080:
            return f"{prefix} - 1080p (Varsa)"
        if height >= 720:
            return f"{prefix} - 720p (Varsa)"
        if height >= 480:
            return f"{prefix} - 480p (Varsa)"
        return f"{prefix} - 360p (Düşük Boyut)"

    return defaults[0]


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
            selector = fid if (acodec and acodec != "none") else f"{fid}+ba[ext=m4a]/{fid}+ba"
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
            raw_lang = str(fmt.get("language") or "").strip()
            note = str(fmt.get("format_note") or "").strip()
            lang_part = f", {get_language_display_name(raw_lang)}" if raw_lang else ""
            if note and "descriptive" in note.lower():
                lang_part += " Betimleme"
            label = f"Ses - MP3 ({ext}{abr_part}{lang_part}){size_part} [{fid}]"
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
                        language=raw_lang,
                        format_note=note,
                    )
                )

    # Video formatlarını çözünürlüğe ve FPS'e göre yüksekten düşüğe sırala
    video_formats.sort(key=lambda f: (f.height or 0, f.fps or 0), reverse=True)
    audio_formats.sort(key=lambda f: f.bitrate or 0, reverse=True)

    audio_track_options, audio_tracks_summary = parse_audio_track_options(info)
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
        audio_track_options=audio_track_options,
        audio_tracks_summary=audio_tracks_summary,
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
        default_out_fmt = OutputFormat(settings.default_output_format)
    except ValueError:
        default_out_fmt = resolve_output_format(default_mode)
    default_mode = default_out_fmt.download_mode
    try:
        default_profile = VideoProfile(settings.default_profile)
    except ValueError:
        default_profile = VideoProfile.STANDARD
    if not default_out_fmt.supports_smartboard_h264:
        default_profile = VideoProfile.STANDARD
    try:
        default_cut_mode = ClipCutMode(settings.clip_cut_mode)
    except ValueError:
        default_cut_mode = ClipCutMode.ACCURATE_H264

    default_quality = get_default_labels(default_mode, default_out_fmt)[0]
    default_audio_langs, default_multi_audio = parse_audio_lang_spec(settings.default_audio_lang)
    if not default_out_fmt.supports_multi_audio and default_multi_audio:
        default_audio_langs = (default_audio_langs[0],) if default_audio_langs else ()
        default_multi_audio = False
    default_langs = tuple(
        part.strip() for part in (settings.subtitle_langs or "tr,en").split(",") if part.strip()
    ) or ("tr", "en")
    dl_subs = bool(settings.download_subtitles)
    embed_subs = dl_subs and bool(settings.embed_subtitles) and default_out_fmt.supports_subtitle_embed

    return [
        PlaylistItemConfig(
            entry=entry,
            selected=True,
            mode=default_mode,
            output_format=default_out_fmt,
            quality_label=default_quality,
            profile=default_profile,
            audio_langs=default_audio_langs,
            multi_audio=default_multi_audio,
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
    audio_langs: tuple[str, ...] = (),
    multi_audio: bool = False,
    output_format: OutputFormat | None = None,
) -> tuple[int, int, int]:
    """
    Oynatma listesi öğelerine toplu format, kalite, profil, ses/dublaj dili, altyazı ve klip ayarı uygular.
    Süresi klip bitişinden kısa olan videolarda bitişi otomatik video süresine kırpar;
    başlangıç video süresini aşıyorsa o videoda klip uygulamaz.
    Dönüş: (güncellenen_sayı, bitişi_kırpılan_sayı, süresi_kısa_olduğu_için_klip_atlanılan_sayı)
    """
    out_fmt = resolve_output_format(mode, output_format)
    effective_mode = out_fmt.download_mode
    clean_quality = normalize_playlist_quality_label(effective_mode, quality_label, out_fmt)
    clean_audio = tuple(dict.fromkeys(c.strip().lower() for c in audio_langs if c.strip()))
    clean_multi_audio = bool(
        multi_audio and len(clean_audio) >= 2 and out_fmt.supports_multi_audio
    )
    if not out_fmt.supports_multi_audio and len(clean_audio) > 1:
        clean_audio = (clean_audio[0],)
    clean_langs = tuple(dict.fromkeys(c.strip() for c in subtitle_langs if c.strip())) if download_subtitles else ()
    clean_dl_subs = bool(download_subtitles and clean_langs)
    clean_embed = bool(clean_dl_subs and embed_subtitles and out_fmt.supports_subtitle_embed)

    updated = 0
    clamped = 0
    skipped_clip = 0

    for cfg in configs:
        if only_selected and not cfg.selected:
            continue

        cfg.mode = effective_mode
        cfg.output_format = out_fmt
        cfg.quality_label = clean_quality
        cfg.profile = profile if out_fmt.supports_smartboard_h264 else VideoProfile.STANDARD
        cfg.audio_langs = clean_audio
        cfg.multi_audio = clean_multi_audio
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
    output_format: OutputFormat | None = None,
) -> str:
    """Kalite etiketine Akıllı Tahta H.264 veya MKV/Ses format bilgisini ekler."""
    out_fmt = resolve_output_format(mode, output_format)
    if out_fmt == OutputFormat.MP4 and profile == VideoProfile.SMARTBOARD_H264:
        return f"{quality_label} [H.264]"
    if out_fmt == OutputFormat.MKV and "mkv" not in quality_label.lower():
        return f"{quality_label} [MKV]"
    return quality_label


def format_extras_summary(
    *,
    download_subtitles: bool,
    embed_subtitles: bool,
    subtitle_langs: tuple[str, ...],
    clip_range: ClipRange | None,
    clip_cut_mode: ClipCutMode,
    audio_langs: tuple[str, ...] = (),
    multi_audio: bool = False,
) -> str:
    """Ses/dublaj, altyazı ve klip ayarlarını tablo hücresi için kısa özete dönüştürür."""
    parts: list[str] = []
    audio_code = format_audio_lang_code(audio_langs, multi_audio=multi_audio)
    if audio_code:
        if multi_audio and len(audio_langs) >= 2:
            parts.append(f"Ses:{audio_code}(Çoklu)")
        else:
            parts.append(f"Ses:{audio_code}")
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
    """QueueItem için ses/dublaj, altyazı ve klip özet metni üretir."""
    return format_extras_summary(
        download_subtitles=item.download_subtitles,
        embed_subtitles=item.embed_subtitles,
        subtitle_langs=item.subtitle_langs,
        clip_range=item.clip_range,
        clip_cut_mode=item.clip_cut_mode,
        audio_langs=item.audio_langs,
        multi_audio=item.multi_audio,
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
