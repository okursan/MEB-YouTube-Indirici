"""Uygulama dizinleri, yol yönetimi ve sabit yapılandırmalar."""

from __future__ import annotations

import os
import sys
from dataclasses import dataclass
from pathlib import Path

REQUIRED_ENGINES: tuple[str, ...] = (
    "chromedriver.exe",
    "deno.exe",
    "ffmpeg.exe",
    "ffprobe.exe",
    "yt-dlp.exe",
)

CHROME_VERSION_API_URL = (
    "https://versionhistory.googleapis.com/v1/chrome/platforms/win64/channels/stable/versions"
)
CHROME_DRIVER_ZIP_TEMPLATE = (
    "https://edgedl.me.gvt1.com/edgedl/chrome/chrome-for-testing/"
    "{version}/win64/chromedriver-win64.zip"
)
DENO_WINDOWS_ZIP_URL = (
    "https://github.com/denoland/deno/releases/latest/download/"
    "deno-x86_64-pc-windows-msvc.zip"
)
DENO_RELEASES_LATEST_URL = "https://github.com/denoland/deno/releases/latest"
FFMPEG_WINDOWS_ZIP_URL = (
    "https://github.com/BtbN/FFmpeg-Builds/releases/download/latest/"
    "ffmpeg-master-latest-win64-gpl.zip"
)
# Windows 10 1607 LTSB (derleme 14393) ve öncesinde kernel32.dll statik SetThreadDescription
# içermediği için güncel BtbN/winpthreads FFmpeg derlemeleri açılamaz (1703 / 15063+ gerekir).
FFMPEG_LEGACY_WINDOWS_VERSION = "7.1.1"
FFMPEG_LEGACY_WINDOWS_ZIP_URL = (
    "https://github.com/GyanD/codexffmpeg/releases/download/7.1.1/"
    "ffmpeg-7.1.1-essentials_build.zip"
)
FFMPEG_MIN_WINDOWS_BUILD_FOR_LATEST = 15063
YTDLP_WINDOWS_EXE_URL = (
    "https://github.com/yt-dlp/yt-dlp/releases/latest/download/yt-dlp.exe"
)
YTDLP_RELEASES_LATEST_URL = "https://github.com/yt-dlp/yt-dlp/releases/latest"
YTDLP_SHA256SUMS_URL = (
    "https://github.com/yt-dlp/yt-dlp/releases/latest/download/SHA2-256SUMS"
)
APP_GITHUB_REPO = "okursan/MEB-YouTube-Indirici"
APP_RELEASES_LATEST_URL = f"https://github.com/{APP_GITHUB_REPO}/releases/latest"
APP_RELEASE_DOWNLOAD_BASE = f"https://github.com/{APP_GITHUB_REPO}/releases/download"


def find_app_root() -> Path:
    """Program .py veya PyInstaller .exe olarak çalışırken ana dizini döndürür."""
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    # src/meb_ytd/config.py -> proje kökü
    return Path(__file__).resolve().parents[2]


def resolve_asset_path(relative_path: str) -> Path:
    """Geliştirme ortamında ve PyInstaller tek-dosya (.exe) modunda asset yolunu bulur."""
    meipass = getattr(sys, "_MEIPASS", None)
    if meipass:
        bundled = Path(str(meipass)) / "meb_ytd" / "assets" / relative_path
        if bundled.exists():
            return bundled
    return Path(__file__).resolve().parent / "assets" / relative_path


def parse_version_quad(version: str) -> tuple[int, int, int, int]:
    """'2.0.0' biçimindeki sürümü Windows VersionInfo 4'lü demetine (2, 0, 0, 0) dönüştürür."""
    numeric_parts: list[int] = []
    for token in (version or "0.0.0").split("."):
        digits = "".join(ch for ch in token if ch.isdigit())
        numeric_parts.append(int(digits) if digits else 0)
    while len(numeric_parts) < 4:
        numeric_parts.append(0)
    return (numeric_parts[0], numeric_parts[1], numeric_parts[2], numeric_parts[3])


def format_release_version_tag(version: str) -> str:
    """Sürüm dizesinden EXE dosya adı etiketini üretir (örn. '2.0.0' -> 'v2.0', '2.1.3' -> 'v2.1.3')."""
    major, minor, patch, _ = parse_version_quad(version)
    if patch > 0:
        return f"v{major}.{minor}.{patch}"
    return f"v{major}.{minor}"


