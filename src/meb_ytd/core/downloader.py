"""UI'dan tamamen bağımsız, fallback zincirli, önbellekli ve iptal edilebilir yt-dlp indirme servisi."""

from __future__ import annotations

import contextlib
import logging
import os
import queue
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
from collections.abc import Callable
from dataclasses import replace
from pathlib import Path
from typing import Any

from meb_ytd.config import AppPaths, is_valid_engine_binary
from meb_ytd.core.cookie_providers import AuthContext, AuthStrategy, build_auth_strategies
from meb_ytd.core.format_parser import (
    apply_audio_lang_tag,
    build_fallback_format,
    format_audio_lang_code,
    parse_video_preview,
    resolve_format_selection,
    validate_youtube_url,
)
from meb_ytd.domain.exceptions import (
    AuthRequiredError,
    DiskWriteError,
    DownloadCancelledError,
    FfmpegRequiredError,
    FormatNotFoundError,
    MebYtdError,
    SubtitleDownloadError,
)
from meb_ytd.domain.models import (
    ClipCutMode,
    ClipRange,
    DownloadMode,
    DownloadRequest,
    DownloadResult,
    OutputFormat,
    PlaylistEntry,
    ProgressInfo,
    VideoPreview,
    VideoProfile,
    resolve_output_format,
)
from meb_ytd.infra.os_utils import strip_ansi

logger = logging.getLogger("meb_ytd.downloader")

ProgressCallback = Callable[[ProgressInfo], None]
YdlFactory = Callable[[dict[str, Any]], Any]
ExternalRunner = Callable[
    [list[str], ProgressCallback | None, threading.Event | None],
    tuple[int, str],
]
ClipTrimmer = Callable[[list[str], threading.Event | None], tuple[int, str]]
FfmpegVerifier = Callable[[Path], bool]

_EXE_PROGRESS_PCT_RE = re.compile(r"\[download\]\s+(\d+(?:\.\d+)?)%")
_EXE_PROGRESS_SPEED_RE = re.compile(r"\bat\s+(\S+)")
_EXE_PROGRESS_ETA_RE = re.compile(r"\bETA\s+(\S+)")
_UNMERGED_FORMAT_SUFFIX_RE = re.compile(
    r"\.f\d+\.(?:mp4|webm|m4a|mkv|ts)$", re.IGNORECASE
)
_FFMPEG_VERIFY_LOCK = threading.Lock()
_FFMPEG_VERIFY_CACHE: dict[tuple[str, int, int], bool] = {}
_EXE_FILEPATH_MARKER = "__MEB_YTD_FILEPATH__:"
_EXE_TITLE_MARKER = "__MEB_YTD_TITLE__:"
_EXE_MERGER_RE = re.compile(r'\[Merger\]\s+Merging formats into\s+"(.+)"')
_EXE_EXTRACT_RE = re.compile(r"\[ExtractAudio\]\s+Destination:\s+(.+)")
_EXE_DEST_RE = re.compile(r"\[download\]\s+Destination:\s+(.+)")
_AUTH_WORD_RE = re.compile(r"\b(?:bot|403|429)\b")

_ISO639_2_MAP: dict[str, str] = {
    "tr": "tur",
    "en": "eng",
    "de": "deu",
    "fr": "fra",
    "es": "spa",
    "ar": "ara",
    "ru": "rus",
    "it": "ita",
    "pt": "por",
    "nl": "nld",
    "az": "aze",
    "ja": "jpn",
    "ko": "kor",
    "zh": "zho",
    "fa": "fas",
    "el": "ell",
    "pl": "pol",
    "uk": "ukr",
    "sv": "swe",
    "hi": "hin",
    "id": "ind",
}


def to_iso639_2(lang_code: str) -> str:
    """2 harfli dil kodunu (örn. 'tr', 'en-orig') MP4/FFmpeg 3 harfli ISO 639-2 koduna çevirir."""
    base = (lang_code or "").strip().lower().split("-")[0]
    if base in _ISO639_2_MAP:
        return _ISO639_2_MAP[base]
    if len(base) == 3 and base.isalpha():
        return base
    return "und"


def expand_subtitle_lang_candidates(lang: str, *, include_auto: bool) -> tuple[str, ...]:
    """Otomatik altyazılarda 'en' <-> 'en-orig' eşdeğerlerini yedek aday olarak genişletir."""
    cleaned = (lang or "").strip()
    if not cleaned:
        return ()
    if not include_auto:
        return (cleaned,)
    lower = cleaned.lower()
    if lower.endswith("-orig"):
        base = cleaned[:-5]
        return (cleaned, base) if base else (cleaned,)
    return (cleaned, f"{cleaned}-orig")


def build_subtitle_embed_command(
    ffmpeg_path: Path,
    video_file: Path,
    subtitle_files: list[tuple[Path, str]],
    dest_file: Path,
) -> list[str]:
    """
    Kurtarılan harici altyazı dosyalarını (.vtt/.srt) yeniden kodlama yapmadan (-c copy)
    mevcut MP4 veya MKV içine (tüm çoklu ses izlerini koruyarak) gömer.
    MP4 için mov_text + faststart, MKV için yerel UTF-8 srt altyazı kodeği kullanılır.
    """
    is_mkv = dest_file.suffix.lower() == ".mkv" or video_file.suffix.lower() == ".mkv"
    sub_codec = "srt" if is_mkv else "mov_text"

    cmd: list[str] = [
        str(ffmpeg_path),
        "-y",
        "-hide_banner",
        "-loglevel",
        "error",
        "-i",
        str(video_file),
    ]
    for sub_path, _lang in subtitle_files:
        cmd.extend(["-i", str(sub_path)])

    cmd.extend(["-map", "0", "-map", "-0:s"])
    for idx in range(len(subtitle_files)):
        cmd.extend(["-map", f"{idx + 1}:0"])

    cmd.extend(["-c", "copy", "-c:s", sub_codec])
    for idx, (_sub_path, lang) in enumerate(subtitle_files):
        iso_code = to_iso639_2(lang)
        cmd.extend([f"-metadata:s:s:{idx}", f"language={iso_code}"])

    if not is_mkv:
        cmd.extend(["-movflags", "+faststart"])
    cmd.append(str(dest_file))
    return cmd


def _parse_external_output_metadata(output: str) -> tuple[str | None, Path | None]:
    """Harici yt-dlp.exe çıktısından nihai başlık ve dosya yolunu ayrıştırır."""
    title: str | None = None
    filepath: Path | None = None
    fallback_dest: Path | None = None

    for raw_line in (output or "").splitlines():
        line = strip_ansi(raw_line).strip()
        if not line:
            continue
        if line.startswith(_EXE_FILEPATH_MARKER):
            candidate = line[len(_EXE_FILEPATH_MARKER) :].strip()
            if candidate and candidate.lower() != "na":
                filepath = Path(candidate)
            continue
        if line.startswith(_EXE_TITLE_MARKER):
            candidate = line[len(_EXE_TITLE_MARKER) :].strip()
            if candidate and candidate.lower() != "na":
                title = candidate
            continue

        merger_m = _EXE_MERGER_RE.search(line)
        if merger_m:
            fallback_dest = Path(merger_m.group(1).strip())
            continue
        extract_m = _EXE_EXTRACT_RE.search(line)
        if extract_m:
            fallback_dest = Path(extract_m.group(1).strip())
            continue
        dest_m = _EXE_DEST_RE.search(line)
        if dest_m:
            fallback_dest = Path(dest_m.group(1).strip())

    resolved_path = filepath or fallback_dest
    if not title and resolved_path is not None:
        title = resolved_path.stem
    return title, resolved_path


def _first_line(text: object, max_len: int = 95) -> str:
    """Metindeki ilk boş olmayan satırı güvenle (IndexError olmadan) döndürür."""
    cleaned = strip_ansi(text)
    for line in cleaned.splitlines():
        stripped = line.strip()
        if stripped:
            return stripped[:max_len]
    return ""


def download_requires_ffmpeg(request: DownloadRequest, format_selector: str) -> bool:
    """İstenen indirme işleminin birleştirme/dönüştürme için FFmpeg gerektirip gerektirmediğini döndürür."""
    out_fmt = request.effective_output_format
    if out_fmt.is_audio or out_fmt == OutputFormat.MKV:
        return True
    if request.clip_range is not None:
        return True
    if (
        request.download_subtitles
        and request.embed_subtitles
        and bool(request.subtitle_langs)
        and out_fmt.supports_subtitle_embed
    ):
        return True
    return "+" in (format_selector or "")


def _verify_ffmpeg_executable(ffmpeg_path: Path) -> bool:
    """FFmpeg ikilisinin çalıştırılabilir olduğunu (-version) kısa süreli önbellekle doğrular."""
    if not is_valid_engine_binary(ffmpeg_path):
        return False
    try:
        st = ffmpeg_path.stat()
    except OSError:
        return False
    cache_key = (str(ffmpeg_path), st.st_size, st.st_mtime_ns)
    with _FFMPEG_VERIFY_LOCK:
        cached = _FFMPEG_VERIFY_CACHE.get(cache_key)
    if cached is not None:
        return cached

    creationflags = 0x08000000 if sys.platform == "win32" else 0
    try:
        proc = subprocess.run(
            [str(ffmpeg_path), "-version"],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=6,
            creationflags=creationflags,
            check=False,
        )
        ok = proc.returncode == 0 and "ffmpeg" in (proc.stdout or proc.stderr or "").lower()
    except (OSError, subprocess.SubprocessError):
        ok = False

    with _FFMPEG_VERIFY_LOCK:
        _FFMPEG_VERIFY_CACHE[cache_key] = ok
    return ok


def _has_unmerged_ffmpeg_warning(output: str) -> bool:
    """yt-dlp.exe çıktısında FFmpeg eksikliği/birleştirmeme uyarısı olup olmadığını kontrol eder."""
    lower = strip_ansi(output or "").lower()
    return any(
        tok in lower
        for tok in (
            "the formats won't be merged",
            "ffmpeg is not installed",
            "ffprobe and ffmpeg not found",
            "ffmpeg not found",
        )
    )


def _extract_external_filepaths(output: str) -> list[Path]:
    """Harici yt-dlp.exe çıktısındaki tüm benzersiz nihai dosya yollarını toplar."""
    paths: list[Path] = []
    seen: set[str] = set()
    for raw_line in (output or "").splitlines():
        line = strip_ansi(raw_line).strip()
        if not line.startswith(_EXE_FILEPATH_MARKER):
            continue
        candidate = line[len(_EXE_FILEPATH_MARKER) :].strip()
        if candidate and candidate.lower() != "na" and candidate not in seen:
            seen.add(candidate)
            paths.append(Path(candidate))
    return paths


