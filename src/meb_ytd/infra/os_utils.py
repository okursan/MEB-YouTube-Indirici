"""Windows işletim sistemi, dosya sistemi, kayıt defteri ve yardımcı araçlar."""

from __future__ import annotations

import contextlib
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

ANSI_ESCAPE_RE = re.compile(r"\x1b\[[0-9;]*m")
INVALID_FILENAME_CHARS_RE = re.compile(r'[<>:"/\\|?*\x00-\x1f]')


def strip_ansi(text: object) -> str:
    """Metindeki ANSI terminal renk kaçış kodlarını temizler."""
    return ANSI_ESCAPE_RE.sub("", str(text)).strip()


def sanitize_filename(name: str, max_length: int = 180) -> str:
    """Windows dosya sistemi için geçersiz karakterleri temizler."""
    cleaned = INVALID_FILENAME_CHARS_RE.sub("_", name).strip().rstrip(".")
    if not cleaned:
        return "video"
    return cleaned[:max_length]


def enable_windows_dpi_awareness() -> None:
    """Windows 10/11 yüksek DPI ekranlarda (akıllı tahta vb.) bulanıklığı önler."""
    if not sys.platform.startswith("win"):
        return
    try:
        import ctypes

        try:
            ctypes.windll.shcore.SetProcessDpiAwareness(1)  # PROCESS_SYSTEM_DPI_AWARE
        except Exception:
            ctypes.windll.user32.SetProcessDPIAware()
    except Exception:
        pass


def get_installed_chrome_version() -> str | None:
    """Windows kayıt defterinden kurulu Google Chrome tam sürüm numarasını okur."""
    if not sys.platform.startswith("win"):
        return None
    try:
        import winreg

        for root_key in (winreg.HKEY_CURRENT_USER, winreg.HKEY_LOCAL_MACHINE):
            for sub_key in (
                r"Software\Google\Chrome\BLBeacon",
                r"SOFTWARE\WOW6432Node\Google\Chrome\BLBeacon",
                r"SOFTWARE\Google\Chrome\BLBeacon",
            ):
                try:
                    with winreg.OpenKey(root_key, sub_key) as key:
                        version, _ = winreg.QueryValueEx(key, "version")
                        if version:
                            return str(version).strip()
                except OSError:
                    continue
    except ImportError:
        return None
    return None


def get_installed_chrome_major_version() -> str | None:
    """Kurulu Google Chrome ana sürüm numarasını döndürür (örn. '134')."""
    version = get_installed_chrome_version()
    if not version:
        return None
    return version.split(".")[0]


def atomic_replace_file(tmp_path: Path, target_path: Path) -> None:
    """Geçici indirilen ikili dosyayı yedekleme (.old) üzerinden güvenli taşır."""
    target_path.parent.mkdir(parents=True, exist_ok=True)
    old_path = target_path.with_suffix(target_path.suffix + ".old")

    if old_path.exists():
        with contextlib.suppress(OSError):
            old_path.unlink()

    moved_old = False
    try:
        if target_path.exists():
            os.replace(target_path, old_path)
            moved_old = True
        os.replace(tmp_path, target_path)
    except Exception:
        # Taşıma başarısız olursa eski dosyayı geri al
        if moved_old and old_path.exists() and not target_path.exists():
            with contextlib.suppress(OSError):
                os.replace(old_path, target_path)
        raise
    finally:
        if old_path.exists():
            with contextlib.suppress(OSError):
                old_path.unlink()


def open_folder_in_explorer(folder_path: Path) -> bool:
    """Klasörü işletim sisteminin dosya gezgininde açar; yoksa oluşturur."""
    created = not folder_path.exists()
    folder_path.mkdir(parents=True, exist_ok=True)

    if sys.platform.startswith("win"):
        normalized = os.path.normpath(str(folder_path))
        startfile = getattr(os, "startfile", None)
        if callable(startfile):
            startfile(normalized)
        else:
            subprocess.Popen(["explorer", normalized])
    elif sys.platform == "darwin":
        subprocess.Popen(["open", str(folder_path)])
    else:
        subprocess.Popen(["xdg-open", str(folder_path)])
    return created


def open_file_default(file_path: Path) -> bool:
    """Dosyayı işletim sisteminin varsayılan oynatıcısı/uygulamasıyla açar; yoksa False döner."""
    if not file_path.exists():
        return False
    if sys.platform.startswith("win"):
        normalized = os.path.normpath(str(file_path))
        startfile = getattr(os, "startfile", None)
        if callable(startfile):
            startfile(normalized)
        else:
            subprocess.Popen(["cmd", "/c", "start", "", normalized])
    elif sys.platform == "darwin":
        subprocess.Popen(["open", str(file_path)])
    else:
        subprocess.Popen(["xdg-open", str(file_path)])
    return True


def reveal_in_explorer(file_path: Path) -> bool:
    """Dosyayı dosya gezgininde seçili olarak gösterir; dosya yoksa False döner."""
    if not file_path.exists():
        return False
    if file_path.is_dir():
        open_folder_in_explorer(file_path)
        return True
    if sys.platform.startswith("win"):
        normalized = os.path.normpath(str(file_path)).replace('"', "")
        subprocess.Popen(f'explorer.exe /select,"{normalized}"')
    elif sys.platform == "darwin":
        subprocess.Popen(["open", "-R", str(file_path)])
    else:
        subprocess.Popen(["xdg-open", str(file_path.parent)])
    return True


def get_free_disk_space_mb(path: Path) -> float:
    """Hedef sürücüdeki boş disk alanını MB cinsinden döndürür."""
    target = path if path.exists() else path.parent
    while not target.exists() and target != target.parent:
        target = target.parent
    usage = shutil.disk_usage(target)
    return usage.free / (1024 * 1024)


def format_bytes(num_bytes: int | None) -> str:
    """Bayt değerini okunabilir metne çevirir (MB / GB)."""
    if num_bytes is None or num_bytes <= 0:
        return ""
    units = ("B", "KB", "MB", "GB", "TB")
    size = float(num_bytes)
    for unit in units:
        if size < 1024 or unit == units[-1]:
            return f"{size:.1f} {unit}" if unit != "B" else f"{int(size)} B"
        size /= 1024
    return f"{size:.1f} TB"
