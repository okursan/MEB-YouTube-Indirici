"""Uygulama genelinde kullanılan tip güvenli domain modelleri."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum
from pathlib import Path
from urllib.parse import parse_qs, urlparse


def extract_youtube_video_id(url: str) -> str | None:
    """Farklı YouTube URL biçimlerinden (watch, youtu.be, shorts, live, embed) video kimliğini çıkarır."""
    raw = (url or "").strip()
    if not raw:
        return None
    if "://" not in raw:
        raw = "https://" + raw
    parsed = urlparse(raw)
    host = (parsed.hostname or "").lower()
    path_parts = [p for p in (parsed.path or "").split("/") if p]

    if host in {"youtu.be", "www.youtu.be"}:
        return path_parts[0] if path_parts else None

    if (
        host in {"youtube.com", "youtube-nocookie.com"}
        or host.endswith(".youtube.com")
        or host.endswith(".youtube-nocookie.com")
    ):
        qs = parse_qs(parsed.query or "")
        if "v" in qs and qs["v"]:
            return qs["v"][0].strip() or None
        if len(path_parts) >= 2 and path_parts[0] in {"shorts", "live", "embed", "v"}:
            return path_parts[1].strip() or None
    return None


class DownloadMode(str, Enum):
    MP4 = "mp4"
    MP3 = "mp3"


class OutputFormat(str, Enum):
    """Desteklenen video (MP4/MKV) ve ses (MP3/M4A/WAV/FLAC) çıktı formatları."""

    MP4 = "mp4"
    MKV = "mkv"
    MP3 = "mp3"
    M4A = "m4a"
    WAV = "wav"
    FLAC = "flac"

    @property
    def is_video(self) -> bool:
        return self in {OutputFormat.MP4, OutputFormat.MKV}

    @property
    def is_audio(self) -> bool:
        return not self.is_video

    @property
    def download_mode(self) -> DownloadMode:
        return DownloadMode.MP4 if self.is_video else DownloadMode.MP3

    @property
    def supports_subtitle_embed(self) -> bool:
        return self in {OutputFormat.MP4, OutputFormat.MKV}

    @property
    def supports_multi_audio(self) -> bool:
        return self in {OutputFormat.MP4, OutputFormat.MKV}

    @property
    def supports_smartboard_h264(self) -> bool:
        return self == OutputFormat.MP4

    @property
    def display_label(self) -> str:
        labels = {
            OutputFormat.MP4: "MP4 (Standart / Akıllı Tahta)",
            OutputFormat.MKV: "MKV (Kayıpsız Remux / Çoklu İz)",
            OutputFormat.MP3: "MP3 (Evrensel Ses)",
            OutputFormat.M4A: "M4A (Kayıpsız Hızlı AAC)",
            OutputFormat.WAV: "WAV (Kayıpsız PCM / Düzenleme)",
            OutputFormat.FLAC: "FLAC (Kayıpsız Arşiv)",
        }
        return labels[self]


def resolve_output_format(
    mode: DownloadMode,
    output_format: OutputFormat | None = None,
) -> OutputFormat:
    """Açık OutputFormat verilmemişse DownloadMode'dan varsayılan çıktı formatını döndürür."""
    if output_format is not None:
        return output_format
    return OutputFormat.MP3 if mode == DownloadMode.MP3 else OutputFormat.MP4


class VideoProfile(str, Enum):
    STANDARD = "standard"
    SMARTBOARD_H264 = "smartboard_h264"


class QueueStatus(str, Enum):
    PENDING = "Bekliyor"
    DOWNLOADING = "İndiriliyor"
    COMPLETED = "Tamamlandı"
    FAILED = "Hata"
    CANCELLED = "İptal Edildi"


class ThemeMode(str, Enum):
    LIGHT = "light"
    DARK = "dark"


class ClipCutMode(str, Enum):
    ACCURATE_H264 = "accurate"
    FAST_COPY = "fast"


@dataclass(frozen=True)
class MediaFormat:
    """Tek bir video veya ses akışı seçeneğini temsil eder."""

    label: str
    mode: DownloadMode
    format_selector: str
    bitrate: int | None = None
    height: int | None = None
    fps: int | None = None
    ext: str = ""
    vcodec: str = ""
    acodec: str = ""
    filesize_bytes: int | None = None
    format_id: str = ""
    language: str = ""
    format_note: str = ""