def is_directory_writable(directory: Path) -> bool:
    """Verilen klasöre dosya yazılıp yazılamadığını güvenli biçimde test eder."""
    try:
        directory.mkdir(parents=True, exist_ok=True)
        probe = directory / f".write_test_{os.getpid()}.tmp"
        probe.write_text("ok", encoding="utf-8")
        probe.unlink(missing_ok=True)
        return True
    except OSError:
        return False


def is_valid_engine_binary(path: Path) -> bool:
    """Yardımcı motor ikilisinin boş olmayan geçerli bir dosya olduğunu doğrular."""
    try:
        return path.is_file() and path.stat().st_size > 0
    except OSError:
        return False


@dataclass(frozen=True)
class AppPaths:
    """Taşınabilir (portable) veya kullanıcı veri dizini (AppData) yol haritası."""

    app_root: Path
    data_dir: Path
    bin_dir: Path
    default_downloads_dir: Path
    logs_dir: Path
    settings_file: Path
    history_db: Path
    static_cookies_file: Path
    portable_mode: bool

    @property
    def chromedriver_path(self) -> Path:
        return self.bin_dir / "chromedriver.exe"

    @property
    def deno_path(self) -> Path:
        return self.bin_dir / "deno.exe"

    @property
    def ffmpeg_path(self) -> Path:
        return self.bin_dir / "ffmpeg.exe"

    @property
    def ffprobe_path(self) -> Path:
        return self.bin_dir / "ffprobe.exe"

    @property
    def ytdlp_exe_path(self) -> Path:
        return self.bin_dir / "yt-dlp.exe"

    def ensure_directories(self) -> None:
        """Gerekli tüm alt klasörleri oluşturur."""
        for folder in (
            self.data_dir,
            self.bin_dir,
            self.default_downloads_dir,
            self.logs_dir,
        ):
            folder.mkdir(parents=True, exist_ok=True)

    def inject_bin_into_path(self) -> None:
        """Deno ve FFmpeg'in yt-dlp tarafından doğrudan bulunması için PATH'e ekler."""
        bin_str = str(self.bin_dir)
        current_path = os.environ.get("PATH", "")
        parts = current_path.split(os.pathsep) if current_path else []
        if bin_str not in parts:
            os.environ["PATH"] = bin_str + os.pathsep + current_path

    @classmethod
    def resolve(cls, base_dir: Path | None = None, force_portable: bool | None = None) -> AppPaths:
        """
        Program Files gibi salt-okunur konumlara kurulmuşsa otomatik olarak
        %LOCALAPPDATA%\\MebYouTubeIndirici dizinine geçer; yazılabilirse portable çalışır.
        """
        root = (base_dir or find_app_root()).resolve()
        portable_marker = root / "portable.flag"

        if force_portable is True:
            use_portable = True
        elif force_portable is False:
            use_portable = False
        else:
            use_portable = portable_marker.exists() or is_directory_writable(root)

        if use_portable:
            data_dir = root
            bin_dir = root / "bin" if (root / "bin").exists() else root
            downloads_dir = root / "Indirilenler"
            logs_dir = root / "logs"
        else:
            local_app_data = Path(
                os.environ.get("LOCALAPPDATA") or (Path.home() / "AppData" / "Local")
            )
            data_dir = local_app_data / "MebYouTubeIndirici"
            bin_dir = data_dir / "bin"
            downloads_dir = Path.home() / "Downloads" / "MebYouTubeIndirici"
            logs_dir = data_dir / "logs"

        # Eski sürümdeki gibi kök dizinde cookies.txt varsa onu da destekle
        root_cookies = root / "cookies.txt"
        static_cookies = root_cookies if root_cookies.exists() else (data_dir / "cookies.txt")

        return cls(
            app_root=root,
            data_dir=data_dir,
            bin_dir=bin_dir,
            default_downloads_dir=downloads_dir,
            logs_dir=logs_dir,
            settings_file=data_dir / "settings.json",
            history_db=data_dir / "history.db",
            static_cookies_file=static_cookies,
            portable_mode=use_portable,
        )
