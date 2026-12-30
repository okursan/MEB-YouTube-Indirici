"""GitHub Releases tabanlı, SHA-256 doğrulamalı otomatik uygulama güncelleyici."""

from __future__ import annotations

import logging
import os
import re
import subprocess
import sys
import tempfile
import threading
from collections.abc import Callable, Mapping
from pathlib import Path, PurePath
from typing import TypeVar
from urllib.parse import urlparse

from meb_ytd import __version__
from meb_ytd.config import (
    APP_RELEASE_DOWNLOAD_BASE,
    APP_RELEASES_LATEST_URL,
    AppPaths,
    format_release_version_tag,
    is_directory_writable,
)
from meb_ytd.core.engine_manager import (
    is_version_newer,
    parse_github_release_tag_from_url,
    parse_sha256_sums,
)
from meb_ytd.domain.exceptions import DownloadCancelledError, NetworkError
from meb_ytd.domain.models import AppUpdateInfo
from meb_ytd.infra.http_client import HttpClient

logger = logging.getLogger("meb_ytd.updater")

StatusCallback = Callable[[str], None]
PercentCallback = Callable[[float], None]

_PathT = TypeVar("_PathT", bound=PurePath)

_VERSIONED_EXE_RE = re.compile(r"^MEB-YouTube-Indirici-v\d+(?:\.\d+)*\.exe$", re.IGNORECASE)
_PYI_EXACT_ENV_KEYS = {
    "TCL_LIBRARY",
    "TK_LIBRARY",
    "TIX_LIBRARY",
    "PYTHONHOME",
    "PYTHONPATH",
    "PYTHONEXECUTABLE",
    "PYINSTALLER_RESET_ENVIRONMENT",
}


def resolve_update_target_exe(current_exe: _PathT, new_exe_filename: str | None) -> _PathT:
    """
    Güncelleme sonrası yeni EXE'nin dosya adını belirler:
    - Çalışan EXE sürüm numaralı standart adlaysa ('MEB-YouTube-Indirici-v2.1.3.exe'),
      yeni sürümün dosya adına ('MEB-YouTube-Indirici-v2.1.6.exe') yükseltir.
    - Kullanıcı özel sabit bir ad verdiyse ('YouTubeIndirici.exe') kısayolları bozmamak için korur.
    """
    clean_new = PurePath(new_exe_filename).name if new_exe_filename else ""
    if (
        clean_new
        and clean_new.lower().endswith(".exe")
        and _VERSIONED_EXE_RE.match(current_exe.name)
    ):
        return current_exe.parent / clean_new
    return current_exe


def build_clean_relaunch_env(base_env: Mapping[str, str] | None = None) -> dict[str, str]:
    """
    PyInstaller --onefile sürecinden aktarılan geçici _MEI / _PYI / Tcl-Tk ortam değişkenlerini
    temizler; böylece yeniden başlatılan yeni EXE eski silinmiş _MEI klasörünü arayıp hata vermez.
    """
    source = os.environ if base_env is None else base_env
    cleaned: dict[str, str] = {}
    for key, value in source.items():
        upper = key.upper()
        if (
            upper in _PYI_EXACT_ENV_KEYS
            or upper.startswith("_MEI")
            or upper.startswith("_PYI_")
        ):
            continue
        if upper == "PATH":
            parts = [p for p in value.split(os.pathsep) if "_mei" not in p.lower()]
            cleaned[key] = os.pathsep.join(parts)
        else:
            cleaned[key] = value
    return cleaned


def extract_raw_release_tag(final_url: str) -> str:
    """Yönlendirme URL'sinden ham GitHub etiketini ('v2.1.3' vb.) döndürür."""
    parsed = urlparse((final_url or "").strip())
    parts = [p for p in parsed.path.split("/") if p]
    if "tag" in parts:
        idx = parts.index("tag")
        if idx + 1 < len(parts):
            return parts[idx + 1].strip()
    return ""