@dataclass(frozen=True)
class AudioTrackOption:
    """Kullanıcının seçebileceği tek veya çoklu ses / dublaj dili seçeneği."""

    code: str
    label: str
    source: str  # "original", "dubbed", "auto_dubbed", "descriptive", "multi", "default"
    is_original: bool = False
    is_descriptive: bool = False
    is_multi: bool = False
    sample_format_id: str = ""


@dataclass(frozen=True)
class SubtitleOption:
    """Kullanıcının seçebileceği tek bir altyazı dili seçeneği."""

    code: str
    label: str
    source: str  # "manual", "auto_orig", "auto_trans", "default"
    is_auto: bool = False


@dataclass(frozen=True)
class VideoPreview:
    """İndirme öncesi kullanıcıya gösterilen video özet bilgisi."""

    url: str
    video_id: str
    title: str
    uploader: str
    duration_seconds: int | None
    thumbnail_url: str | None
    video_formats: tuple[MediaFormat, ...] = ()
    audio_formats: tuple[MediaFormat, ...] = ()
    audio_track_options: tuple[AudioTrackOption, ...] = ()
    audio_tracks_summary: str = ""
    available_subtitles: tuple[str, ...] = ()
    subtitle_options: tuple[SubtitleOption, ...] = ()
    subtitle_summary: str = "Altyazı yok"

    @property
    def duration_text(self) -> str:
        if self.duration_seconds is None or self.duration_seconds < 0:
            return "Bilinmiyor"
        total = int(self.duration_seconds)
        hours, remainder = divmod(total, 3600)
        minutes, seconds = divmod(remainder, 60)
        if hours > 0:
            return f"{hours:02d}:{minutes:02d}:{seconds:02d}"
        return f"{minutes:02d}:{seconds:02d}"


@dataclass(frozen=True)
class PlaylistEntry:
    """Bir oynatma listesindeki tek video girdisi."""

    index: int
    title: str
    url: str
    duration_seconds: int | None = None


@dataclass(frozen=True)
class ClipRange:
    """Klip kesme için başlangıç-bitiş saniye aralığı."""

    start_seconds: int
    end_seconds: int

    def __post_init__(self) -> None:
        if self.start_seconds < 0:
            raise ValueError("Başlangıç süresi negatif olamaz.")
        if self.end_seconds <= self.start_seconds:
            raise ValueError("Bitiş süresi başlangıç süresinden büyük olmalıdır.")


@dataclass(frozen=True)
class DownloadRequest:
    """İndirme motoruna gönderilen tüm parametreler (UI bağımsız)."""

    url: str
    output_dir: Path
    mode: DownloadMode = DownloadMode.MP4
    output_format: OutputFormat | None = None
    selected_label: str = "MP4 - En İyi Kalite (Otomatik)"
    selected_format: MediaFormat | None = None
    profile: VideoProfile = VideoProfile.STANDARD
    filename_template: str = "%(title)s.%(ext)s"
    audio_langs: tuple[str, ...] = ()
    multi_audio: bool = False
    download_subtitles: bool = False
    embed_subtitles: bool = False
    subtitle_langs: tuple[str, ...] = ("tr", "en")
    include_auto_subtitles: bool = True
    clip_range: ClipRange | None = None
    clip_cut_mode: ClipCutMode = ClipCutMode.ACCURATE_H264
    ignore_ssl_errors: bool = True
    browser_for_cookies: str = "auto"  # "none", "auto", "edge", "chrome", "firefox"
    proxy_url: str = ""
    rate_limit_kbps: int = 0

    @property
    def effective_output_format(self) -> OutputFormat:
        return resolve_output_format(self.mode, self.output_format)


@dataclass(frozen=True)
class DownloadResult:
    """Başarılı bir indirme sonucunda dönen özet."""

    url: str
    title: str
    mode: DownloadMode
    quality_label: str
    output_dir: Path
    output_file: Path | None
    strategy_used: str
    subtitle_warning: str = ""
    output_format: OutputFormat | None = None

    @property
    def effective_output_format(self) -> OutputFormat:
        return resolve_output_format(self.mode, self.output_format)