def classify_ytdlp_error(exc: Exception) -> Exception:
    """
    yt-dlp / OS hatalarını sınıflandırır.
    Disk/izin/FFmpeg/iptal hataları asla gereksiz Selenium fallback'ini tetiklememelidir.
    """
    if isinstance(exc, MebYtdError):
        return exc

    msg = strip_ansi(exc)
    lower = msg.lower()

    if isinstance(exc, PermissionError) or "permission denied" in lower or "no space left" in lower:
        return DiskWriteError(f"Disk veya klasör yazma hatası: {msg}")

    if (
        "ffmpeg is not installed" in lower
        or "ffprobe and ffmpeg not found" in lower
        or "ffmpeg not found" in lower
        or "postprocessing: ffmpeg" in lower
        or "the formats won't be merged" in lower
        or ("ffmpeg" in lower and ("not installed" in lower or "not found" in lower))
    ):
        return FfmpegRequiredError(
            "Video ve sesi birleştirmek veya dönüştürmek için FFmpeg (ffmpeg.exe) bulunamadı ya da "
            "çalıştırılamadı. Lütfen 'Ayarlar & Tanılama' sekmesinden 'Eksik Motorları Kur' "
            "butonuyla FFmpeg'i kurup tekrar deneyin."
        )

    if "requested format is not available" in lower or "format not available" in lower:
        return FormatNotFoundError(msg)

    # Altyazı 429 veya bulunamama hataları video indirmeyi bozmamalıdır
    if (
        "unable to download video subtitles" in lower
        or "there are no subtitles" in lower
        or ("subtitle" in lower and ("429" in lower or "404" in lower or "unable" in lower))
    ):
        return SubtitleDownloadError(msg)

    if any(
        token in lower
        for token in (
            "sign in to confirm",
            "not a bot",
            "cookies",
            "age-restricted",
            "too many requests",
        )
    ) or _AUTH_WORD_RE.search(lower):
        return AuthRequiredError(msg)

    return exc


def _is_dpapi_or_browser_cookie_error(text: str) -> bool:
    lower = text.lower()
    return (
        "dpapi" in lower
        or "could not copy chrome cookie database" in lower
        or "could not find chrome cookies" in lower
        or "could not find edge cookies" in lower
        or "could not find firefox cookies" in lower
    )


def _is_transient_http_403(text: str) -> bool:
    lower = text.lower()
    return "http error 403" in lower or "403: forbidden" in lower


def _is_selenium_strategy(strategy: AuthStrategy) -> bool:
    return "selenium" in strategy.name.lower()


def _disable_subtitles(req: DownloadRequest) -> DownloadRequest:
    return replace(
        req,
        download_subtitles=False,
        embed_subtitles=False,
        subtitle_langs=(),
        include_auto_subtitles=False,
    )


def _without_clip_range(req: DownloadRequest, output_dir: Path) -> DownloadRequest:
    return replace(req, output_dir=output_dir, clip_range=None)


def format_clip_tag(seconds: int) -> str:
    """Windows dosya adlarıyla uyumlu zaman etiketi üretir (örn. 30 -> '00-30', 3665 -> '01-01-05')."""
    total = max(0, int(seconds))
    hours, rem = divmod(total, 3600)
    minutes, secs = divmod(rem, 60)
    if hours > 0:
        return f"{hours:02d}-{minutes:02d}-{secs:02d}"
    return f"{minutes:02d}-{secs:02d}"


def build_local_trim_command(
    ffmpeg_path: Path,
    source_file: Path,
    dest_file: Path,
    clip: ClipRange,
    mode: DownloadMode,
    bitrate: int | None = None,
    cut_mode: ClipCutMode = ClipCutMode.ACCURATE_H264,
    output_format: OutputFormat | None = None,
) -> list[str]:
    """Yerel FFmpeg ile kare-hassas (H.264) veya hızlı (kopya) klip kesme komutu üretir."""
    out_fmt = resolve_output_format(mode, output_format)
    duration = clip.end_seconds - clip.start_seconds
    base = [
        str(ffmpeg_path),
        "-y",
        "-hide_banner",
        "-loglevel",
        "error",
        "-ss",
        str(clip.start_seconds),
        "-i",
        str(source_file),
        "-t",
        str(duration),
    ]
    if out_fmt == OutputFormat.MP3:
        if cut_mode == ClipCutMode.FAST_COPY and source_file.suffix.lower() == ".mp3":
            return base + ["-vn", "-c:a", "copy", str(dest_file)]
        return base + [
            "-vn",
            "-c:a",
            "libmp3lame",
            "-b:a",
            f"{bitrate or 192}k",
            str(dest_file),
        ]
    if out_fmt == OutputFormat.M4A:
        if cut_mode == ClipCutMode.FAST_COPY and source_file.suffix.lower() == ".m4a":
            return base + ["-vn", "-c:a", "copy", str(dest_file)]
        return base + [
            "-vn",
            "-c:a",
            "aac",
            "-b:a",
            f"{bitrate or 192}k",
            str(dest_file),
        ]
    if out_fmt == OutputFormat.WAV:
        return base + ["-vn", "-c:a", "pcm_s16le", str(dest_file)]
    if out_fmt == OutputFormat.FLAC:
        return base + ["-vn", "-c:a", "flac", str(dest_file)]

    is_mkv = out_fmt == OutputFormat.MKV or dest_file.suffix.lower() == ".mkv"
    if cut_mode == ClipCutMode.FAST_COPY:
        extra = [] if is_mkv else ["-movflags", "+faststart"]
        return base + [
            "-map",
            "0:v:0",
            "-map",
            "0:a?",
            "-map",
            "0:s?",
            "-c",
            "copy",
            *extra,
            str(dest_file),
        ]
    sub_codec = "srt" if is_mkv else "mov_text"
    extra = [] if is_mkv else ["-movflags", "+faststart"]
    return base + [
        "-map",
        "0:v:0",
        "-map",
        "0:a?",
        "-map",
        "0:s?",
        "-c:v",
        "libx264",
        "-preset",
        "veryfast",
        "-crf",
        "20",
        "-pix_fmt",
        "yuv420p",
        "-c:a",
        "aac",
        "-b:a",
        "192k",
        "-c:s",
        sub_codec,
        *extra,
        str(dest_file),
    ]


def build_subtitle_trim_command(
    ffmpeg_path: Path,
    source_sub: Path,
    dest_sub: Path,
    clip: ClipRange,
) -> list[str]:
    """Harici altyazı dosyasını (.srt/.vtt) klip aralığına göre keser ve zaman damgalarını sıfırlar."""
    duration = clip.end_seconds - clip.start_seconds
    return [
        str(ffmpeg_path),
        "-y",
        "-hide_banner",
        "-loglevel",
        "error",
        "-ss",
        str(clip.start_seconds),
        "-i",
        str(source_sub),
        "-t",
        str(duration),
        str(dest_sub),
    ]


def _default_clip_trimmer(
    cmd: list[str],
    cancel_event: threading.Event | None,
) -> tuple[int, str]:
    creationflags = 0x08000000 if sys.platform == "win32" else 0
    proc = subprocess.Popen(
        cmd,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        encoding="utf-8",
        errors="replace",
        creationflags=creationflags,
    )
    try:
        while True:
            if cancel_event and cancel_event.is_set():
                proc.terminate()
                try:
                    proc.wait(timeout=3)
                except subprocess.TimeoutExpired:
                    proc.kill()
                raise DownloadCancelledError("Klip kesme kullanıcı tarafından iptal edildi.")
            try:
                _stdout, stderr = proc.communicate(timeout=0.2)
                return proc.returncode or 0, (stderr or "").strip()
            except subprocess.TimeoutExpired:
                continue
    finally:
        if proc.poll() is None:
            with contextlib.suppress(OSError):
                proc.kill()


def _sanitize_filename_template(template: str) -> str:
    """Dosya adı şablonundaki mutlak yol, sürücü öneki ve '..' bileşenlerini temizler."""
    raw = (template or "").strip()
    if not raw:
        return "%(title)s.%(ext)s"
    normalized = raw.replace("\\", "/")
    normalized = re.sub(r"^[A-Za-z]:", "", normalized)
    safe_parts = [
        part
        for part in normalized.split("/")
        if part and part not in {".", ".."}
    ]
    if not safe_parts:
        return "%(title)s.%(ext)s"
    return "/".join(safe_parts)


def _find_downloaded_media_file(
    temp_dir: Path,
    mode: DownloadMode,
    hint: Path | None = None,
    output_format: OutputFormat | None = None,
) -> Path | None:
    """Geçici indirme klasöründeki nihai birleştirilmiş video veya ses dosyasını bulur."""
    out_fmt = resolve_output_format(mode, output_format)
    preferred_ext = f".{out_fmt.value}"
    base_exts: tuple[str, ...]
    if out_fmt.is_audio:
        base_exts = (".mp3", ".m4a", ".wav", ".flac", ".opus", ".webm")
    else:
        base_exts = (".mp4", ".mkv", ".webm", ".mov")
    preferred_exts = (preferred_ext,) + tuple(e for e in base_exts if e != preferred_ext)
    ignored_exts = {".part", ".ytdl", ".tmp", ".srt", ".vtt", ".ass", ".jpg", ".png", ".webp", ".json"}

    resolved_temp = temp_dir.resolve()
    if (
        hint
        and hint.exists()
        and resolved_temp in hint.resolve().parents
        and hint.suffix.lower() in preferred_exts
    ):
        return hint

    candidates = [
        p
        for p in temp_dir.rglob("*")
        if p.is_file() and p.suffix.lower() not in ignored_exts and not p.name.endswith(".part")
    ]
    if not candidates:
        return None

    def _rank(path: Path) -> tuple[int, int]:
        ext = path.suffix.lower()
        ext_score = preferred_exts.index(ext) if ext in preferred_exts else len(preferred_exts)
        try:
            size = path.stat().st_size
        except OSError:
            size = 0
        return (ext_score, -size)

    candidates.sort(key=_rank)
    return candidates[0]


def _default_ydl_factory(options: dict[str, Any]) -> Any:
    import yt_dlp

    return yt_dlp.YoutubeDL(options)


def _wait_cancellable(seconds: float, cancel_event: threading.Event | None) -> None:
    if seconds <= 0:
        return
    if cancel_event is not None:
        if cancel_event.wait(seconds):
            raise DownloadCancelledError("İndirme kullanıcı tarafından iptal edildi.")
    else:
        time.sleep(seconds)