def build_release_asset_urls(
    tag_name: str,
    *,
    download_base: str = APP_RELEASE_DOWNLOAD_BASE,
) -> tuple[str, str, str]:
    """
    Etiket adından ('v2.1.3') EXE dosya adını, EXE indirme URL'sini ve SHA256SUMS.txt URL'sini üretir.
    """
    clean_tag = (tag_name or "").strip()
    version_num = (
        clean_tag[1:]
        if clean_tag.lower().startswith("v") and len(clean_tag) > 1 and clean_tag[1].isdigit()
        else clean_tag
    )
    release_tag = format_release_version_tag(version_num)
    exe_filename = f"MEB-YouTube-Indirici-{release_tag}.exe"
    base = download_base.rstrip("/")
    return (
        exe_filename,
        f"{base}/{clean_tag}/{exe_filename}",
        f"{base}/{clean_tag}/SHA256SUMS.txt",
    )


def _escape_batch_value(value: str) -> str:
    """Batch değişken atamasında tehlikeli karakterleri denetler ve '%' işaretini kaçırır."""
    if any(ch in value for ch in ("\r", "\n", '"')):
        raise ValueError("Güncelleme betiği için geçersiz dosya yolu karakteri.")
    return value.replace("%", "%%")


def build_windows_updater_script(
    pid: int,
    staged_exe: Path,
    target_exe: Path,
    *,
    old_exe: Path | None = None,
) -> str:
    """
    Mevcut EXE (ve PyInstaller üst önyükleyicisi) kapanana kadar bekleyen, doğrulanmış yeni EXE'yi
    yeni sürüm adıyla yerine taşıyan, eski sürüm EXE'sini temizleyen ve temiz ortamla uygulamayı
    yeniden başlatıp kendini silen Windows CRLF (.bat) betiği üretir.
    """
    pid_int = int(pid)
    staged_str = _escape_batch_value(str(staged_exe))
    target_str = _escape_batch_value(str(target_exe))
    target_dir_str = _escape_batch_value(str(target_exe.parent))
    old_str = (
        _escape_batch_value(str(old_exe))
        if (old_exe is not None and old_exe != target_exe)
        else ""
    )

    lines = [
        "@echo off",
        "chcp 65001 >nul",
        "setlocal DisableDelayedExpansion",
        'set "_MEIPASS2="',
        'set "_PYI_APPLICATION_HOME_DIR="',
        'set "_PYI_ARCHIVE_FILE="',
        'set "_PYI_PARENT_PROCESS_LEVEL="',
        'set "_PYI_SPLASH_IPC="',
        'set "TCL_LIBRARY="',
        'set "TK_LIBRARY="',
        'set "PYTHONHOME="',
        'set "PYTHONPATH="',
        f'set "TARGET={target_str}"',
        f'set "TARGET_DIR={target_dir_str}"',
        f'set "STAGED={staged_str}"',
        f'set "OLD_EXE={old_str}"',
        "set /a RETRIES=0",
        ":wait_loop",
        f'tasklist /FI "PID eq {pid_int}" /FO CSV /NH 2>nul | find "\\"{pid_int}\\"" >nul',
        "if errorlevel 1 goto wait_bootloader",
        "set /a RETRIES+=1",
        "if %RETRIES% GEQ 30 goto wait_bootloader",
        "ping -n 2 127.0.0.1 >nul",
        "goto wait_loop",
        ":wait_bootloader",
        "ping -n 3 127.0.0.1 >nul",
        "set /a MOVE_TRIES=0",
        ":move_loop",
        'move /Y "%STAGED%" "%TARGET%" >nul 2>&1',
        "if not errorlevel 1 goto cleanup_old",
        "set /a MOVE_TRIES+=1",
        "if %MOVE_TRIES% GEQ 12 goto launch_app",
        "ping -n 2 127.0.0.1 >nul",
        "goto move_loop",
        ":cleanup_old",
        'if "%OLD_EXE%"=="" goto launch_app',
        "set /a DEL_TRIES=0",
        ":del_loop",
        'if not exist "%OLD_EXE%" goto launch_app',
        'del /f /q "%OLD_EXE%" >nul 2>&1',
        'if not exist "%OLD_EXE%" goto launch_app',
        "set /a DEL_TRIES+=1",
        "if %DEL_TRIES% GEQ 10 goto launch_app",
        "ping -n 2 127.0.0.1 >nul",
        "goto del_loop",
        ":launch_app",
        'if exist "%TARGET%" start "" /D "%TARGET_DIR%" "%TARGET%"',
        'del /f /q "%~f0" >nul 2>&1',
        "endlocal",
    ]
    return "\r\n".join(lines) + "\r\n"