@dataclass
class PlaylistItemConfig:
    """Oynatma listesi seçim ekranında tek video için yapılandırılan indirme ayarları."""

    entry: PlaylistEntry
    selected: bool = True
    mode: DownloadMode = DownloadMode.MP4
    output_format: OutputFormat | None = None
    quality_label: str = "MP4 - En İyi Kalite (Otomatik)"
    profile: VideoProfile = VideoProfile.STANDARD
    audio_langs: tuple[str, ...] = ()
    multi_audio: bool = False
    download_subtitles: bool = False
    embed_subtitles: bool = False
    subtitle_langs: tuple[str, ...] = ("tr", "en")
    include_auto_subtitles: bool = True
    clip_range: ClipRange | None = None
    clip_cut_mode: ClipCutMode = ClipCutMode.ACCURATE_H264

    @property
    def effective_output_format(self) -> OutputFormat:
        return resolve_output_format(self.mode, self.output_format)


@dataclass
class QueueItem:
    """Toplu indirme kuyruğundaki tek iş kalemi."""

    item_id: str
    url: str
    title: str
    mode: DownloadMode
    quality_label: str
    profile: VideoProfile = VideoProfile.STANDARD
    status: QueueStatus = QueueStatus.PENDING
    progress: float = 0.0
    error_message: str = ""
    audio_langs: tuple[str, ...] = ()
    multi_audio: bool = False
    download_subtitles: bool = False
    embed_subtitles: bool = False
    subtitle_langs: tuple[str, ...] = ("tr", "en")
    include_auto_subtitles: bool = True
    clip_range: ClipRange | None = None
    clip_cut_mode: ClipCutMode = ClipCutMode.ACCURATE_H264
    selected_format: MediaFormat | None = None
    output_format: OutputFormat | None = None

    @property
    def effective_output_format(self) -> OutputFormat:
        return resolve_output_format(self.mode, self.output_format)


@dataclass(frozen=True)
class ProgressInfo:
    """İndirme ilerleme bilgisi."""

    percent: float
    speed_text: str = ""
    eta_text: str = ""
    phase: str = "İndiriliyor"
    stream_label: str = ""


@dataclass(frozen=True)
class EngineStatus:
    """Yardımcı motor dosyasının varlık, boyut ve sürüm durumu."""

    name: str
    path: Path
    exists: bool
    size_bytes: int = 0
    installed_version: str = ""
    latest_version: str = ""
    update_available: bool = False
    runnable: bool = True
    error_detail: str = ""


@dataclass(frozen=True)
class AppUpdateInfo:
    """GitHub Releases üzerinden sorgulanan uygulama güncelleme bilgisi."""

    current_version: str
    latest_version: str
    tag_name: str
    update_available: bool
    release_url: str
    exe_filename: str
    exe_download_url: str
    checksums_url: str


@dataclass(frozen=True)
class DiagnosticCheck:
    """MEB Ağ ve Sistem Tanılayıcı tek kontrol sonucu."""

    name: str
    ok: bool
    detail: str
    recommendation: str = ""


@dataclass(frozen=True)
class HistoryEntry:
    """SQLite geçmiş tablosundaki kayıt."""

    entry_id: int | None
    url: str
    title: str
    mode: str
    quality: str
    output_path: str
    status: str
    created_at: str = field(default_factory=lambda: datetime.now().strftime("%Y-%m-%d %H:%M"))


@dataclass
class AppSettings:
    """settings.json içinde saklanan kullanıcı tercihleri."""

    output_dir: str = ""
    default_mode: str = DownloadMode.MP4.value
    default_output_format: str = OutputFormat.MP4.value
    default_profile: str = VideoProfile.STANDARD.value
    filename_template: str = "%(title)s.%(ext)s"
    meb_ssl_bypass: bool = True
    browser_cookies: str = "auto"
    theme: str = ThemeMode.LIGHT.value
    download_subtitles: bool = False
    embed_subtitles: bool = False
    subtitle_langs: str = "tr,en"
    default_audio_lang: str = ""
    auto_check_engines: bool = True
    auto_check_app_updates: bool = True
    clipboard_watch: bool = False
    open_folder_prompt: bool = True
    proxy_url: str = ""
    rate_limit_kbps: int = 0
    clip_cut_mode: str = ClipCutMode.ACCURATE_H264.value
    last_seen_release_notes_version: str = ""