def _default_external_runner(
    cmd: list[str],
    progress_cb: ProgressCallback | None,
    cancel_event: threading.Event | None,
) -> tuple[int, str]:
    creationflags = 0x08000000 if sys.platform == "win32" else 0
    run_env = os.environ.copy()
    run_env["PYTHONUTF8"] = "1"
    run_env["PYTHONIOENCODING"] = "utf-8"
    proc = subprocess.Popen(
        cmd,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        encoding="utf-8",
        errors="replace",
        env=run_env,
        creationflags=creationflags,
    )
    tail_lines: list[str] = []
    marker_lines: list[str] = []
    line_queue: queue.Queue[str | None] = queue.Queue()

    def _reader() -> None:
        assert proc.stdout is not None
        try:
            for raw_line in proc.stdout:
                line_queue.put(raw_line)
        finally:
            line_queue.put(None)

    reader_thread = threading.Thread(target=_reader, daemon=True)
    reader_thread.start()

    try:
        while True:
            if cancel_event and cancel_event.is_set():
                proc.terminate()
                try:
                    proc.wait(timeout=3)
                except subprocess.TimeoutExpired:
                    proc.kill()
                raise DownloadCancelledError("İndirme kullanıcı tarafından iptal edildi.")

            try:
                raw_line = line_queue.get(timeout=0.15)
            except queue.Empty:
                if proc.poll() is not None and not reader_thread.is_alive():
                    break
                continue

            if raw_line is None:
                break

            clean = strip_ansi(raw_line).strip()
            if not clean:
                continue
            if clean.startswith((_EXE_FILEPATH_MARKER, _EXE_TITLE_MARKER)):
                marker_lines.append(clean)
            else:
                tail_lines.append(clean)
                if len(tail_lines) > 25:
                    tail_lines.pop(0)

            pct_match = _EXE_PROGRESS_PCT_RE.search(clean)
            if pct_match and progress_cb:
                try:
                    pct = float(pct_match.group(1))
                except ValueError:
                    pct = 0.0
                speed_match = _EXE_PROGRESS_SPEED_RE.search(clean)
                eta_match = _EXE_PROGRESS_ETA_RE.search(clean)
                progress_cb(
                    ProgressInfo(
                        percent=min(pct, 100.0),
                        speed_text=speed_match.group(1) if speed_match else "",
                        eta_text=eta_match.group(1) if eta_match else "",
                        phase="İndiriliyor (yt-dlp.exe)",
                        stream_label="Harici Motor",
                    )
                )
        returncode = proc.wait()
        combined = tail_lines + marker_lines
        return returncode, "\n".join(combined)
    finally:
        if proc.poll() is None:
            with contextlib.suppress(OSError):
                proc.kill()


