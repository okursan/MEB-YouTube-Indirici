"""Sürüm notları kaydı ve sürüm başı tek seferlik yenilik kontrol yardımcıları."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class ReleaseNote:
    """Tek bir uygulama sürümünün kullanıcıya gösterilen yenilik özetini tutar."""

    version: str
    title: str
    highlights: tuple[str, ...]


def _normalize_version(version: str) -> str:
    cleaned = (version or "").strip()
    if cleaned.lower().startswith("v") and len(cleaned) > 1 and cleaned[1].isdigit():
        return cleaned[1:]
    return cleaned


RELEASE_NOTES: dict[str, ReleaseNote] = {
    "2.2.4": ReleaseNote(
        version="2.2.4",
        title="Eski Windows 10 (1607 LTSB) FFmpeg Uyumluluğu ve Otomatik Onarım",
        highlights=(
            "Windows 10 Enterprise 2016 LTSB (Sürüm 1607 / Derleme 14393) ve 1703 öncesi sistemlerde güncel FFmpeg'in 'SetThreadDescription giriş noktası bulunamadı' hatasıyla açılmaması giderildi; uyumlu FFmpeg 7.1.1 otomatik seçilir ve güncelleme sırasında ezilmez.",
            "Güncel Windows sürümlerinde dahi indirilen ffmpeg.exe/ffprobe.exe çalıştırma testinden geçemezse otomatik olarak uyumlu FFmpeg 7.1.1 derlemesine geçiş yapılır.",
            "Windows'ta sistem hata modu (SetErrorMode) etkinleştirilerek çalışmayan eski ikililerin kilitlenen 'Giriş Noktası Bulunamadı' penceresi fırlatması önlendi.",
            "Açılış kontrolü, 'FFmpeg Motoru Eksik veya Çalışmıyor → Evet' onarımı ve Ayarlar & Tanılama sekmesi yalnızca dosya boyutuna değil gerçek çalışabilirlik testine bakacak şekilde güncellendi; tanılamaya Windows sürüm/derleme bilgisi eklendi.",
        ),
    ),
    "2.2.3": ReleaseNote(
        version="2.2.3",
        title="Kararlılık ve Güvenlik Paketi",
        highlights=(
            "Otomatik uygulama güncellemesi penceresiz Windows EXE'de güvenilir çalışacak şekilde düzeltildi; EXE ve yt-dlp.exe için sıkı SHA-256 bütünlük doğrulaması eklendi.",
            "Selenium çerez alımındaki oturum hataları (expiry=None çökmesi, boş çerez ve arka planda açık kalan Chrome) giderildi.",
            "MEB SSL Uyumluluk Modu kapatıldığında sertifika doğrulamasının gerçekten geri açılması ve tanılama ekranının doğru durum göstermesi sağlandı.",
            "Klip kesme + 429 altyazı kurtarma zaman senkronu, M4A bit hızı, alt klasörlü dosya adı şablonları ve harici yt-dlp.exe altyazı kurtarması iyileştirildi.",
            "Geçmiş ve kuyruk veritabanına WAL modu eklendi; Türkçe karakterlerde (İ/ı/Ş/Ğ/Ü/Ö/Ç) büyük-küçük harf duyarsız geçmiş araması düzeltildi.",
            "Adında virgül (,) bulunan videolarda 'Klasörde Göster' hatası giderildi; arayüz kararlılığı, fare tekerleği kaydırma ve açılış hata ekranı eklendi.",
        ),
    ),
    "2.2.2": ReleaseNote(
        version="2.2.2",
        title="FFmpeg Güvenliği ve Sessiz Video Önlemi",
        highlights=(
            "Eksik veya bozuk FFmpeg nedeniyle videoların sessiz inmesi önlendi; indirme öncesi otomatik FFmpeg kontrolü ve tek tık kurulum önerisi eklendi.",
            "MP4 indirmelerde uyumluluk için AAC ses akışı önceliklendirildi; harici yt-dlp.exe hız/ETA ve UTF-8 desteği iyileştirildi.",
        ),
    ),
    "2.2.1": ReleaseNote(
        version="2.2.1",
        title="EXE Paketleme ve CRLF Düzeltmesi",
        highlights=(
            "PyInstaller EXE içinde Selenium modül eksikliği giderildi.",
            "run.bat ve build_windows.bat dosyaları için Windows CRLF satır sonu zorunluluğu (.gitattributes) eklendi.",
        ),
    ),
}


def get_release_note(version: str) -> ReleaseNote | None:
    """Verilen sürüm numarasına ait sürüm notunu döndürür; yoksa None döner."""
    norm = _normalize_version(version)
    if not norm:
        return None
    return RELEASE_NOTES.get(norm)


def should_show_release_notes(current_version: str, last_seen_version: str) -> bool:
    """Geçerli sürüm için yenilik penceresinin otomatik açılıp açılmayacağını döndürür."""
    norm_current = _normalize_version(current_version)
    if not norm_current:
        return False
    if norm_current == _normalize_version(last_seen_version):
        return False
    return get_release_note(norm_current) is not None


def format_release_note_text(note: ReleaseNote) -> str:
    """Sürüm notunu okunabilir madde işaretli düz metne dönüştürür."""
    header = f"Sürüm v{note.version} — {note.title}"
    bullets = "\n".join(f"•  {item}" for item in note.highlights)
    return f"{header}\n\n{bullets}" if bullets else header
