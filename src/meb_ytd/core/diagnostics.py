"""MEB Fatih Ağı, SSL sertifikası, disk ve yardımcı motor tanılayıcı."""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path

from meb_ytd.config import (
    FFMPEG_LEGACY_WINDOWS_VERSION,
    REQUIRED_ENGINES,
    AppPaths,
    is_valid_engine_binary,
)
from meb_ytd.domain.models import DiagnosticCheck
from meb_ytd.infra.http_client import HttpClient
from meb_ytd.infra.os_utils import (
    get_free_disk_space_mb,
    get_installed_chrome_version,
    get_windows_build_number,
    get_windows_version_description,
    is_legacy_windows_for_ffmpeg,
    probe_ffmpeg_binary,
)

BinaryVerifier = Callable[[Path], tuple[bool, str]]


class SystemDiagnostics:
    """Kullanıcının ağ, sertifika ve motor sorunlarını tek tıkla teşhis eder."""

    def __init__(
        self,
        paths: AppPaths,
        http_client: HttpClient,
        *,
        ffmpeg_verifier: BinaryVerifier | None = None,
        windows_build_provider: Callable[[], int | None] | None = None,
    ) -> None:
        self.paths = paths
        self.http_client = http_client
        self._ffmpeg_verifier: BinaryVerifier = ffmpeg_verifier or probe_ffmpeg_binary
        self._windows_build_provider = windows_build_provider or get_windows_build_number

    def run_all(self, output_dir: Path | None = None) -> list[DiagnosticCheck]:
        checks: list[DiagnosticCheck] = []
        target_dir = output_dir or self.paths.default_downloads_dir

        # 0) İşletim Sistemi / Windows Sürümü
        win_desc = get_windows_version_description()
        win_build = self._windows_build_provider()
        if is_legacy_windows_for_ffmpeg(win_build):
            win_detail = (
                f"{win_desc} — Eski Windows 10 FFmpeg {FFMPEG_LEGACY_WINDOWS_VERSION} uyumluluk modu etkin"
            )
        else:
            win_detail = win_desc
        checks.append(
            DiagnosticCheck(
                name="İşletim Sistemi / Windows Sürümü",
                ok=True,
                detail=win_detail,
            )
        )

        # 1) Disk Alanı
        try:
            free_mb = get_free_disk_space_mb(target_dir)
            ok = free_mb >= 500
            checks.append(
                DiagnosticCheck(
                    name="Boş Disk Alanı",
                    ok=ok,
                    detail=f"{free_mb:.0f} MB boş alan ({target_dir})",
                    recommendation="" if ok else "En az 500 MB boş alan açın veya farklı klasör seçin.",
                )
            )
        except Exception as exc:
            checks.append(
                DiagnosticCheck(
                    name="Boş Disk Alanı",
                    ok=False,
                    detail=f"Ölçülemedi: {exc}",
                    recommendation="Kayıt klasörünün yazılabilir olduğunu kontrol edin.",
                )
            )

        # 2) Yardımcı Motorlar (varlık + FFmpeg/FFprobe çalışabilirlik doğrulaması)
        missing = [
            name
            for name in REQUIRED_ENGINES
            if not is_valid_engine_binary(self.paths.bin_dir / name)
        ]
        broken: list[str] = []
        for ff_name in ("ffmpeg.exe", "ffprobe.exe"):
            if ff_name in missing:
                continue
            ok_bin, reason = self._ffmpeg_verifier(self.paths.bin_dir / ff_name)
            if not ok_bin:
                broken.append(f"{ff_name} ({reason})")

        if not missing and not broken:
            engines_ok = True
            engines_detail = "Tüm zorunlu motorlar mevcut ve çalışıyor."
            engines_rec = ""
        else:
            engines_ok = False
            detail_parts = []
            if missing:
                detail_parts.append(f"Eksik: {', '.join(missing)}")
            if broken:
                detail_parts.append(f"Çalıştırılamayan motor: {', '.join(broken)}")
            engines_detail = " | ".join(detail_parts)
            engines_rec = (
                "Ayarlar sekmesinden 'Eksik Motorları Kur' butonuna basarak "
                "sisteminizle uyumlu FFmpeg sürümünü otomatik kurabilirsiniz."
            )
        checks.append(
            DiagnosticCheck(
                name="Yardımcı Motorlar (FFmpeg / Deno / ChromeDriver)",
                ok=engines_ok,
                detail=engines_detail,
                recommendation=engines_rec,
            )
        )

        # 3) Kurulu Chrome
        chrome_ver = get_installed_chrome_version()
        checks.append(
            DiagnosticCheck(
                name="Google Chrome Algılama",
                ok=chrome_ver is not None,
                detail=f"Chrome {chrome_ver}" if chrome_ver else "Kayıt defterinde Chrome bulunamadı",
                recommendation=""
                if chrome_ver
                else "Selenium yedeklemesi gerekirse Google Chrome kurulu olmalıdır.",
            )
        )

        # 4) Truststore Modülü
        try:
            import truststore  # noqa: F401

            has_truststore = True
        except ImportError:
            has_truststore = False
        ignore_ssl = bool(getattr(self.http_client, "ignore_ssl_errors", False))
        if ignore_ssl:
            checks.append(
                DiagnosticCheck(
                    name="Windows Sertifika Deposu (truststore)",
                    ok=False,
                    detail=(
                        "Kurulu, ancak MEB SSL Uyumluluk Modu açık (sertifika doğrulaması devre dışı)"
                        if has_truststore
                        else "Kurulu değil ve MEB SSL Uyumluluk Modu açık (sertifika doğrulaması devre dışı)"
                    ),
                    recommendation=(
                        "Bilgisayarınızda MEB kök sertifikası yüklüyse Ayarlar sekmesinden "
                        "MEB SSL Uyumluluk Modu'nu kapatıp güvenli doğrulamaya geçebilirsiniz."
                    ),
                )
            )
        else:
            checks.append(
                DiagnosticCheck(
                    name="Windows Sertifika Deposu (truststore)",
                    ok=has_truststore,
                    detail="Aktif (MEB kök sertifikası yüklüyse SSL doğrulaması güvenli çalışır)"
                    if has_truststore
                    else "Kurulu değil (MEB SSL uyumluluk modu kullanılıyor)",
                    recommendation="" if has_truststore else "pip install truststore ile güvenli SSL açılabilir.",
                )
            )

        # 5) YouTube Erişim Testi
        yt_ok, yt_detail = self.http_client.head_check("https://www.youtube.com", timeout=8)
        checks.append(
            DiagnosticCheck(
                name="YouTube Bağlantısı",
                ok=yt_ok,
                detail=yt_detail,
                recommendation=""
                if yt_ok
                else "MEB Fatih Ağı'nda SSL Uyumluluk Modu açık olduğundan emin olun.",
            )
        )

        # 6) GitHub Releases Erişim Testi (Motor güncellemeleri için)
        gh_ok, gh_detail = self.http_client.head_check("https://github.com", timeout=8)
        checks.append(
            DiagnosticCheck(
                name="GitHub Güncelleme Sunucusu",
                ok=gh_ok,
                detail=gh_detail,
                recommendation=""
                if gh_ok
                else "Okul ağı GitHub'ı kısıtlıyorsa motorları harici ağda indirip bin/ klasörüne koyabilirsiniz.",
            )
        )

        return checks
