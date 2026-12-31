"""Yardımcı motor (ChromeDriver, Deno, FFmpeg, FFprobe, yt-dlp.exe) yöneticisi."""

from __future__ import annotations

import contextlib
import logging
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import zipfile
from collections.abc import Callable
from email.utils import parsedate_to_datetime
from pathlib import Path
from urllib.parse import urlparse

from meb_ytd.config import (
    CHROME_DRIVER_ZIP_TEMPLATE,
    CHROME_VERSION_API_URL,
    DENO_RELEASES_LATEST_URL,
    DENO_WINDOWS_ZIP_URL,
    FFMPEG_LEGACY_WINDOWS_VERSION,
    FFMPEG_LEGACY_WINDOWS_ZIP_URL,
    FFMPEG_WINDOWS_ZIP_URL,
    REQUIRED_ENGINES,
    YTDLP_RELEASES_LATEST_URL,
    YTDLP_SHA256SUMS_URL,
    YTDLP_WINDOWS_EXE_URL,
    AppPaths,
    is_valid_engine_binary,
)
from meb_ytd.domain.exceptions import DownloadCancelledError, EngineInstallError, NetworkError
from meb_ytd.domain.models import EngineStatus
from meb_ytd.infra.http_client import HttpClient
from meb_ytd.infra.os_utils import (
    atomic_replace_file,
    clear_ffmpeg_probe_cache,
    enable_windows_silent_error_mode,
    get_installed_chrome_major_version,
    get_windows_build_number,
    is_legacy_windows_for_ffmpeg,
    probe_ffmpeg_binary,
)

logger = logging.getLogger("meb_ytd.engines")

StatusCallback = Callable[[str], None]
PercentCallback = Callable[[float], None]
VersionRunner = Callable[[list[str]], str]
BinaryVerifier = Callable[[Path], tuple[bool, str]]

_FFMPEG_BINARIES = frozenset({"ffmpeg.exe", "ffprobe.exe"})
_SHA256_LINE_RE = re.compile(r"^([0-9a-fA-F]{64})\s+\*?(.+?)\s*$")
_CHROMEDRIVER_VER_RE = re.compile(r"ChromeDriver\s+(\d+(?:\.\d+)+)", re.IGNORECASE)
_DENO_VER_RE = re.compile(r"deno\s+v?(\d+(?:\.\d+)+)", re.IGNORECASE)
_FFMPEG_DATE_RE = re.compile(r"-(\d{4})(\d{2})(\d{2})\b")
_FFMPEG_ISO_DATE_RE = re.compile(r"\b(20\d{2})-(\d{2})-(\d{2})\b")
_FFMPEG_RELEASE_RE = re.compile(
    r"(?:ffmpeg|ffprobe)\s+version\s+n?(\d+\.\d+(?:\.\d+)?)\b", re.IGNORECASE
)
_FFMPEG_SEMVER_RE = re.compile(r"(?:ffmpeg|ffprobe)\s+version\s+([^\s]+)", re.IGNORECASE)
_YTDLP_VER_RE = re.compile(r"(\d{4}\.\d{2}\.\d{2}(?:\.\d+)?)")


def parse_sha256_sums(sums_text: str, filename: str) -> str | None:
    """SHA2-256SUMS metninden belirtilen dosya adına ait 64 haneli SHA-256 özetini çıkarır."""
    target_name = filename.strip().lower()
    for line in (sums_text or "").splitlines():
        match = _SHA256_LINE_RE.match(line.strip())
        if not match:
            continue
        digest, name = match.group(1), match.group(2).strip()
        if Path(name).name.lower() == target_name:
            return digest.lower()
    return None


