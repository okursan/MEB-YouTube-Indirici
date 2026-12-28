"""Uygulamaya özel sınıflandırılmış hata hiyerarşisi."""

from __future__ import annotations


class MebYtdError(Exception):
    """Tüm uygulama hatalarının taban sınıfı."""


class InvalidUrlError(MebYtdError):
    """Geçersiz veya desteklenmeyen URL girildiğinde fırlatılır."""


class InvalidClipRangeError(MebYtdError):
    """Klip başlangıç/bitiş zaman aralığı hatalı olduğunda fırlatılır."""


class DownloadCancelledError(MebYtdError):
    """Kullanıcı aktif indirme veya motor kurulumunu iptal ettiğinde fırlatılır."""


class DiskWriteError(MebYtdError):
    """Klasör izni veya disk alanı hatası (fallback denenmemelidir)."""


class FfmpegRequiredError(MebYtdError):
    """Video/ses birleştirme veya dönüştürme için FFmpeg eksik/çalışmıyor (fallback denenmemelidir)."""


class FormatNotFoundError(MebYtdError):
    """İstenen video/ses formatı mevcut değil."""


class AuthRequiredError(MebYtdError):
    """YouTube bot koruması, yaş kısıtlaması veya oturum çerezi gerektiriyor."""


class NetworkError(MebYtdError):
    """Ağ veya SSL bağlantı hatası."""


class EngineInstallError(MebYtdError):
    """ChromeDriver, Deno, FFmpeg veya yt-dlp kurulumu başarısız."""


class SubtitleDownloadError(MebYtdError):
    """Altyazı bulunamadı veya YouTube 429 hız sınırına takıldı (video altyazısız indirilebilir)."""
