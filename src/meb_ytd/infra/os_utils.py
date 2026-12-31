"""Windows işletim sistemi, dosya sistemi, kayıt defteri ve yardımcı araçlar."""

from __future__ import annotations

import contextlib
import os
import platform
import re
import shutil
import subprocess
import sys
import threading
from pathlib import Path

from meb_ytd.config import FFMPEG_MIN_WINDOWS_BUILD_FOR_LATEST, is_valid_engine_binary

ANSI_ESCAPE_RE = re.compile(r"\x1b\[[0-9;]*m")
INVALID_FILENAME_CHARS_RE = re.compile(r'[<>:"/\\|?*\x00-\x1f]')

_SEM_FAILCRITICALERRORS = 0x0001
_SEM_NOGPFAULTERRORBOX = 0x0002
_SEM_NOOPENFILEERRORBOX = 0x8000
_NTSTATUS_ENTRYPOINT_NOT_FOUND = 0xC0000139
_NTSTATUS_DLL_NOT_FOUND = 0xC0000135

_WINDOWS_ERROR_MODE_LOCK = threading.Lock()
_FFMPEG_PROBE_LOCK = threading.Lock()
_FFMPEG_PROBE_CACHE: dict[tuple[str, int, int], tuple[bool, str]] = {}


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


def enable_windows_silent_error_mode() -> None:
    """Windows'ta 'Giriş Noktası Bulunamadı' gibi modal sistem hata kutularını bastırır."""
    if sys.platform != "win32":
        return
    with _WINDOWS_ERROR_MODE_LOCK:
        try:
            import ctypes

            windll = getattr(ctypes, "windll", None)
            kernel32 = getattr(windll, "kernel32", None)
            if kernel32 is None:
                return
            flags = _SEM_FAILCRITICALERRORS | _SEM_NOGPFAULTERRORBOX | _SEM_NOOPENFILEERRORBOX
            get_mode = getattr(kernel32, "GetErrorMode", None)
            prev = int(get_mode()) if callable(get_mode) else int(kernel32.SetErrorMode(0))
            kernel32.SetErrorMode(prev | flags)
        except Exception:
            pass


def get_windows_build_number() -> int | None:
    """Windows İS derleme numarasını (ör. 14393, 19045) döndürür; diğer platformlarda None."""
    if sys.platform != "win32":
        return None
    try:
        getwinver = getattr(sys, "getwindowsversion", None)
        if callable(getwinver):
            return int(getwinver().build)
    except Exception:
        return None
    return None


def is_legacy_windows_for_ffmpeg(build_number: int | None = None) -> bool:
    """Windows 10 1703 (derleme 15063) öncesi sistemler için uyumlu FFmpeg gerekip gerekmediğini döner."""
    build = get_windows_build_number() if build_number is None else build_number
    return build is not None and build < FFMPEG_MIN_WINDOWS_BUILD_FOR_LATEST


def get_windows_version_description() -> str:
    """Kullanıcıya ve tanılayıcıya gösterilecek okunabilir işletim sistemi sürüm metnini döndürür."""
    if sys.platform != "win32":
        return platform.platform()
    try:
        getwinver = getattr(sys, "getwindowsversion", None)
        if not callable(getwinver):
            return platform.platform()
        ver = getwinver()
        major = int(ver.major)
        minor = int(ver.minor)
        build = int(ver.build)
    except Exception:
        return platform.platform()

    product_name = f"Windows {major}.{minor}"
    release_label = ""
    build_text = str(build)
    try:
        import winreg

        with winreg.OpenKey(
            winreg.HKEY_LOCAL_MACHINE,
            r"SOFTWARE\Microsoft\Windows NT\CurrentVersion",
        ) as key:
            with contextlib.suppress(OSError):
                raw_name, _ = winreg.QueryValueEx(key, "ProductName")
                if raw_name:
                    product_name = str(raw_name).strip()
                    if build >= 22000 and product_name.startswith("Windows 10"):
                        product_name = "Windows 11" + product_name[len("Windows 10") :]
            for value_name in ("DisplayVersion", "ReleaseId"):
                try:
                    raw_rel, _ = winreg.QueryValueEx(key, value_name)
                    if raw_rel:
                        release_label = str(raw_rel).strip()
                        break
                except OSError:
                    continue
            with contextlib.suppress(OSError, ValueError, TypeError):
                raw_ubr, _ = winreg.QueryValueEx(key, "UBR")
                if raw_ubr is not None:
                    build_text = f"{build}.{int(raw_ubr)}"
    except Exception:
        return f"Windows {major}.{minor} (Derleme {build})"

    details = []
    if release_label:
        details.append(f"Sürüm {release_label}")
    details.append(f"Derleme {build_text}")
    return f"{product_name} ({', '.join(details)})"


def format_windows_exit_code_hint(returncode: int) -> str:
    """Windows NTSTATUS çıkış kodlarını anlaşılır Türkçe hata açıklamasına çevirir."""
    code = returncode & 0xFFFFFFFF
    if code == _NTSTATUS_ENTRYPOINT_NOT_FOUND:
        return "Giriş noktası bulunamadı (0xC0000139 — Windows sürümü bu FFmpeg derlemesiyle uyumsuz)"
    if code == _NTSTATUS_DLL_NOT_FOUND:
        return "Eksik sistem DLL hatası (0xC0000135)"
    if code >= 0xC0000000:
        return f"Windows sistem hatası (0x{code:08X})"
    return f"çıkış kodu {returncode}"


def clear_ffmpeg_probe_cache() -> None:
    """FFmpeg/FFprobe çalışabilirlik doğrulama önbelleğini temizler."""
    with _FFMPEG_PROBE_LOCK:
        _FFMPEG_PROBE_CACHE.clear()


def probe_ffmpeg_binary(binary_path: Path) -> tuple[bool, str]:
    """FFmpeg/FFprobe ikilisinin çalışabilir olduğunu önbellekli ve sessiz biçimde doğrular."""
    if not is_valid_engine_binary(binary_path):
        return (False, "dosya eksik veya boş")
    try:
        st = binary_path.stat()
    except OSError as exc:
        return (False, f"dosya bilgisi okunamadı: {exc}")

    cache_key = (str(binary_path), st.st_size, st.st_mtime_ns)
    with _FFMPEG_PROBE_LOCK:
        cached = _FFMPEG_PROBE_CACHE.get(cache_key)
    if cached is not None:
        return cached

    enable_windows_silent_error_mode()
    creationflags = 0x08000000 if sys.platform == "win32" else 0
    expected_token = "ffprobe" if binary_path.name.lower().startswith("ffprobe") else "ffmpeg"
    result: tuple[bool, str]
    try:
        proc = subprocess.run(
            [str(binary_path), "-version"],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=6,
            creationflags=creationflags,
            check=False,
        )
        output = (proc.stdout or proc.stderr or "").strip()
        if proc.returncode == 0 and expected_token in output.lower():
            first_line = output.splitlines()[0].strip() if output else "ok"
            result = (True, first_line or "ok")
        elif proc.returncode != 0:
            result = (False, format_windows_exit_code_hint(proc.returncode))
        else:
            result = (False, "beklenen FFmpeg sürüm çıktısı alınamadı")
    except subprocess.TimeoutExpired:
        result = (False, "zaman aşımı (süreç yanıt vermedi)")
    except (OSError, subprocess.SubprocessError) as exc:
        result = (False, f"çalıştırılamadı: {exc}")

    with _FFMPEG_PROBE_LOCK:
        _FFMPEG_PROBE_CACHE[cache_key] = result
    return result