def parse_local_engine_version(engine_name: str, output: str) -> str:
    """Yardımcı motorun `--version`/`-version` çıktısından temiz sürüm kodunu çıkarır."""
    text = (output or "").strip()
    if not text:
        return ""
    first_line = text.splitlines()[0].strip()
    lower = engine_name.lower()

    if lower == "chromedriver.exe":
        m = _CHROMEDRIVER_VER_RE.search(first_line)
        return m.group(1) if m else first_line[:32]
    if lower == "deno.exe":
        m = _DENO_VER_RE.search(first_line)
        return m.group(1) if m else first_line[:32]
    if lower in _FFMPEG_BINARIES:
        dm = _FFMPEG_DATE_RE.search(first_line)
        if dm:
            return f"{dm.group(1)}-{dm.group(2)}-{dm.group(3)}"
        im = _FFMPEG_ISO_DATE_RE.search(first_line)
        if im:
            return f"{im.group(1)}-{im.group(2)}-{im.group(3)}"
        rm = _FFMPEG_RELEASE_RE.search(first_line)
        if rm:
            return rm.group(1)
        sm = _FFMPEG_SEMVER_RE.search(first_line)
        return sm.group(1)[:24] if sm else first_line[:24]
    if lower == "yt-dlp.exe":
        ym = _YTDLP_VER_RE.search(first_line)
        return ym.group(1) if ym else first_line[:32]
    return first_line[:32]


def parse_github_release_tag_from_url(final_url: str) -> str:
    """GitHub releases/latest yönlendirme URL'sinden sürüm etiketini ('v2.9.10' -> '2.9.10') çıkarır."""
    parsed = urlparse((final_url or "").strip())
    parts = [p for p in parsed.path.split("/") if p]
    if "tag" in parts:
        idx = parts.index("tag")
        if idx + 1 < len(parts):
            tag = parts[idx + 1].strip()
            return tag[1:] if tag.lower().startswith("v") and len(tag) > 1 and tag[1].isdigit() else tag
    return ""


def parse_http_last_modified_date(header_val: str) -> str:
    """HTTP Last-Modified başlığını 'YYYY-MM-DD' biçimine dönüştürür."""
    raw = (header_val or "").strip()
    if not raw:
        return ""
    try:
        dt = parsedate_to_datetime(raw)
        return dt.strftime("%Y-%m-%d")
    except Exception:
        return ""


def _version_sort_tuple(version: str) -> tuple[int, ...]:
    nums = [int(n) for n in re.findall(r"\d+", version or "")]
    return tuple(nums)


def is_version_newer(installed: str, latest: str) -> bool:
    """İnternetteki sürümün kurulu sürümden kesin olarak daha yeni olup olmadığını döndürür."""
    inst_t = _version_sort_tuple(installed)
    latest_t = _version_sort_tuple(latest)
    if not inst_t or not latest_t:
        return False
    max_len = max(len(inst_t), len(latest_t))
    inst_pad = inst_t + (0,) * (max_len - len(inst_t))
    latest_pad = latest_t + (0,) * (max_len - len(latest_t))
    return latest_pad > inst_pad


def get_embedded_ytdlp_version() -> str:
    """Gömülü Python yt_dlp kütüphanesinin sürüm numarasını döndürür."""
    try:
        import yt_dlp

        return str(getattr(yt_dlp.version, "__version__", "Bilinmiyor"))
    except Exception:
        return "Kurulu değil"


def _default_version_runner(cmd: list[str]) -> str:
    enable_windows_silent_error_mode()
    creationflags = 0x08000000 if sys.platform == "win32" else 0
    proc = subprocess.run(
        cmd,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=6,
        creationflags=creationflags,
        check=False,
    )
    if proc.returncode != 0:
        return ""
    return (proc.stdout or proc.stderr or "").strip()