class AppUpdater:
    """Uygulamanın GitHub Releases üzerinden kendini denetlemesini ve güncellemesini yönetir."""

    def __init__(
        self,
        paths: AppPaths,
        http_client: HttpClient,
        *,
        current_version: str = __version__,
        releases_latest_url: str = APP_RELEASES_LATEST_URL,
        download_base_url: str = APP_RELEASE_DOWNLOAD_BASE,
        is_frozen: bool | None = None,
        executable_path: Path | None = None,
    ) -> None:
        self.paths = paths
        self.http_client = http_client
        self.current_version = current_version
        self.releases_latest_url = releases_latest_url
        self.download_base_url = download_base_url
        self._is_frozen = (
            bool(getattr(sys, "frozen", False)) if is_frozen is None else bool(is_frozen)
        )
        self._executable_path = (
            executable_path if executable_path is not None else Path(sys.executable).resolve()
        )

    def can_self_replace_exe(self) -> bool:
        """Çalışan sürecin yazılabilir bir konumda tek-dosya Windows EXE olup olmadığını döndürür."""
        return (
            self._is_frozen
            and self._executable_path.suffix.lower() == ".exe"
            and is_directory_writable(self._executable_path.parent)
        )

    def check_for_update(self) -> AppUpdateInfo:
        """GitHub API limitine takılmadan son yayınlanan sürümü sorgular."""
        final_url = self.http_client.resolve_redirect_url(self.releases_latest_url, timeout=12)
        raw_tag = extract_raw_release_tag(final_url)
        latest_ver = parse_github_release_tag_from_url(final_url)

        if not raw_tag or not latest_ver:
            raise NetworkError(
                "GitHub üzerinde yayınlanmış sürüm bulunamadı veya sürüm etiketi okunamadı."
            )

        exe_filename, exe_url, sums_url = build_release_asset_urls(
            raw_tag, download_base=self.download_base_url
        )
        update_available = is_version_newer(self.current_version, latest_ver)

        return AppUpdateInfo(
            current_version=self.current_version,
            latest_version=latest_ver,
            tag_name=raw_tag,
            update_available=update_available,
            release_url=final_url,
            exe_filename=exe_filename,
            exe_download_url=exe_url,
            checksums_url=sums_url,
        )

    def _fetch_expected_sha256(self, checksums_url: str, exe_filename: str) -> str | None:
        fetch_text = getattr(self.http_client, "fetch_text", None)
        if not callable(fetch_text):
            return None
        try:
            content = str(fetch_text(checksums_url, timeout=15))
            digest = parse_sha256_sums(content, exe_filename)
            if digest:
                logger.info("[*] %s için SHA-256 doğrulama özeti alındı (%s...).", exe_filename, digest[:12])
            return digest
        except Exception as exc:
            logger.warning("[!] SHA256SUMS.txt alınamadı veya %s girdisi okunamadı: %s", exe_filename, exc)
            return None

    def download_update(
        self,
        info: AppUpdateInfo,
        *,
        progress_cb: PercentCallback | None = None,
        status_cb: StatusCallback | None = None,
        cancel_event: threading.Event | None = None,
        allow_unverified: bool = False,
    ) -> tuple[Path, bool]:
        """
        Yeni sürüm EXE dosyasını indirir ve SHA-256 ile doğrular.
        Dönüş: (indirilen_dosya_yolu, otomatik_yerine_gececek_mi)
        """
        if cancel_event and cancel_event.is_set():
            raise DownloadCancelledError("Program güncellemesi iptal edildi.")
        if status_cb:
            status_cb(f"v{info.latest_version} bütünlük özeti kontrol ediliyor...")
        expected_sha256 = self._fetch_expected_sha256(info.checksums_url, info.exe_filename)
        if expected_sha256 is None:
            if not allow_unverified:
                raise NetworkError(
                    f"{info.exe_filename} için SHA-256 bütünlük özeti (SHA256SUMS.txt) doğrulanamadı; "
                    "güvenlik nedeniyle indirme durduruldu."
                )
            logger.warning(
                "[!] %s için SHA-256 özeti alınamadı; allow_unverified=True ile doğrulamasız devam ediliyor.",
                info.exe_filename,
            )

        will_self_replace = self.can_self_replace_exe()
        if will_self_replace:
            target_exe = resolve_update_target_exe(self._executable_path, info.exe_filename)
            destination = target_exe.with_suffix(".exe.update")
        else:
            self.paths.default_downloads_dir.mkdir(parents=True, exist_ok=True)
            destination = self.paths.default_downloads_dir / info.exe_filename

        def _on_progress(percent: float, _downloaded: int, _total: int) -> None:
            if progress_cb:
                progress_cb(percent)
            if status_cb:
                status_cb(f"Yeni sürüm v{info.latest_version} indiriliyor: %{percent:.1f}")

        try:
            self.http_client.download_to_file(
                info.exe_download_url,
                destination,
                timeout=180,
                expected_sha256=expected_sha256,
                progress_cb=_on_progress,
                cancel_event=cancel_event,
            )
        except DownloadCancelledError:
            destination.unlink(missing_ok=True)
            raise

        if progress_cb:
            progress_cb(100.0)
        if expected_sha256:
            logger.info("[✓] Yeni sürüm indirildi ve SHA-256 ile doğrulandı: %s", destination)
        else:
            logger.warning("[!] Yeni sürüm indirildi (SHA-256 doğrulaması yapılamadı): %s", destination)
        return destination, will_self_replace

    def launch_windows_self_replace(
        self,
        staged_exe: Path,
        new_exe_filename: str | None = None,
    ) -> Path:
        """Geçici güncelleyici .bat betiğini temiz ortamla arka planda başlatır."""
        target_exe = resolve_update_target_exe(self._executable_path, new_exe_filename)
        old_exe = self._executable_path if target_exe != self._executable_path else None
        script = build_windows_updater_script(
            pid=os.getpid(),
            staged_exe=staged_exe,
            target_exe=target_exe,
            old_exe=old_exe,
        )
        fd, bat_str = tempfile.mkstemp(prefix="meb_ytd_update_", suffix=".bat")
        os.close(fd)
        bat_path = Path(bat_str)
        bat_path.write_bytes(script.encode("utf-8"))

        # CREATE_NO_WINDOW (0x08000000) | CREATE_NEW_PROCESS_GROUP (0x00000200)
        creationflags = 0x08000200 if sys.platform == "win32" else 0
        subprocess.Popen(
            ["cmd.exe", "/c", str(bat_path)],
            creationflags=creationflags,
            env=build_clean_relaunch_env(),
            close_fds=True,
        )
        logger.info(
            "[*] Otomatik güncelleme betiği başlatıldı (%s -> %s), uygulama yeniden açılacak...",
            self._executable_path.name,
            target_exe.name,
        )
        return bat_path