class DownloaderService:
    """Video önizleme, playlist çözümleme ve çok katmanlı indirme orkestratörü."""

    def __init__(
        self,
        paths: AppPaths,
        ydl_factory: YdlFactory | None = None,
        strategies_factory: Callable[[str], list[AuthStrategy]] | None = None,
        external_runner: ExternalRunner | None = None,
        clip_trimmer: ClipTrimmer | None = None,
        progress_throttle_seconds: float = 0.12,
        retry_delay_seconds: float = 1.5,
        cookie_cache_ttl_seconds: float = 900.0,
        subtitle_retry_sleep_seconds: int = 3,
        require_ffmpeg_precheck: bool | None = None,
        ffmpeg_verifier: FfmpegVerifier | None = None,
    ) -> None:
        self.paths = paths
        self._ydl_factory = ydl_factory or _default_ydl_factory
        self._strategies_factory = strategies_factory
        self._external_runner = external_runner or _default_external_runner
        self._clip_trimmer = clip_trimmer or _default_clip_trimmer
        self._progress_throttle_seconds = progress_throttle_seconds
        self._retry_delay_seconds = retry_delay_seconds
        self._cookie_cache_ttl_seconds = cookie_cache_ttl_seconds
        self._subtitle_retry_sleep_seconds = max(0, int(subtitle_retry_sleep_seconds))
        self._require_ffmpeg_precheck = (
            (ydl_factory is None)
            if require_ffmpeg_precheck is None
            else bool(require_ffmpeg_precheck)
        )
        self._ffmpeg_verifier: FfmpegVerifier = ffmpeg_verifier or _verify_ffmpeg_executable

        self._state_lock = threading.Lock()
        self._disabled_strategies: set[str] = set()
        self._cached_selenium_cookie: Path | None = None
        self._cached_selenium_ts: float = 0.0
        self._cookie_refcounts: dict[Path, int] = {}
        self._deferred_cookie_unlinks: set[Path] = set()
        self._last_working_strategy: str | None = None
        self._cleanup_orphaned_temp_cookies()

    def _cleanup_orphaned_temp_cookies(self, max_age_seconds: float = 1800.0) -> None:
        tmp_dir = self.paths.data_dir / ".tmp"
        if not tmp_dir.exists():
            return
        cutoff = time.time() - max_age_seconds
        for path in tmp_dir.glob("meb_ytd_cookies_*.txt"):
            with contextlib.suppress(OSError):
                if path.is_file() and path.stat().st_mtime < cutoff:
                    path.unlink(missing_ok=True)

    def _retire_cookie_path(self, path: Path | None) -> None:
        if path is None:
            return
        should_unlink = False
        with self._state_lock:
            if self._cookie_refcounts.get(path, 0) > 0:
                self._deferred_cookie_unlinks.add(path)
            else:
                self._deferred_cookie_unlinks.discard(path)
                should_unlink = True
        if should_unlink and path.exists():
            with contextlib.suppress(OSError):
                path.unlink()

    def _release_cached_cookie_ref(self, cookie_path: Path) -> None:
        should_unlink = False
        with self._state_lock:
            count = self._cookie_refcounts.get(cookie_path, 0) - 1
            if count <= 0:
                self._cookie_refcounts.pop(cookie_path, None)
                if cookie_path in self._deferred_cookie_unlinks:
                    self._deferred_cookie_unlinks.discard(cookie_path)
                    should_unlink = True
            else:
                self._cookie_refcounts[cookie_path] = count
        if should_unlink and cookie_path.exists():
            with contextlib.suppress(OSError):
                cookie_path.unlink()

    def close(self) -> None:
        """Oturum boyunca önbellekte tutulan geçici Selenium çerez dosyasını temizler."""
        self._invalidate_cached_selenium_cookie()
        to_unlink: list[Path] = []
        with self._state_lock:
            for path in list(self._deferred_cookie_unlinks):
                if self._cookie_refcounts.get(path, 0) <= 0:
                    self._deferred_cookie_unlinks.discard(path)
                    to_unlink.append(path)
        for path in to_unlink:
            if path.exists():
                with contextlib.suppress(OSError):
                    path.unlink()

    def reset_session_cache(self) -> None:
        """Oturum içi strateji ve çerez önbelleğini sıfırlar."""
        with self._state_lock:
            self._disabled_strategies.clear()
            self._last_working_strategy = None
        self._invalidate_cached_selenium_cookie()

    def _get_cached_selenium_cookie(self) -> Path | None:
        with self._state_lock:
            path = self._cached_selenium_cookie
            ts = self._cached_selenium_ts
        if path is None:
            return None
        if not path.exists() or (time.monotonic() - ts) > self._cookie_cache_ttl_seconds:
            self._invalidate_cached_selenium_cookie()
            return None
        return path

    def _store_cached_selenium_cookie(self, cookie_path: Path) -> None:
        old_path: Path | None = None
        with self._state_lock:
            if self._cached_selenium_cookie and self._cached_selenium_cookie != cookie_path:
                old_path = self._cached_selenium_cookie
            self._cached_selenium_cookie = cookie_path
            self._cached_selenium_ts = time.monotonic()
        self._retire_cookie_path(old_path)

    def _invalidate_cached_selenium_cookie(self) -> None:
        with self._state_lock:
            old_path = self._cached_selenium_cookie
            self._cached_selenium_cookie = None
            self._cached_selenium_ts = 0.0
        self._retire_cookie_path(old_path)

    def _mark_strategy_disabled(self, strategy_name: str, reason: str) -> None:
        with self._state_lock:
            if strategy_name in self._disabled_strategies:
                return
            self._disabled_strategies.add(strategy_name)
        logger.info("[*] %s (%s) nedeniyle bu oturumda atlanacak.", strategy_name, reason)

    def _mark_strategy_working(self, strategy_name: str) -> None:
        with self._state_lock:
            self._last_working_strategy = strategy_name

    def _get_strategies(self, browser_preference: str) -> list[AuthStrategy]:
        if self._strategies_factory is not None:
            raw = list(self._strategies_factory(browser_preference))
        else:
            raw = build_auth_strategies(
                static_cookie_path=self.paths.static_cookies_file,
                chromedriver_path=self.paths.chromedriver_path,
                browser_preference=browser_preference,
                temp_dir=self.paths.data_dir / ".tmp",
            )

        with self._state_lock:
            disabled = set(self._disabled_strategies)
            preferred = self._last_working_strategy

        filtered = [s for s in raw if s.name not in disabled]
        if not filtered:
            filtered = raw

        if preferred:
            filtered.sort(key=lambda s: 0 if s.name == preferred else 1)
        return filtered

    def _acquire_auth(
        self,
        strategy: AuthStrategy,
        url: str,
        *,
        ignore_ssl_errors: bool,
        cancel_event: threading.Event | None,
        force_fresh: bool = False,
    ) -> tuple[AuthContext, bool]:
        """Strateji için oturum çerezi döndürür; (AuthContext, used_cache) ikilisi verir."""
        if _is_selenium_strategy(strategy) and not force_fresh:
            expired_path: Path | None = None
            cached: Path | None = None
            with self._state_lock:
                candidate = self._cached_selenium_cookie
                ts = self._cached_selenium_ts
                if candidate is not None:
                    if not candidate.exists() or (time.monotonic() - ts) > self._cookie_cache_ttl_seconds:
                        expired_path = candidate
                        self._cached_selenium_cookie = None
                        self._cached_selenium_ts = 0.0
                    else:
                        cached = candidate
                        self._cookie_refcounts[cached] = self._cookie_refcounts.get(cached, 0) + 1
            if expired_path is not None:
                self._retire_cookie_path(expired_path)
            if cached is not None:
                cached_ref = cached

                def _release_ref() -> None:
                    self._release_cached_cookie_ref(cached_ref)

                return (
                    AuthContext(
                        name=f"{strategy.name} (oturum önbelleği)",
                        cookiefile=cached_ref,
                        cleanup_file=None,
                        on_cleanup=_release_ref,
                    ),
                    True,
                )
        auth = strategy.acquire(
            url,
            ignore_ssl_errors=ignore_ssl_errors,
            cancel_event=cancel_event,
        )
        return auth, False

    def build_ytdlp_options(
        self,
        request: DownloadRequest,
        format_selector: str,
        bitrate: int | None,
        auth: AuthContext,
        *,
        skip_download: bool = False,
        subtitles_only: bool = False,
        allow_playlist: bool = False,
        progress_cb: ProgressCallback | None = None,
        cancel_event: threading.Event | None = None,
        final_file_holder: list[Path] | None = None,
    ) -> dict[str, Any]:
        """İndirme veya meta veri çekme için yt-dlp seçenek sözlüğünü üretir."""
        last_emit = [0.0]
        stream_index = [1]

        def _progress_hook(data: dict[str, Any]) -> None:
            if cancel_event and cancel_event.is_set():
                raise DownloadCancelledError("İndirme kullanıcı tarafından iptal edildi.")

            status = data.get("status")
            if status == "downloading":
                now = time.monotonic()
                if now - last_emit[0] < self._progress_throttle_seconds:
                    return
                last_emit[0] = now

                total = data.get("total_bytes") or data.get("total_bytes_estimate") or 0
                downloaded = data.get("downloaded_bytes") or 0
                percent = (downloaded / total) * 100.0 if total > 0 else 0.0
                speed = strip_ansi(data.get("_speed_str") or "Hesaplanıyor...")
                eta = strip_ansi(data.get("_eta_str") or "...")
                if progress_cb:
                    progress_cb(
                        ProgressInfo(
                            percent=min(percent, 100.0),
                            speed_text=speed,
                            eta_text=eta,
                            phase="İndiriliyor",
                            stream_label=f"Akış #{stream_index[0]}",
                        )
                    )
            elif status == "finished":
                filename = data.get("filename")
                if filename and final_file_holder is not None:
                    final_file_holder.append(Path(filename))
                stream_index[0] += 1
                if progress_cb:
                    progress_cb(
                        ProgressInfo(
                            percent=100.0,
                            phase="Birleştiriliyor / Dönüştürülüyor (FFmpeg)",
                        )
                    )

        def _postprocessor_hook(data: dict[str, Any]) -> None:
            if data.get("status") != "finished":
                return
            info_dict = data.get("info_dict")
            if isinstance(info_dict, dict):
                filepath = info_dict.get("filepath")
                if filepath and final_file_holder is not None:
                    final_file_holder.append(Path(str(filepath)))

        out_fmt = request.effective_output_format
        effective_skip = skip_download or subtitles_only
        base_template = _sanitize_filename_template(request.filename_template)
        template = (
            base_template
            if effective_skip
            else apply_audio_lang_tag(
                base_template,
                request.audio_langs,
                multi_audio=request.multi_audio and out_fmt.supports_multi_audio,
            )
        )
        options: dict[str, Any] = {
            "ffmpeg_location": str(self._resolve_ffmpeg_location()),
            "outtmpl": str(request.output_dir / template),
            "nocheckcertificate": request.ignore_ssl_errors,
            "progress_hooks": [_progress_hook],
            "postprocessor_hooks": [_postprocessor_hook],
            "quiet": True,
            "no_warnings": True,
            "noplaylist": not allow_playlist,
            "format": format_selector,
            "windowsfilenames": True,
            "retries": 5,
            "fragment_retries": 5,
            "file_access_retries": 3,
        }

        if effective_skip:
            options["skip_download"] = True

        if (
            not effective_skip
            and out_fmt.supports_multi_audio
            and request.multi_audio
            and len(request.audio_langs) >= 2
        ):
            options["allow_multiple_audio_streams"] = True

        if request.proxy_url.strip():
            options["proxy"] = request.proxy_url.strip()

        if request.rate_limit_kbps > 0 and not effective_skip:
            options["ratelimit"] = int(request.rate_limit_kbps) * 1024

        if auth.cookiefile and auth.cookiefile.exists():
            options["cookiefile"] = str(auth.cookiefile)

        if auth.cookiesfrombrowser:
            options["cookiesfrombrowser"] = auth.cookiesfrombrowser

        if self.paths.deno_path.exists():
            options["js_runtimes"] = {"deno": {"path": str(self.paths.deno_path)}}

        if auth.player_clients:
            options["extractor_args"] = {"youtube": {"player_client": auth.player_clients}}

        # Klip zaman aralığı
        if request.clip_range is not None and not effective_skip:
            clip = request.clip_range

            def _clip_range_callback(info_dict: dict[str, Any], _ydl: Any) -> list[dict[str, float]]:
                start = float(clip.start_seconds)
                end = float(clip.end_seconds)
                duration = info_dict.get("duration") if isinstance(info_dict, dict) else None
                if isinstance(duration, (int, float)) and duration > 0 and end > duration:
                    end = float(duration)
                return [{"start_time": start, "end_time": end}]

            options["download_ranges"] = _clip_range_callback
            options["force_keyframes_at_cuts"] = True

        # Altyazı ayarları (YouTube yerel vtt biçimi + 429 önleyici bekleme)
        if request.download_subtitles and (not skip_download or subtitles_only) and request.subtitle_langs:
            langs = [lang for lang in request.subtitle_langs if lang]
            if langs:
                options["writesubtitles"] = True
                options["writeautomaticsub"] = bool(request.include_auto_subtitles)
                options["subtitleslangs"] = langs
                options["subtitlesformat"] = "vtt/srt/best"
                if self._subtitle_retry_sleep_seconds > 0 and (
                    request.include_auto_subtitles or subtitles_only
                ):
                    options["sleep_subtitles"] = self._subtitle_retry_sleep_seconds
                    options["sleep_interval_requests"] = 1

        postprocessors: list[dict[str, Any]] = []
        if not effective_skip:
            if out_fmt.is_audio:
                if out_fmt == OutputFormat.MP3:
                    audio_quality = str(bitrate or 192)
                elif out_fmt == OutputFormat.M4A:
                    audio_quality = str(bitrate) if bitrate else "0"
                else:
                    audio_quality = "0"
                postprocessors.append(
                    {
                        "key": "FFmpegExtractAudio",
                        "preferredcodec": out_fmt.value,
                        "preferredquality": audio_quality,
                    }
                )
            else:
                options["merge_output_format"] = out_fmt.value
                if (
                    request.download_subtitles
                    and request.embed_subtitles
                    and request.subtitle_langs
                    and out_fmt.supports_subtitle_embed
                ):
                    postprocessors.append({"key": "FFmpegEmbedSubtitle"})

        if postprocessors:
            options["postprocessors"] = postprocessors

        return options

    def build_ytdlp_exe_command(
        self,
        request: DownloadRequest,
        format_selector: str,
        bitrate: int | None,
        cookiefile: Path | None = None,
        *,
        subtitles_only: bool = False,
    ) -> list[str]:
        """Harici yt-dlp.exe ikilisi için komut satırı argüman listesi üretir."""
        out_fmt = request.effective_output_format
        base_template = _sanitize_filename_template(request.filename_template)
        template = (
            base_template
            if subtitles_only
            else apply_audio_lang_tag(
                base_template,
                request.audio_langs,
                multi_audio=request.multi_audio and out_fmt.supports_multi_audio,
            )
        )
        cmd: list[str] = [
            str(self.paths.ytdlp_exe_path),
            "--no-playlist",
            "--windows-filenames",
            "--newline",
            "--abort-on-error",
            "--retries",
            "5",
            "--fragment-retries",
            "5",
            "--ffmpeg-location",
            str(self._resolve_ffmpeg_location()),
            "-o",
            str(request.output_dir / template),
        ]

        if subtitles_only:
            cmd.append("--skip-download")
        else:
            cmd.extend(
                [
                    "--no-simulate",
                    "--print",
                    f"after_move:{_EXE_FILEPATH_MARKER}%(filepath)s",
                    "--print",
                    f"after_move:{_EXE_TITLE_MARKER}%(title)s",
                    "-f",
                    format_selector,
                ]
            )
            if (
                out_fmt.supports_multi_audio
                and request.multi_audio
                and len(request.audio_langs) >= 2
            ):
                cmd.append("--audio-multistreams")

        if request.ignore_ssl_errors:
            cmd.append("--no-check-certificates")

        if request.proxy_url.strip():
            cmd.extend(["--proxy", request.proxy_url.strip()])

        if request.rate_limit_kbps > 0 and not subtitles_only:
            cmd.extend(["--limit-rate", f"{int(request.rate_limit_kbps)}K"])

        if self.paths.deno_path.exists():
            cmd.extend(["--js-runtimes", f"deno:{self.paths.deno_path}"])

        if cookiefile and cookiefile.exists():
            cmd.extend(["--cookies", str(cookiefile)])

        if request.clip_range is not None and not subtitles_only:
            clip = request.clip_range
            cmd.extend(
                [
                    "--download-sections",
                    f"*{clip.start_seconds}-{clip.end_seconds}",
                    "--force-keyframes-at-cuts",
                ]
            )

        if request.download_subtitles and request.subtitle_langs:
            langs = [lang for lang in request.subtitle_langs if lang]
            if langs:
                cmd.append("--write-subs")
                if request.include_auto_subtitles:
                    cmd.append("--write-auto-subs")
                if self._subtitle_retry_sleep_seconds > 0 and (
                    request.include_auto_subtitles or subtitles_only
                ):
                    cmd.extend(
                        [
                            "--sleep-subtitles",
                            str(self._subtitle_retry_sleep_seconds),
                            "--sleep-requests",
                            "1",
                        ]
                    )
                cmd.extend(["--sub-langs", ",".join(langs), "--sub-format", "vtt/srt/best"])

        if not subtitles_only:
            if out_fmt.is_audio:
                if out_fmt == OutputFormat.MP3:
                    audio_q = f"{bitrate or 192}K"
                elif out_fmt == OutputFormat.M4A:
                    audio_q = f"{bitrate}K" if bitrate else "0"
                else:
                    audio_q = "0"
                cmd.extend(
                    [
                        "-x",
                        "--audio-format",
                        out_fmt.value,
                        "--audio-quality",
                        audio_q,
                    ]
                )
            else:
                cmd.extend(["--merge-output-format", out_fmt.value])
                if (
                    request.download_subtitles
                    and request.embed_subtitles
                    and request.subtitle_langs
                    and out_fmt.supports_subtitle_embed
                ):
                    cmd.append("--embed-subs")

        cmd.append(request.url)
        return cmd

    def _try_external_ytdlp_fallback(
        self,
        request: DownloadRequest,
        format_selector: str,
        bitrate: int | None,
        *,
        progress_cb: ProgressCallback | None = None,
        cancel_event: threading.Event | None = None,
        subtitle_warning: str = "",
        extra_cookiefile: Path | None = None,
    ) -> DownloadResult | None:
        if not self.paths.ytdlp_exe_path.exists():
            return None

        active_req = request
        external_subtitle_rescue_req: DownloadRequest | None = None
        cookiefile = self._get_cached_selenium_cookie()
        if (cookiefile is None or not cookiefile.exists()) and extra_cookiefile and extra_cookiefile.exists():
            cookiefile = extra_cookiefile
        if (cookiefile is None or not cookiefile.exists()) and self.paths.static_cookies_file.exists():
            cookiefile = self.paths.static_cookies_file

        if self._require_ffmpeg_precheck:
            self.ensure_ffmpeg_available(active_req, format_selector)

        logger.info("[*] Gömülü motor başarısız oldu, güncel harici yt-dlp.exe deneniyor...")

        for _attempt in range(2):
            if cancel_event and cancel_event.is_set():
                raise DownloadCancelledError("İndirme kullanıcı tarafından iptal edildi.")

            cmd = self.build_ytdlp_exe_command(active_req, format_selector, bitrate, cookiefile=cookiefile)
            returncode, output = self._external_runner(cmd, progress_cb, cancel_event)
            if returncode == 0:
                if _has_unmerged_ffmpeg_warning(output):
                    raise FfmpegRequiredError(
                        "Harici yt-dlp.exe FFmpeg bulamadığı için video ve sesi birleştiremedi. "
                        "Lütfen 'Ayarlar & Tanılama' sekmesinden FFmpeg'i kurup tekrar deneyin."
                    )
                parsed_title, parsed_file = _parse_external_output_metadata(output)
                if "+" in format_selector:
                    emitted_paths = _extract_external_filepaths(output)
                    looks_unmerged = (
                        len(emitted_paths) >= 2
                        or (
                            parsed_file is not None
                            and _UNMERGED_FORMAT_SUFFIX_RE.search(parsed_file.name) is not None
                            and not _EXE_MERGER_RE.search(output or "")
                        )
                    )
                    if looks_unmerged:
                        raise FfmpegRequiredError(
                            "Video ve ses akışları birleştirilemedi (FFmpeg eksik veya çalışmıyor). "
                            "Sessiz video oluşmaması için işlem durduruldu; lütfen 'Ayarlar & Tanılama' "
                            "sekmesinden 'Eksik Motorları Kur' ile FFmpeg'i kurun."
                        )
                if (
                    external_subtitle_rescue_req is not None
                    and parsed_file is not None
                    and parsed_file.exists()
                ):
                    rescued, rescue_warn = self._rescue_subtitles_for_file(
                        external_subtitle_rescue_req,
                        parsed_file,
                        progress_cb=progress_cb,
                        cancel_event=cancel_event,
                        retained_cookie=cookiefile,
                    )
                    subtitle_warning = rescue_warn
                    if rescued and not rescue_warn:
                        logger.info("[✓] Altyazı kurtarıldı: %s", ", ".join(rescued))
                logger.info("[✓] BAŞARILI (Harici yt-dlp.exe) -> %s", active_req.output_dir)
                return DownloadResult(
                    url=active_req.url,
                    title=parsed_title or active_req.url,
                    mode=active_req.mode,
                    quality_label=active_req.selected_label,
                    output_dir=active_req.output_dir,
                    output_file=parsed_file,
                    strategy_used="Harici yt-dlp.exe motoru",
                    subtitle_warning=subtitle_warning,
                    output_format=active_req.effective_output_format,
                )

            classified = classify_ytdlp_error(RuntimeError(output or f"yt-dlp.exe çıkış kodu: {returncode}"))
            if isinstance(classified, FfmpegRequiredError):
                raise classified
            if isinstance(classified, SubtitleDownloadError) and active_req.download_subtitles:
                external_subtitle_rescue_req = active_req
                subtitle_warning = (
                    "Seçilen altyazı indirilemedi (mevcut değil veya YouTube 429 hız sınırı). "
                    "Video altyazısız olarak indirildi."
                )
                logger.warning("[!] yt-dlp.exe altyazı hatası verdi, altyazısız tekrar deneniyor...")
                active_req = _disable_subtitles(active_req)
                continue

            short = strip_ansi(classified).splitlines()[-1][:95] if str(classified) else f"Kod {returncode}"
            logger.warning("[!] Harici yt-dlp.exe başarısız: %s", short)
            return None

        return None

    def fetch_preview(
        self,
        raw_url: str,
        *,
        ignore_ssl_errors: bool = True,
        browser_for_cookies: str = "auto",
        proxy_url: str = "",
        cancel_event: threading.Event | None = None,
    ) -> VideoPreview:
        """Video başlığı, kanal, süre, küçük resim ve tüm mevcut akışları çeker."""
        url = validate_youtube_url(raw_url)
        logger.info("[*] Format ve video bilgisi çekiliyor: %s", url)

        probe_req = DownloadRequest(
            url=url,
            output_dir=self.paths.default_downloads_dir,
            ignore_ssl_errors=ignore_ssl_errors,
            browser_for_cookies=browser_for_cookies,
            proxy_url=proxy_url,
        )

        last_error: Exception | None = None
        for strategy in self._get_strategies(browser_for_cookies):
            if cancel_event and cancel_event.is_set():
                raise DownloadCancelledError("Format sorgulama iptal edildi.")

            for force_fresh in (False, True):
                auth: AuthContext | None = None
                used_cache = False
                try:
                    auth, used_cache = self._acquire_auth(
                        strategy,
                        url,
                        ignore_ssl_errors=ignore_ssl_errors,
                        cancel_event=cancel_event,
                        force_fresh=force_fresh,
                    )
                    options = self.build_ytdlp_options(
                        probe_req,
                        "bv*+ba/b",
                        None,
                        auth,
                        skip_download=True,
                        cancel_event=cancel_event,
                    )
                    with self._ydl_factory(options) as ydl:
                        info = ydl.extract_info(url, download=False)
                    if not info:
                        raise MebYtdError("Video bilgisi boş döndü.")

                    # Başarılı Selenium çerezini oturum boyunca yeniden kullanmak üzere sakla
                    if _is_selenium_strategy(strategy) and auth.cleanup_file and auth.cleanup_file.exists():
                        self._store_cached_selenium_cookie(auth.cleanup_file)
                        auth.cleanup_file = None
                    self._mark_strategy_working(strategy.name)

                    preview = parse_video_preview(url, info)
                    logger.info(
                        "[✓] '%s' — %d ses, %d video akışı listelendi.",
                        preview.title,
                        len(preview.audio_formats),
                        len(preview.video_formats),
                    )
                    return preview
                except DownloadCancelledError:
                    raise
                except Exception as exc:
                    classified = classify_ytdlp_error(exc)
                    if isinstance(classified, DiskWriteError):
                        raise classified from exc
                    last_error = classified
                    msg_text = strip_ansi(classified)
                    if _is_dpapi_or_browser_cookie_error(msg_text):
                        self._mark_strategy_disabled(strategy.name, "Windows DPAPI çerez şifrelemesi")
                    if used_cache:
                        logger.warning("[!] Önbellekteki Selenium çerezi geçersiz, taze çerez alınıyor...")
                        self._invalidate_cached_selenium_cookie()
                        continue
                    short = _first_line(msg_text, 90)
                    logger.warning("[!] Format çekilemedi (%s): %s", strategy.name, short)
                    break
                finally:
                    if auth is not None:
                        auth.cleanup()

        raise MebYtdError(f"Formatlar alınamadı: {last_error}")

    def fetch_playlist_entries(
        self,
        raw_url: str,
        *,
        ignore_ssl_errors: bool = True,
        browser_for_cookies: str = "auto",
        proxy_url: str = "",
        cancel_event: threading.Event | None = None,
    ) -> list[PlaylistEntry]:
        """Bir oynatma listesindeki tüm videoları hızlı (extract_flat) şekilde listeler."""
        url = validate_youtube_url(raw_url)
        logger.info("[*] Oynatma listesi çözümleniyor: %s", url)

        probe_req = DownloadRequest(
            url=url,
            output_dir=self.paths.default_downloads_dir,
            ignore_ssl_errors=ignore_ssl_errors,
            browser_for_cookies=browser_for_cookies,
            proxy_url=proxy_url,
        )

        last_error: Exception | None = None
        for strategy in self._get_strategies(browser_for_cookies):
            if cancel_event and cancel_event.is_set():
                raise DownloadCancelledError("Oynatma listesi çözümleme iptal edildi.")

            for force_fresh in (False, True):
                auth: AuthContext | None = None
                used_cache = False
                try:
                    auth, used_cache = self._acquire_auth(
                        strategy,
                        url,
                        ignore_ssl_errors=ignore_ssl_errors,
                        cancel_event=cancel_event,
                        force_fresh=force_fresh,
                    )
                    options = self.build_ytdlp_options(
                        probe_req,
                        "bv*+ba/b",
                        None,
                        auth,
                        skip_download=True,
                        allow_playlist=True,
                        cancel_event=cancel_event,
                    )
                    options["extract_flat"] = "in_playlist"
                    with self._ydl_factory(options) as ydl:
                        info = ydl.extract_info(url, download=False)
                        raw_entries_iter = (info or {}).get("entries") or []
                        raw_entries: list[Any] = []
                        for raw_item in raw_entries_iter:
                            if cancel_event and cancel_event.is_set():
                                raise DownloadCancelledError("Oynatma listesi çözümleme iptal edildi.")
                            raw_entries.append(raw_item)
                    if (
                        _is_selenium_strategy(strategy)
                        and auth.cleanup_file
                        and auth.cleanup_file.exists()
                    ):
                        self._store_cached_selenium_cookie(auth.cleanup_file)
                        auth.cleanup_file = None
                    self._mark_strategy_working(strategy.name)

                    entries: list[PlaylistEntry] = []
                    for idx, item in enumerate(raw_entries, start=1):
                        if not item:
                            continue
                        vid = item.get("id") or ""
                        item_url = item.get("url") or (
                            f"https://www.youtube.com/watch?v={vid}" if vid else ""
                        )
                        if item_url and not item_url.startswith("http"):
                            item_url = f"https://www.youtube.com/watch?v={item_url}"
                        if not item_url:
                            continue
                        entries.append(
                            PlaylistEntry(
                                index=idx,
                                title=str(item.get("title") or f"Video #{idx}"),
                                url=item_url,
                                duration_seconds=(
                                    int(item["duration"])
                                    if item.get("duration") is not None
                                    else None
                                ),
                            )
                        )
                    logger.info("[✓] Oynatma listesinde %d video bulundu.", len(entries))
                    return entries
                except DownloadCancelledError:
                    raise
                except Exception as exc:
                    classified = classify_ytdlp_error(exc)
                    if isinstance(classified, DiskWriteError):
                        raise classified from exc
                    last_error = classified
                    msg_text = strip_ansi(classified)
                    if _is_dpapi_or_browser_cookie_error(msg_text):
                        self._mark_strategy_disabled(strategy.name, "Windows DPAPI çerez şifrelemesi")
                    if used_cache:
                        logger.warning("[!] Önbellekteki Selenium çerezi geçersiz, taze çerez alınıyor...")
                        self._invalidate_cached_selenium_cookie()
                        continue
                    logger.warning("[!] Playlist okunamadı (%s): %s", strategy.name, msg_text[:90])
                    break
                finally:
                    if auth is not None:
                        auth.cleanup()

        raise MebYtdError(f"Oynatma listesi okunamadı: {last_error}")

    def _resolve_ffmpeg_location(self) -> Path:
        if is_valid_engine_binary(self.paths.ffmpeg_path):
            return self.paths.bin_dir
        found = shutil.which("ffmpeg")
        if found and is_valid_engine_binary(Path(found)):
            return Path(found).parent
        return self.paths.bin_dir

    def has_usable_ffmpeg(self) -> bool:
        candidate = self._find_ffmpeg_optional()
        return candidate is not None and bool(self._ffmpeg_verifier(candidate))

    def ensure_ffmpeg_available(self, request: DownloadRequest, format_selector: str) -> None:
        if download_requires_ffmpeg(request, format_selector) and not self.has_usable_ffmpeg():
            raise FfmpegRequiredError(
                "Video ve sesi birleştirmek veya dönüştürmek için FFmpeg (ffmpeg.exe) eksik veya çalışmıyor. "
                "Lütfen 'Ayarlar & Tanılama' sekmesinden 'Eksik Motorları Kur' butonuyla FFmpeg'i kurup tekrar deneyin."
            )

    def _resolve_ffmpeg_binary(self) -> Path:
        found = self._find_ffmpeg_optional()
        if found is not None:
            return found
        raise FfmpegRequiredError(
            "Klip kesme için FFmpeg bulunamadı. Lütfen 'Ayarlar & Tanılama' sekmesinden eksik motorları kurun."
        )

    def _download_and_trim_locally(
        self,
        request: DownloadRequest,
        mode: DownloadMode,
        bitrate: int | None,
        *,
        progress_cb: ProgressCallback | None = None,
        cancel_event: threading.Event | None = None,
    ) -> DownloadResult:
        """
        Videoyu güvenilir normal akışla geçici klasöre indirir ve yerel FFmpeg ile
        istenen zaman aralığını kare-hassas biçimde keser.
        MEB Fatih SSL vekili ve YouTube download_ranges / format kısıtlarını tamamen aşar.
        """
        assert request.clip_range is not None
        clip = request.clip_range
        ffmpeg_bin = self._resolve_ffmpeg_binary()

        tmp_dir = Path(tempfile.mkdtemp(prefix=".meb_clip_", dir=str(request.output_dir)))
        try:
            full_req = _without_clip_range(request, tmp_dir)
            base_result = self._download_with_strategies(
                full_req,
                mode,
                bitrate,
                progress_cb=progress_cb,
                cancel_event=cancel_event,
            )

            if cancel_event and cancel_event.is_set():
                raise DownloadCancelledError("Klip kesme kullanıcı tarafından iptal edildi.")

            out_fmt = request.effective_output_format
            source_file = _find_downloaded_media_file(
                tmp_dir, mode, hint=base_result.output_file, output_format=out_fmt
            )
            if source_file is None or not source_file.exists():
                raise MebYtdError("İndirilen kaynak medya dosyası klip kesme için bulunamadı.")

            clip_tag = f"[{format_clip_tag(clip.start_seconds)}_{format_clip_tag(clip.end_seconds)}]"
            dest_ext = f".{out_fmt.value}"
            dest_file = request.output_dir / f"{source_file.stem} {clip_tag}{dest_ext}"

            if progress_cb:
                progress_cb(
                    ProgressInfo(
                        percent=100.0,
                        phase="Klip kesiliyor (Yerel FFmpeg)...",
                        stream_label=clip_tag,
                    )
                )
            logger.info(
                "[*] Yerel FFmpeg ile klip kesiliyor (%s -> %s)...",
                clip_tag,
                dest_file.name,
            )

            cmd = build_local_trim_command(
                ffmpeg_path=ffmpeg_bin,
                source_file=source_file,
                dest_file=dest_file,
                clip=clip,
                mode=mode,
                bitrate=bitrate,
                cut_mode=request.clip_cut_mode,
                output_format=out_fmt,
            )
            returncode, err_out = self._clip_trimmer(cmd, cancel_event)
            if returncode != 0 or not dest_file.exists() or dest_file.stat().st_size == 0:
                if dest_file.exists():
                    with contextlib.suppress(OSError):
                        dest_file.unlink(missing_ok=True)
                short_err = strip_ansi(err_out).splitlines()[-1][:120] if err_out else f"FFmpeg çıkış kodu: {returncode}"
                raise MebYtdError(f"Yerel FFmpeg klip kesme hatası: {short_err}")

            # Harici altyazı dosyası (.srt/.vtt) indirildiyse klip aralığına göre senkronize kesip taşı
            for sub_file in tmp_dir.rglob("*"):
                if sub_file.is_file() and sub_file.suffix.lower() in {".srt", ".vtt"}:
                    if sub_file.name.startswith(source_file.stem):
                        suffix_tail = sub_file.name[len(source_file.stem) :]
                        target_sub = request.output_dir / f"{dest_file.stem}{suffix_tail}"
                    else:
                        target_sub = request.output_dir / f"{sub_file.stem} {clip_tag}{sub_file.suffix}"

                    sub_cmd = build_subtitle_trim_command(ffmpeg_bin, sub_file, target_sub, clip)
                    sub_rc, _sub_err = self._clip_trimmer(sub_cmd, cancel_event)
                    if sub_rc != 0 or not target_sub.exists() or target_sub.stat().st_size == 0:
                        with contextlib.suppress(OSError):
                            shutil.copy2(sub_file, target_sub)

            final_title = base_result.title
            if final_title == request.url and source_file.stem:
                final_title = source_file.stem

            logger.info("[✓] KLİP KESİMİ BAŞARILI -> %s", dest_file.name)
            return DownloadResult(
                url=request.url,
                title=f"{final_title} {clip_tag}",
                mode=mode,
                quality_label=request.selected_label,
                output_dir=request.output_dir,
                output_file=dest_file,
                strategy_used=f"{base_result.strategy_used} + Yerel FFmpeg Klip",
                subtitle_warning=base_result.subtitle_warning,
                output_format=out_fmt,
            )
        finally:
            shutil.rmtree(tmp_dir, ignore_errors=True)

    def _find_ffmpeg_optional(self) -> Path | None:
        if is_valid_engine_binary(self.paths.ffmpeg_path):
            return self.paths.ffmpeg_path
        found = shutil.which("ffmpeg")
        if found and is_valid_engine_binary(Path(found)):
            return Path(found)
        return None

    def _rescue_subtitles_for_file(
        self,
        original_req: DownloadRequest,
        output_file: Path,
        *,
        progress_cb: ProgressCallback | None = None,
        cancel_event: threading.Event | None = None,
        retained_cookie: Path | None = None,
    ) -> tuple[list[str], str]:
        """
        Ana video indirmesinde altyazı HTTP 429 veya istemci kısıtı nedeniyle indirilemediyse,
        videoyu baştan indirmeden yalnızca altyazı için alternatif istemciler, oturum çerezleri
        (Selenium dahil) ve harici yt-dlp.exe ile kurtarma dener; gerekirse FFmpeg ile MP4'e gömer.
        """
        if not original_req.download_subtitles or not original_req.subtitle_langs:
            return ([], "")
        if not output_file.exists():
            return ([], "")

        if progress_cb:
            progress_cb(
                ProgressInfo(
                    percent=100.0,
                    phase="Altyazı kurtarılıyor (alternatif istemci / oturum çerezi)...",
                    stream_label="Altyazı",
                )
            )
        logger.info(
            "[*] Altyazı kurtarma başlatılıyor (hedef diller: %s)...",
            ", ".join(original_req.subtitle_langs),
        )

        # Önce hızlı alternatif istemciler, ardından çerez/Selenium stratejileri
        all_strategies = self._get_strategies(original_req.browser_for_cookies)
        extra_clients = [
            AuthContext(name="Alternatif istemci (android)", player_clients=["android"]),
            AuthContext(name="Alternatif istemci (web_safari)", player_clients=["web_safari"]),
        ]
        # Sadece ilk basit çerezsiz varsayılan stratejiyi atla; çerezli/Selenium olanları kullan
        cookie_strategies = [
            s
            for s in all_strategies
            if ("çerezsiz varsayılan" not in s.name.lower() and "web_safari" not in s.name.lower())
        ]

        tmp_dir = Path(tempfile.mkdtemp(prefix=".meb_sub_", dir=str(output_file.parent)))
        rescued_files: list[tuple[Path, str]] = []
        rescued_langs: list[str] = []

        try:
            for req_lang in original_req.subtitle_langs:
                if cancel_event and cancel_event.is_set():
                    raise DownloadCancelledError("Altyazı kurtarma kullanıcı tarafından iptal edildi.")

                candidates = expand_subtitle_lang_candidates(
                    req_lang, include_auto=original_req.include_auto_subtitles
                )
                found_for_lang: tuple[Path, str] | None = None

                # 1) Alternatif hafif istemciler (android / web_safari)
                for alt_auth in extra_clients:
                    if found_for_lang is not None:
                        break
                    for cand in candidates:
                        found_for_lang = self._attempt_single_subtitle_fetch(
                            original_req, tmp_dir, cand, alt_auth, cancel_event=cancel_event
                        )
                        if found_for_lang is not None:
                            logger.info(
                                "[✓] Altyazı kurtarıldı (%s): %s",
                                alt_auth.name,
                                cand,
                            )
                            break

                # 2) Çerez destekli stratejiler (cookies.txt / tarayıcı / Selenium taze oturum)
                if found_for_lang is None:
                    for strat in cookie_strategies:
                        if found_for_lang is not None:
                            break
                        for force_fresh in (False, True):
                            if found_for_lang is not None:
                                break
                            if cancel_event and cancel_event.is_set():
                                raise DownloadCancelledError("Altyazı kurtarma iptal edildi.")
                            auth: AuthContext | None = None
                            used_cache = False
                            try:
                                auth, used_cache = self._acquire_auth(
                                    strat,
                                    original_req.url,
                                    ignore_ssl_errors=original_req.ignore_ssl_errors,
                                    cancel_event=cancel_event,
                                    force_fresh=force_fresh,
                                )
                                if (
                                    not auth.cookiefile
                                    and not auth.cookiesfrombrowser
                                    and not auth.player_clients
                                    and not _is_selenium_strategy(strat)
                                ):
                                    break
                                for cand in candidates:
                                    found_for_lang = self._attempt_single_subtitle_fetch(
                                        original_req, tmp_dir, cand, auth, cancel_event=cancel_event
                                    )
                                    if found_for_lang is not None:
                                        if (
                                            _is_selenium_strategy(strat)
                                            and auth.cleanup_file
                                            and auth.cleanup_file.exists()
                                        ):
                                            self._store_cached_selenium_cookie(auth.cleanup_file)
                                            auth.cleanup_file = None
                                        logger.info(
                                            "[✓] Altyazı kurtarıldı (%s): %s",
                                            auth.name,
                                            cand,
                                        )
                                        break
                                if found_for_lang is None and used_cache:
                                    self._invalidate_cached_selenium_cookie()
                                    continue
                                break
                            except DownloadCancelledError:
                                raise
                            except Exception as exc:
                                msg_text = strip_ansi(exc)
                                if _is_dpapi_or_browser_cookie_error(msg_text):
                                    self._mark_strategy_disabled(
                                        strat.name, "Windows DPAPI çerez şifrelemesi"
                                    )
                                if used_cache:
                                    self._invalidate_cached_selenium_cookie()
                                    continue
                                break
                            finally:
                                if auth is not None:
                                    auth.cleanup()

                # 3) Harici güncel yt-dlp.exe (--skip-download)
                if found_for_lang is None and self.paths.ytdlp_exe_path.exists():
                    cookiefile = (
                        self._get_cached_selenium_cookie()
                        or retained_cookie
                        or (
                            self.paths.static_cookies_file
                            if self.paths.static_cookies_file.exists()
                            else None
                        )
                    )
                    for cand in candidates:
                        sub_req = replace(
                            original_req,
                            output_dir=tmp_dir,
                            filename_template="rescued.%(ext)s",
                            subtitle_langs=(cand,),
                            embed_subtitles=False,
                        )
                        before = set(tmp_dir.iterdir())
                        cmd = self.build_ytdlp_exe_command(
                            sub_req, "bv*+ba/b", None, cookiefile=cookiefile, subtitles_only=True
                        )
                        rc, _out = self._external_runner(cmd, None, cancel_event)
                        if rc == 0:
                            new_subs = [
                                p
                                for p in tmp_dir.iterdir()
                                if p not in before
                                and p.is_file()
                                and p.suffix.lower() in {".vtt", ".srt", ".ass"}
                                and p.stat().st_size > 0
                            ]
                            if new_subs:
                                found_for_lang = (new_subs[0], cand)
                                logger.info("[✓] Altyazı kurtarıldı (Harici yt-dlp.exe): %s", cand)
                                break

                if found_for_lang is not None:
                    rescued_files.append(found_for_lang)
                    rescued_langs.append(found_for_lang[1])

            if not rescued_files:
                return (
                    [],
                    "Seçilen altyazı indirilemedi (YouTube bu IP için 429 hız sınırı uyguluyor olabilir; "
                    "alternatif istemciler ve oturum çerezleri de denendi). Video altyazısız kaydedildi.",
                )

            if original_req.clip_range is not None:
                ffmpeg_trim_bin = self._find_ffmpeg_optional()
                if ffmpeg_trim_bin is not None:
                    trimmed_rescued: list[tuple[Path, str]] = []
                    for idx, (sub_path, lang) in enumerate(rescued_files):
                        trimmed_sub = tmp_dir / f"trimmed_{idx}_{sub_path.name}"
                        sub_cmd = build_subtitle_trim_command(
                            ffmpeg_trim_bin, sub_path, trimmed_sub, original_req.clip_range
                        )
                        trim_rc, _trim_err = self._clip_trimmer(sub_cmd, cancel_event)
                        if trim_rc == 0 and trimmed_sub.exists() and trimmed_sub.stat().st_size > 0:
                            trimmed_rescued.append((trimmed_sub, lang))
                        else:
                            trimmed_rescued.append((sub_path, lang))
                    rescued_files = trimmed_rescued

            embedded_ok = False
            container_ext = output_file.suffix.lower()
            if (
                original_req.embed_subtitles
                and original_req.effective_output_format.supports_subtitle_embed
                and container_ext in {".mp4", ".mkv"}
            ):
                ffmpeg_bin = self._find_ffmpeg_optional()
                if ffmpeg_bin is not None:
                    tmp_media = output_file.with_name(f"{output_file.stem}.subtmp{container_ext}")
                    embed_cmd = build_subtitle_embed_command(
                        ffmpeg_bin, output_file, rescued_files, tmp_media
                    )
                    rc, err_out = self._clip_trimmer(embed_cmd, cancel_event)
                    if rc == 0 and tmp_media.exists() and tmp_media.stat().st_size > 0:
                        tmp_media.replace(output_file)
                        embedded_ok = True
                        logger.info(
                            "[✓] Kurtarılan altyazı %s içine gömüldü (%s).",
                            container_ext.lstrip(".").upper(),
                            ", ".join(rescued_langs),
                        )
                    else:
                        if tmp_media.exists():
                            with contextlib.suppress(OSError):
                                tmp_media.unlink(missing_ok=True)
                        logger.warning(
                            "[!] Altyazı %s içine gömülemedi (%s); harici dosya olarak kaydediliyor.",
                            container_ext.lstrip(".").upper(),
                            strip_ansi(err_out)[:80] if err_out else f"Kod {rc}",
                        )

            if not embedded_ok:
                for sub_path, lang in rescued_files:
                    target = output_file.parent / f"{output_file.stem}.{lang}{sub_path.suffix}"
                    shutil.copy2(sub_path, target)
                    logger.info("[✓] Altyazı dosyası kaydedildi: %s", target.name)

            missing_langs = [
                req_l
                for req_l in original_req.subtitle_langs
                if not any(
                    r.lower() == req_l.lower() or r.lower().split("-")[0] == req_l.lower().split("-")[0]
                    for r in rescued_langs
                )
            ]
            if missing_langs:
                return (
                    rescued_langs,
                    f"İstenen '{', '.join(missing_langs)}' altyazısı YouTube 429 nedeniyle alınamadı; "
                    f"yerine '{', '.join(rescued_langs)}' altyazısı eklendi.",
                )
            return (rescued_langs, "")
        finally:
            shutil.rmtree(tmp_dir, ignore_errors=True)

    def _attempt_single_subtitle_fetch(
        self,
        original_req: DownloadRequest,
        tmp_dir: Path,
        lang: str,
        auth: AuthContext,
        *,
        cancel_event: threading.Event | None = None,
    ) -> tuple[Path, str] | None:
        sub_req = replace(
            original_req,
            output_dir=tmp_dir,
            filename_template="rescued.%(ext)s",
            subtitle_langs=(lang,),
            embed_subtitles=False,
        )
        before = set(tmp_dir.iterdir())
        try:
            options = self.build_ytdlp_options(
                sub_req,
                "bv*+ba/b",
                None,
                auth,
                subtitles_only=True,
                cancel_event=cancel_event,
            )
            with self._ydl_factory(options) as ydl:
                ydl.extract_info(original_req.url, download=True)
        except DownloadCancelledError:
            raise
        except Exception:
            return None

        new_subs = [
            p
            for p in tmp_dir.iterdir()
            if p not in before
            and p.is_file()
            and p.suffix.lower() in {".vtt", ".srt", ".ass"}
            and p.stat().st_size > 0
        ]
        if new_subs:
            return (new_subs[0], lang)
        return None

    def _download_with_strategies(
        self,
        normalized_req: DownloadRequest,
        mode: DownloadMode,
        bitrate: int | None,
        *,
        progress_cb: ProgressCallback | None = None,
        cancel_event: threading.Event | None = None,
    ) -> DownloadResult:
        url = normalized_req.url
        out_fmt = normalized_req.effective_output_format
        _m, primary_selector, _b = resolve_format_selection(
            mode=normalized_req.mode,
            selected_label=normalized_req.selected_label,
            selected_format=normalized_req.selected_format,
            profile=normalized_req.profile,
            audio_langs=normalized_req.audio_langs,
            multi_audio=normalized_req.multi_audio,
            output_format=out_fmt,
        )
        if cancel_event and cancel_event.is_set():
            raise DownloadCancelledError("İndirme kullanıcı tarafından iptal edildi.")
        if self._require_ffmpeg_precheck:
            self.ensure_ffmpeg_available(normalized_req, primary_selector)

        fallback_selector = build_fallback_format(
            mode,
            normalized_req.selected_label,
            normalized_req.profile,
            audio_langs=normalized_req.audio_langs,
            multi_audio=normalized_req.multi_audio,
            output_format=out_fmt,
        )

        strategies = self._get_strategies(normalized_req.browser_for_cookies)
        selectors_to_try = [primary_selector]
        if fallback_selector != primary_selector:
            selectors_to_try.append(fallback_selector)
        final_video_fallback = (
            "bv*+ba[ext=m4a]/bv*+ba/b" if out_fmt == OutputFormat.MP4 else "bv*+ba/b"
        )
        if mode == DownloadMode.MP4 and final_video_fallback not in selectors_to_try:
            selectors_to_try.append(final_video_fallback)

        last_error: Exception | None = None
        subtitle_warning = ""
        retained_cookie_for_external: Path | None = None

        try:
            for strategy in strategies:
                if cancel_event and cancel_event.is_set():
                    raise DownloadCancelledError("İndirme kullanıcı tarafından iptal edildi.")

                # Selenium stratejisinde: 1) Önbellek (varsa) -> 2) Taze çerez -> 3) Geçici HTTP 403 olursa 1 ek taze deneme
                if _is_selenium_strategy(strategy):
                    max_strategy_passes = 3 if self._get_cached_selenium_cookie() is not None else 2
                else:
                    max_strategy_passes = 1
                force_fresh = False
                pass_index = 0
                strategy_req = normalized_req
                strategy_subtitle_rescue_req: DownloadRequest | None = None

                while pass_index < max_strategy_passes:
                    pass_index += 1
                    auth: AuthContext | None = None
                    used_cache = False
                    should_retry_strategy = False

                    try:
                        auth, used_cache = self._acquire_auth(
                            strategy,
                            url,
                            ignore_ssl_errors=strategy_req.ignore_ssl_errors,
                            cancel_event=cancel_event,
                            force_fresh=force_fresh,
                        )

                        for selector in selectors_to_try:
                            if cancel_event and cancel_event.is_set():
                                raise DownloadCancelledError("İndirme kullanıcı tarafından iptal edildi.")

                            while True:
                                file_holder: list[Path] = []
                                try:
                                    logger.info("[*] Deneniyor: %s (format: %s)", auth.name, selector)
                                    options = self.build_ytdlp_options(
                                        strategy_req,
                                        selector,
                                        bitrate,
                                        auth,
                                        progress_cb=progress_cb,
                                        cancel_event=cancel_event,
                                        final_file_holder=file_holder,
                                    )
                                    with self._ydl_factory(options) as ydl:
                                        info = ydl.extract_info(url, download=True)

                                    if (
                                        _is_selenium_strategy(strategy)
                                        and auth.cleanup_file
                                        and auth.cleanup_file.exists()
                                    ):
                                        self._store_cached_selenium_cookie(auth.cleanup_file)
                                        auth.cleanup_file = None
                                    self._mark_strategy_working(strategy.name)

                                    title = str((info or {}).get("title") or url)
                                    output_file = self._resolve_final_output_file(info, file_holder)
                                    logger.info("[✓] BAŞARILI (%s) -> %s", auth.name, strategy_req.output_dir)

                                    # Video indirildikten sonra altyazı kurtarma gerekiyorsa çalıştır
                                    if (
                                        strategy_subtitle_rescue_req is not None
                                        and output_file is not None
                                        and output_file.exists()
                                    ):
                                        rescued, rescue_warn = self._rescue_subtitles_for_file(
                                            strategy_subtitle_rescue_req,
                                            output_file,
                                            progress_cb=progress_cb,
                                            cancel_event=cancel_event,
                                            retained_cookie=retained_cookie_for_external,
                                        )
                                        subtitle_warning = rescue_warn
                                        if rescued and not rescue_warn:
                                            logger.info(
                                                "[✓] Altyazı başarıyla eklendi: %s",
                                                ", ".join(rescued),
                                            )
                                    elif (
                                        strategy_req.download_subtitles
                                        and isinstance(info, dict)
                                        and info.get("requested_subtitles")
                                    ):
                                        sub_codes = ", ".join(
                                            str(k) for k in info["requested_subtitles"]
                                        )
                                        if strategy_req.embed_subtitles and out_fmt.supports_subtitle_embed:
                                            logger.info(
                                                "[✓] Altyazı (%s) indirildi ve %s içine gömüldü.",
                                                sub_codes,
                                                out_fmt.value.upper(),
                                            )
                                        else:
                                            logger.info(
                                                "[✓] Altyazı (%s) dosya olarak kaydedildi.",
                                                sub_codes,
                                            )

                                    return DownloadResult(
                                        url=url,
                                        title=title,
                                        mode=mode,
                                        quality_label=strategy_req.selected_label,
                                        output_dir=strategy_req.output_dir,
                                        output_file=output_file,
                                        strategy_used=auth.name,
                                        subtitle_warning=subtitle_warning,
                                        output_format=out_fmt,
                                    )
                                except DownloadCancelledError:
                                    raise
                                except Exception as exc:
                                    classified = classify_ytdlp_error(exc)
                                    if isinstance(classified, (DiskWriteError, FfmpegRequiredError)):
                                        raise classified from exc
                                    if isinstance(classified, SubtitleDownloadError) and strategy_req.download_subtitles:
                                        strategy_subtitle_rescue_req = strategy_req
                                        subtitle_warning = (
                                            "Seçilen altyazı indirilemedi (mevcut değil veya YouTube 429 hız sınırı). "
                                            "Video altyazısız olarak indirildi."
                                        )
                                        logger.warning(
                                            "[!] Altyazı ilk denemede alınamadı (%s). "
                                            "Video indirildikten sonra alternatif yöntemle altyazı kurtarma denenecek...",
                                            _first_line(classified, 95),
                                        )
                                        strategy_req = _disable_subtitles(strategy_req)
                                        continue

                                    last_error = classified
                                    msg_text = strip_ansi(classified)
                                    if _is_dpapi_or_browser_cookie_error(msg_text):
                                        self._mark_strategy_disabled(
                                            strategy.name, "Windows DPAPI çerez şifrelemesi"
                                        )

                                    if isinstance(classified, FormatNotFoundError):
                                        logger.warning(
                                            "[!] Format bulunamadı (%s), bir sonraki yedek format deneniyor...",
                                            selector,
                                        )
                                        break

                                    short = _first_line(msg_text, 90)
                                    logger.warning("[!] Başarısız (%s): %s", auth.name, short)

                                    if (
                                        _is_selenium_strategy(strategy)
                                        and pass_index < max_strategy_passes
                                        and (used_cache or _is_transient_http_403(msg_text))
                                    ):
                                        self._invalidate_cached_selenium_cookie()
                                        force_fresh = True
                                        should_retry_strategy = True
                                        logger.info(
                                            "[*] Geçici YouTube engeli/403 tespit edildi; taze oturum çereziyle tekrar deneniyor..."
                                        )
                                        _wait_cancellable(self._retry_delay_seconds, cancel_event)
                                    break

                            if last_error is not None and not isinstance(last_error, FormatNotFoundError):
                                break
                    except DownloadCancelledError:
                        raise
                    except (DiskWriteError, FfmpegRequiredError):
                        raise
                    except Exception as exc:
                        last_error = classify_ytdlp_error(exc)
                        msg_text = strip_ansi(exc)
                        if _is_dpapi_or_browser_cookie_error(msg_text):
                            self._mark_strategy_disabled(strategy.name, "Windows DPAPI çerez şifrelemesi")
                        logger.warning("[!] Strateji hatası (%s): %s", strategy.name, msg_text[:90])
                    finally:
                        if auth is not None:
                            # Harici yt-dlp.exe yedek motoru da aynı Selenium çerezinden yararlanabilsin
                            if (
                                _is_selenium_strategy(strategy)
                                and auth.cleanup_file
                                and auth.cleanup_file.exists()
                                and not should_retry_strategy
                            ):
                                if retained_cookie_for_external and retained_cookie_for_external != auth.cleanup_file:
                                    with contextlib.suppress(OSError):
                                        retained_cookie_for_external.unlink(missing_ok=True)
                                retained_cookie_for_external = auth.cleanup_file
                                auth.cleanup_file = None
                            auth.cleanup()

                    if not should_retry_strategy:
                        break

            # Son çare: İndirilmiş güncel harici yt-dlp.exe varsa devreye al (altyazı tercihini koru)
            external_result = self._try_external_ytdlp_fallback(
                normalized_req,
                fallback_selector,
                bitrate,
                progress_cb=progress_cb,
                cancel_event=cancel_event,
                subtitle_warning="",
                extra_cookiefile=retained_cookie_for_external,
            )
            if external_result is not None:
                return external_result

            detail = _first_line(last_error, 140) if last_error else "Bilinmeyen indirme hatası"
            raise MebYtdError(detail)
        finally:
            cached_now = self._get_cached_selenium_cookie()
            if (
                retained_cookie_for_external
                and retained_cookie_for_external != cached_now
                and retained_cookie_for_external.exists()
            ):
                with contextlib.suppress(OSError):
                    retained_cookie_for_external.unlink(missing_ok=True)

    @staticmethod
    def _resolve_final_output_file(
        info: Any,
        file_holder: list[Path],
    ) -> Path | None:
        if isinstance(info, dict):
            req_downloads = info.get("requested_downloads")
            if isinstance(req_downloads, list):
                for entry in reversed(req_downloads):
                    if isinstance(entry, dict) and entry.get("filepath"):
                        return Path(str(entry["filepath"]))
            if info.get("filepath"):
                return Path(str(info["filepath"]))
        return file_holder[-1] if file_holder else None

    def download(
        self,
        request: DownloadRequest,
        *,
        progress_cb: ProgressCallback | None = None,
        cancel_event: threading.Event | None = None,
    ) -> DownloadResult:
        """Seçilen kalite/profili koruyarak akıllı fallback, oturum önbelleği, 403 kurtarma ve klip kesmeyle indirir."""
        url = validate_youtube_url(request.url)
        try:
            request.output_dir.mkdir(parents=True, exist_ok=True)
        except OSError as exc:
            raise DiskWriteError(f"Kayıt klasörü oluşturulamadı ({request.output_dir}): {exc}") from exc

        out_fmt = request.effective_output_format
        mode, _primary_selector, bitrate = resolve_format_selection(
            mode=request.mode,
            selected_label=request.selected_label,
            selected_format=request.selected_format,
            profile=request.profile,
            audio_langs=request.audio_langs,
            multi_audio=request.multi_audio,
            output_format=out_fmt,
        )
        normalized_req = replace(request, url=url, mode=mode, output_format=out_fmt)

        audio_code = format_audio_lang_code(
            normalized_req.audio_langs,
            multi_audio=normalized_req.multi_audio and out_fmt.supports_multi_audio,
        )
        audio_log = (
            f" | Ses: {audio_code}{' (Çoklu)' if (normalized_req.multi_audio and len(normalized_req.audio_langs) >= 2 and out_fmt.supports_multi_audio) else ''}"
            if audio_code
            else ""
        )
        logger.info(
            "[*] İndirme başlatılıyor: %s | Format: %s | Profil: %s | Kalite: %s%s",
            url,
            out_fmt.value.upper(),
            "Akıllı Tahta H.264"
            if (request.profile == VideoProfile.SMARTBOARD_H264 and out_fmt.supports_smartboard_h264)
            else ("Kayıpsız Remux" if out_fmt == OutputFormat.MKV else "Standart"),
            request.selected_label,
            audio_log,
        )

        if normalized_req.clip_range is not None:
            # MEB SSL Uyumluluk Modunda harici FFmpeg uzak HTTPS akışında MEB sertifikasını aşamaz;
            # bu yüzden doğrudan güvenilir indirme + yerel FFmpeg kesme hattını kullanırız.
            if normalized_req.ignore_ssl_errors:
                logger.info(
                    "[*] Klip kesme güvenli modda çalıştırılıyor (video indirilip yerel FFmpeg ile kesilecek)..."
                )
                return self._download_and_trim_locally(
                    normalized_req,
                    mode,
                    bitrate,
                    progress_cb=progress_cb,
                    cancel_event=cancel_event,
                )

            try:
                return self._download_with_strategies(
                    normalized_req,
                    mode,
                    bitrate,
                    progress_cb=progress_cb,
                    cancel_event=cancel_event,
                )
            except (DownloadCancelledError, DiskWriteError, FfmpegRequiredError):
                raise
            except Exception as exc:
                short = _first_line(exc, 95)
                logger.warning(
                    "[!] Doğrudan akıştan klip kesme başarısız (%s). Güvenli yerel FFmpeg kesimine geçiliyor...",
                    short,
                )
                return self._download_and_trim_locally(
                    normalized_req,
                    mode,
                    bitrate,
                    progress_cb=progress_cb,
                    cancel_event=cancel_event,
                )

        return self._download_with_strategies(
            normalized_req,
            mode,
            bitrate,
            progress_cb=progress_cb,
            cancel_event=cancel_event,
        )