class EngineManager:
    """Yardımcı ikilileri düşük bellekli akış (streaming) yöntemiyle indirir ve günceller."""

    def __init__(
        self,
        paths: AppPaths,
        http_client: HttpClient,
        version_runner: VersionRunner | None = None,
        *,
        binary_verifier: BinaryVerifier | None = None,
        windows_build_provider: Callable[[], int | None] | None = None,
    ) -> None:
        self.paths = paths
        self.http_client = http_client
        self._version_runner = version_runner or _default_version_runner
        self._binary_verifier: BinaryVerifier = binary_verifier or probe_ffmpeg_binary
        self._windows_build_provider = windows_build_provider or get_windows_build_number
        self._force_legacy_ffmpeg = False

    def should_use_legacy_ffmpeg(self) -> bool:
        """Eski Windows 10 (1607 LTSB / < 15063) veya çalışma hatası nedeniyle uyumlu FFmpeg gerekip gerekmediğini döner."""
        return self._force_legacy_ffmpeg or is_legacy_windows_for_ffmpeg(
            self._windows_build_provider()
        )

    def _verify_placed_ffmpeg(self, placed: list[Path]) -> tuple[bool, str]:
        for path in placed:
            if path.name.lower() not in _FFMPEG_BINARIES:
                continue
            ok_bin, reason = self._binary_verifier(path)
            if not ok_bin:
                return (False, f"{path.name}: {reason}")
        return (True, "ok")

    def list_statuses(self) -> list[EngineStatus]:
        statuses: list[EngineStatus] = []
        for name in REQUIRED_ENGINES:
            target = self.paths.bin_dir / name
            exists = is_valid_engine_binary(target)
            size = target.stat().st_size if exists else 0
            statuses.append(EngineStatus(name=name, path=target, exists=exists, size_bytes=size))
        return statuses

    def detect_installed_version(self, name: str) -> str:
        """Kurulu motor ikilisini çalıştırıp sürüm kodunu okur."""
        target = self.paths.bin_dir / name
        if not is_valid_engine_binary(target):
            return ""
        flag = "-version" if name.lower() in _FFMPEG_BINARIES else "--version"
        try:
            raw = self._version_runner([str(target), flag])
            return parse_local_engine_version(name, raw)
        except Exception:
            return ""

    def _resolve_target_chromedriver_version(
        self, chrome_major_override: str | None = None
    ) -> str:
        data = self.http_client.fetch_json(CHROME_VERSION_API_URL, timeout=15)
        versions = [v.get("version") for v in data.get("versions", []) if v.get("version")]
        if not versions:
            return ""
        major = chrome_major_override or get_installed_chrome_major_version()
        if major:
            matching = [v for v in versions if v.startswith(f"{major}.")]
            return str(matching[0] if matching else versions[0])
        return str(versions[0])

    def fetch_latest_versions(
        self, chrome_major_override: str | None = None
    ) -> dict[str, str]:
        """GitHub API limitine takılmadan 5 motorun çevrimiçi güncel sürümlerini sorgular."""
        latest: dict[str, str] = {}

        # 1) ChromeDriver (kurulu Chrome ana sürümüyle uyumlu en yeni)
        try:
            cd_ver = self._resolve_target_chromedriver_version(chrome_major_override)
            if cd_ver:
                latest["chromedriver.exe"] = cd_ver
        except Exception as exc:
            logger.debug("ChromeDriver güncel sürümü sorgulanamadı: %s", exc)

        # 2) Deno (GitHub releases/latest redirect)
        resolve_redirect = getattr(self.http_client, "resolve_redirect_url", None)
        if callable(resolve_redirect):
            try:
                deno_tag = parse_github_release_tag_from_url(
                    str(resolve_redirect(DENO_RELEASES_LATEST_URL, timeout=12))
                )
                if deno_tag:
                    latest["deno.exe"] = deno_tag
            except Exception as exc:
                logger.debug("Deno güncel sürümü sorgulanamadı: %s", exc)

            # 3) yt-dlp.exe (GitHub releases/latest redirect)
            try:
                ytdlp_tag = parse_github_release_tag_from_url(
                    str(resolve_redirect(YTDLP_RELEASES_LATEST_URL, timeout=12))
                )
                if ytdlp_tag:
                    latest["yt-dlp.exe"] = ytdlp_tag
            except Exception as exc:
                logger.debug("yt-dlp.exe güncel sürümü sorgulanamadı: %s", exc)

        # 4) FFmpeg & FFprobe (Eski Windows 10 uyumluluk modunda sabit 7.1.1, diğerlerinde BtbN latest)
        if self.should_use_legacy_ffmpeg():
            latest["ffmpeg.exe"] = FFMPEG_LEGACY_WINDOWS_VERSION
            latest["ffprobe.exe"] = FFMPEG_LEGACY_WINDOWS_VERSION
        else:
            head_headers = getattr(self.http_client, "head_headers", None)
            if callable(head_headers):
                try:
                    headers = head_headers(FFMPEG_WINDOWS_ZIP_URL, timeout=12)
                    if isinstance(headers, dict):
                        ff_date = parse_http_last_modified_date(
                            str(headers.get("last-modified") or "")
                        )
                        if ff_date:
                            latest["ffmpeg.exe"] = ff_date
                            latest["ffprobe.exe"] = ff_date
                except Exception as exc:
                    logger.debug("FFmpeg güncel sürüm tarihi sorgulanamadı: %s", exc)

        return latest

    def check_all_versions(
        self,
        *,
        include_online: bool = True,
        chrome_major_override: str | None = None,
    ) -> list[EngineStatus]:
        """Tüm motorların yerel sürümünü ve (istenirse) internetteki güncel sürümünü döndürür."""
        online = (
            self.fetch_latest_versions(chrome_major_override=chrome_major_override)
            if include_online
            else {}
        )
        statuses: list[EngineStatus] = []
        for name in REQUIRED_ENGINES:
            target = self.paths.bin_dir / name
            exists = is_valid_engine_binary(target)
            size = target.stat().st_size if exists else 0
            runnable = exists
            error_detail = ""
            if exists and name.lower() in _FFMPEG_BINARIES:
                ok_bin, detail = self._binary_verifier(target)
                runnable = ok_bin
                if not ok_bin:
                    error_detail = detail
            installed_ver = self.detect_installed_version(name) if (exists and runnable) else ""
            latest_ver = online.get(name, "")
            has_update = (
                exists
                and runnable
                and bool(installed_ver)
                and bool(latest_ver)
                and is_version_newer(installed_ver, latest_ver)
            )
            statuses.append(
                EngineStatus(
                    name=name,
                    path=target,
                    exists=exists,
                    size_bytes=size,
                    installed_version=installed_ver,
                    latest_version=latest_ver,
                    update_available=has_update,
                    runnable=runnable,
                    error_detail=error_detail,
                )
            )
        return statuses

    def update_outdated_engines(
        self,
        statuses: list[EngineStatus] | None = None,
        *,
        progress_cb: PercentCallback | None = None,
        status_cb: StatusCallback | None = None,
        cancel_event: threading.Event | None = None,
    ) -> dict[str, bool]:
        """Eksik, çalışmayan veya kurulu sürümünden daha yenisi bulunan tüm motorları sırayla günceller."""
        current = statuses if statuses is not None else self.check_all_versions(include_online=True)
        to_update = {
            st.name for st in current if (not st.exists) or (not st.runnable) or st.update_available
        }
        results: dict[str, bool] = {}
        if not to_update:
            return results

        logger.info("[*] Güncellenecek motorlar: %s", ", ".join(sorted(to_update)))

        if "chromedriver.exe" in to_update:
            try:
                self.update_chromedriver(
                    progress_cb=progress_cb, status_cb=status_cb, cancel_event=cancel_event
                )
                results["chromedriver.exe"] = True
            except DownloadCancelledError:
                raise
            except Exception as exc:
                logger.warning("[!] ChromeDriver güncellenemedi: %s", exc)
                results["chromedriver.exe"] = False

        if "deno.exe" in to_update:
            try:
                self.update_deno(
                    progress_cb=progress_cb, status_cb=status_cb, cancel_event=cancel_event
                )
                results["deno.exe"] = True
            except DownloadCancelledError:
                raise
            except Exception as exc:
                logger.warning("[!] Deno güncellenemedi: %s", exc)
                results["deno.exe"] = False

        ffmpeg_needed = tuple(n for n in ("ffmpeg.exe", "ffprobe.exe") if n in to_update)
        if ffmpeg_needed:
            try:
                self.update_ffmpeg(
                    ffmpeg_needed,
                    progress_cb=progress_cb,
                    status_cb=status_cb,
                    cancel_event=cancel_event,
                )
                for n in ffmpeg_needed:
                    results[n] = True
            except DownloadCancelledError:
                raise
            except Exception as exc:
                logger.warning("[!] FFmpeg güncellenemedi: %s", exc)
                for n in ffmpeg_needed:
                    results[n] = False

        if "yt-dlp.exe" in to_update:
            try:
                self.update_ytdlp_binary(
                    progress_cb=progress_cb, status_cb=status_cb, cancel_event=cancel_event
                )
                results["yt-dlp.exe"] = True
            except DownloadCancelledError:
                raise
            except Exception as exc:
                logger.warning("[!] yt-dlp.exe güncellenemedi: %s", exc)
                results["yt-dlp.exe"] = False

        return results

    def get_missing_required(self, *, check_runnable: bool = True) -> list[str]:
        missing: list[str] = []
        for name in REQUIRED_ENGINES:
            target = self.paths.bin_dir / name
            if not is_valid_engine_binary(target):
                missing.append(name)
            elif check_runnable and name.lower() in _FFMPEG_BINARIES:
                ok_bin, _reason = self._binary_verifier(target)
                if not ok_bin:
                    missing.append(name)
        return missing

    def download_and_extract_zip(
        self,
        zip_url: str,
        target_files: dict[str, str],
        status_prefix: str,
        *,
        timeout: int = 120,
        progress_cb: PercentCallback | None = None,
        status_cb: StatusCallback | None = None,
        cancel_event: threading.Event | None = None,
    ) -> list[Path]:
        """
        ZIP arşivini RAM'de biriktirmeden geçici disk dosyasına indirir, istenen
        ikilileri chunk bazlı kopyalayarak atomik biçimde hedef dizine taşır.
        """
        self.paths.bin_dir.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(prefix="meb_ytd_zip_") as tmp_dir_str:
            tmp_dir = Path(tmp_dir_str)
            zip_path = tmp_dir / "archive.zip"

            def _on_progress(percent: float, _downloaded: int, _total: int) -> None:
                if progress_cb:
                    progress_cb(percent)
                if status_cb:
                    status_cb(f"{status_prefix}: %{percent:.1f}")

            self.http_client.download_to_file(
                zip_url,
                zip_path,
                timeout=timeout,
                progress_cb=_on_progress,
                cancel_event=cancel_event,
            )

            if status_cb:
                status_cb(f"{status_prefix}: arşiv açılıyor...")

            staged: list[tuple[Path, Path]] = []
            found: set[str] = set()

            try:
                with zipfile.ZipFile(zip_path, "r") as zf:
                    names = zf.namelist()
                    for output_name, suffix_hint in target_files.items():
                        if cancel_event and cancel_event.is_set():
                            raise DownloadCancelledError("Arşiv çıkarma iptal edildi.")

                        match = next(
                            (n for n in names if n.replace("\\", "/").endswith(suffix_hint)),
                            None,
                        )
                        if not match:
                            match = next(
                                (
                                    n
                                    for n in names
                                    if n.replace("\\", "/").endswith(f"/{output_name}")
                                    or n == output_name
                                ),
                                None,
                            )
                        if not match:
                            continue

                        target_path = self.paths.bin_dir / output_name
                        tmp_extract = target_path.with_suffix(target_path.suffix + ".tmp")
                        staged.append((tmp_extract, target_path))
                        with zf.open(match) as src, tmp_extract.open("wb") as dst:
                            shutil.copyfileobj(src, dst, length=256 * 1024)

                        if tmp_extract.stat().st_size <= 0:
                            raise EngineInstallError(
                                f"Arşivden çıkarılan '{output_name}' dosyası boş veya bozuk."
                            )
                        found.add(output_name)

                missing = set(target_files.keys()) - found
                if missing:
                    raise EngineInstallError(
                        f"İndirilen arşiv içinde bulunamadı: {', '.join(sorted(missing))}"
                    )

                placed: list[Path] = []
                for tmp_extract, target_path in staged:
                    atomic_replace_file(tmp_extract, target_path)
                    placed.append(target_path)
                return placed
            except DownloadCancelledError:
                self._cleanup_staged(staged)
                raise
            except EngineInstallError:
                self._cleanup_staged(staged)
                raise
            except Exception as exc:
                self._cleanup_staged(staged)
                raise EngineInstallError(f"Arşiv işleme hatası: {exc}") from exc

    def update_chromedriver(
        self,
        *,
        progress_cb: PercentCallback | None = None,
        status_cb: StatusCallback | None = None,
        cancel_event: threading.Event | None = None,
        chrome_major_override: str | None = None,
    ) -> str:
        """Kurulu Chrome sürümüne uygun ChromeDriver sürümünü bulup indirir."""
        logger.info("[*] ChromeDriver güncellemesi başlatılıyor...")
        if status_cb:
            status_cb("Uygun ChromeDriver sürümü sorgulanıyor...")

        data = self.http_client.fetch_json(CHROME_VERSION_API_URL, timeout=20)
        versions = [v.get("version") for v in data.get("versions", []) if v.get("version")]
        if not versions:
            raise EngineInstallError("ChromeDriver sürüm listesi boş döndü.")

        major = chrome_major_override or get_installed_chrome_major_version()
        if major:
            matching = [v for v in versions if v.startswith(f"{major}.")]
            target_version = matching[0] if matching else versions[0]
            logger.info("[*] Tespit edilen Chrome ana sürümü: %s -> Hedef: %s", major, target_version)
        else:
            target_version = versions[0]
            logger.info("[*] Chrome sürümü okunamadı, en güncel sürüm seçildi: %s", target_version)

        zip_url = CHROME_DRIVER_ZIP_TEMPLATE.format(version=target_version)
        self.download_and_extract_zip(
            zip_url,
            {"chromedriver.exe": "chromedriver.exe"},
            f"ChromeDriver {target_version} indiriliyor",
            timeout=60,
            progress_cb=progress_cb,
            status_cb=status_cb,
            cancel_event=cancel_event,
        )
        if progress_cb:
            progress_cb(100.0)
        logger.info("[✓] ChromeDriver %s kaydedildi: %s", target_version, self.paths.chromedriver_path)
        return target_version

    def update_deno(
        self,
        *,
        progress_cb: PercentCallback | None = None,
        status_cb: StatusCallback | None = None,
        cancel_event: threading.Event | None = None,
    ) -> Path:
        logger.info("[*] Deno indiriliyor...")
        self.download_and_extract_zip(
            DENO_WINDOWS_ZIP_URL,
            {"deno.exe": "deno.exe"},
            "Deno indiriliyor",
            timeout=90,
            progress_cb=progress_cb,
            status_cb=status_cb,
            cancel_event=cancel_event,
        )
        self.paths.inject_bin_into_path()
        logger.info("[✓] deno.exe hazır.")
        return self.paths.deno_path

    def update_ffmpeg(
        self,
        needed_names: tuple[str, ...] = ("ffmpeg.exe", "ffprobe.exe"),
        *,
        progress_cb: PercentCallback | None = None,
        status_cb: StatusCallback | None = None,
        cancel_event: threading.Event | None = None,
        force_legacy: bool = False,
    ) -> list[Path]:
        use_legacy = force_legacy or self.should_use_legacy_ffmpeg()
        targets = {name: f"bin/{name}" for name in needed_names}

        if use_legacy:
            logger.info(
                "[*] Eski Windows uyumlu FFmpeg %s indiriliyor...",
                FFMPEG_LEGACY_WINDOWS_VERSION,
            )
            placed = self.download_and_extract_zip(
                FFMPEG_LEGACY_WINDOWS_ZIP_URL,
                targets,
                f"FFmpeg {FFMPEG_LEGACY_WINDOWS_VERSION} (uyumlu sürüm) indiriliyor",
                timeout=240,
                progress_cb=progress_cb,
                status_cb=status_cb,
                cancel_event=cancel_event,
            )
            clear_ffmpeg_probe_cache()
            ok_legacy, legacy_reason = self._verify_placed_ffmpeg(placed)
            if not ok_legacy:
                raise EngineInstallError(
                    f"Uyumlu FFmpeg {FFMPEG_LEGACY_WINDOWS_VERSION} çalıştırılamadı ({legacy_reason})."
                )
            self._force_legacy_ffmpeg = True
            self.paths.inject_bin_into_path()
            logger.info("[✓] FFmpeg %s (uyumlu sürüm) bileşenleri hazır.", FFMPEG_LEGACY_WINDOWS_VERSION)
            return placed

        logger.info("[*] FFmpeg / FFprobe indiriliyor...")
        placed = self.download_and_extract_zip(
            FFMPEG_WINDOWS_ZIP_URL,
            targets,
            "FFmpeg indiriliyor",
            timeout=240,
            progress_cb=progress_cb,
            status_cb=status_cb,
            cancel_event=cancel_event,
        )
        clear_ffmpeg_probe_cache()
        ok_latest, latest_reason = self._verify_placed_ffmpeg(placed)
        if ok_latest:
            self.paths.inject_bin_into_path()
            logger.info("[✓] FFmpeg bileşenleri hazır.")
            return placed

        logger.warning(
            "[!] İndirilen güncel FFmpeg bu sistemde çalıştırılamadı (%s). "
            "Uyumlu FFmpeg %s sürümüne geçiliyor...",
            latest_reason,
            FFMPEG_LEGACY_WINDOWS_VERSION,
        )
        self._force_legacy_ffmpeg = True
        if status_cb:
            status_cb(
                f"Güncel FFmpeg uyumsuz ({latest_reason}); uyumlu FFmpeg {FFMPEG_LEGACY_WINDOWS_VERSION} indiriliyor..."
            )
        legacy_placed = self.download_and_extract_zip(
            FFMPEG_LEGACY_WINDOWS_ZIP_URL,
            targets,
            f"FFmpeg {FFMPEG_LEGACY_WINDOWS_VERSION} (uyumlu sürüm) indiriliyor",
            timeout=240,
            progress_cb=progress_cb,
            status_cb=status_cb,
            cancel_event=cancel_event,
        )
        clear_ffmpeg_probe_cache()
        ok_legacy, legacy_reason = self._verify_placed_ffmpeg(legacy_placed)
        if not ok_legacy:
            raise EngineInstallError(
                f"FFmpeg çalıştırılamadı. Güncel sürüm hatası: {latest_reason} | "
                f"Uyumlu {FFMPEG_LEGACY_WINDOWS_VERSION} hatası: {legacy_reason}"
            )
        self.paths.inject_bin_into_path()
        logger.info("[✓] FFmpeg %s (uyumlu sürüm) bileşenleri hazır.", FFMPEG_LEGACY_WINDOWS_VERSION)
        return legacy_placed

    def _fetch_expected_sha256(self, sums_url: str, filename: str) -> str | None:
        fetch_text = getattr(self.http_client, "fetch_text", None)
        if not callable(fetch_text):
            return None
        try:
            content = fetch_text(sums_url, timeout=15)
            digest = parse_sha256_sums(str(content), filename)
            if digest:
                logger.info("[*] %s için SHA-256 özeti alındı (%s...).", filename, digest[:12])
            return digest
        except Exception as exc:
            logger.warning("[!] %s için SHA-256 özet dosyası alınamadı: %s", filename, exc)
            return None

    def update_ytdlp_binary(
        self,
        *,
        progress_cb: PercentCallback | None = None,
        status_cb: StatusCallback | None = None,
        cancel_event: threading.Event | None = None,
        allow_unverified: bool = False,
    ) -> Path:
        """Harici yt-dlp.exe ikilisini en son GitHub sürümüne günceller ve SHA-256 ile doğrular."""
        if cancel_event and cancel_event.is_set():
            raise DownloadCancelledError("İndirme kullanıcı tarafından iptal edildi.")
        logger.info("[*] Harici yt-dlp.exe motoru güncelleniyor...")
        target = self.paths.ytdlp_exe_path
        tmp_path = target.with_suffix(".exe.tmp")
        expected_sha256 = self._fetch_expected_sha256(YTDLP_SHA256SUMS_URL, "yt-dlp.exe")
        if expected_sha256 is None:
            if not allow_unverified:
                raise NetworkError(
                    "yt-dlp.exe için SHA-256 bütünlük özeti (SHA2-256SUMS) doğrulanamadı; "
                    "güvenlik nedeniyle indirme durduruldu."
                )
            logger.warning("[!] yt-dlp.exe için SHA-256 özeti alınamadı; doğrulamasız devam ediliyor.")

        def _on_progress(percent: float, _downloaded: int, _total: int) -> None:
            if progress_cb:
                progress_cb(percent)
            if status_cb:
                status_cb(f"yt-dlp.exe indiriliyor: %{percent:.1f}")

        try:
            self.http_client.download_to_file(
                YTDLP_WINDOWS_EXE_URL,
                tmp_path,
                timeout=90,
                expected_sha256=expected_sha256,
                progress_cb=_on_progress,
                cancel_event=cancel_event,
            )
            atomic_replace_file(tmp_path, target)
            if progress_cb:
                progress_cb(100.0)
            if expected_sha256:
                logger.info("[✓] yt-dlp.exe SHA-256 doğrulandı ve güncellendi: %s", target)
            else:
                logger.warning("[!] yt-dlp.exe güncellendi (SHA-256 doğrulaması yapılamadı): %s", target)
            return target
        finally:
            tmp_path.unlink(missing_ok=True)

    def install_missing_engines(
        self,
        *,
        progress_cb: PercentCallback | None = None,
        status_cb: StatusCallback | None = None,
        cancel_event: threading.Event | None = None,
        check_runnable: bool = True,
    ) -> dict[str, bool]:
        """Eksik veya çalışmayan zorunlu motorları sırayla kurar ve her biri için başarı durumunu döndürür."""
        missing = self.get_missing_required(check_runnable=check_runnable)
        results: dict[str, bool] = {}
        if not missing:
            return results

        logger.info("[*] Eksik veya çalışmayan motorlar tespit edildi: %s", ", ".join(missing))

        if "chromedriver.exe" in missing:
            try:
                self.update_chromedriver(
                    progress_cb=progress_cb, status_cb=status_cb, cancel_event=cancel_event
                )
                results["chromedriver.exe"] = True
            except DownloadCancelledError:
                raise
            except Exception as exc:
                logger.warning("[!] ChromeDriver indirilemedi: %s", exc)
                results["chromedriver.exe"] = False

        if "deno.exe" in missing:
            try:
                self.update_deno(
                    progress_cb=progress_cb, status_cb=status_cb, cancel_event=cancel_event
                )
                results["deno.exe"] = True
            except DownloadCancelledError:
                raise
            except Exception as exc:
                logger.warning("[!] Deno indirilemedi: %s", exc)
                results["deno.exe"] = False

        ffmpeg_needed = tuple(n for n in ("ffmpeg.exe", "ffprobe.exe") if n in missing)
        if ffmpeg_needed:
            try:
                self.update_ffmpeg(
                    ffmpeg_needed,
                    progress_cb=progress_cb,
                    status_cb=status_cb,
                    cancel_event=cancel_event,
                )
                for n in ffmpeg_needed:
                    results[n] = True
            except DownloadCancelledError:
                raise
            except Exception as exc:
                logger.warning("[!] FFmpeg indirilemedi: %s", exc)
                for n in ffmpeg_needed:
                    results[n] = False

        if "yt-dlp.exe" in missing:
            try:
                self.update_ytdlp_binary(
                    progress_cb=progress_cb,
                    status_cb=status_cb,
                    cancel_event=cancel_event,
                )
                results["yt-dlp.exe"] = True
            except DownloadCancelledError:
                raise
            except Exception as exc:
                logger.warning("[!] Harici yt-dlp.exe indirilemedi: %s", exc)
                results["yt-dlp.exe"] = False

        return results

    @staticmethod
    def _cleanup_staged(staged: list[tuple[Path, Path]]) -> None:
        for tmp_path, _ in staged:
            with contextlib.suppress(OSError):
                tmp_path.unlink(missing_ok=True)
