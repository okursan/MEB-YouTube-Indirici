# MEB Fatih Ağı Uyumlu YouTube İndirici v2.0

**BilgisayarBilisim.net** topluluğu, öğretmenler ve okul bilişim ortamları için sıfırdan modüler mimariyle yeniden tasarlanmış Windows masaüstü YouTube video/ses indiricisi.

## Öne Çıkan Yenilikler (v2.0)

- **Akıllı Tahta & PowerPoint Uyumlu Profil (H.264 + AAC):** YouTube'un yeni AV1/VP9 akışları yerine akıllı tahtalarda ve PowerPoint sunumlarında sorunsuz açılan MP4 çıktısı üretir.
- **Video Önizleme Kartı:** İndirme öncesi başlık, kanal, süre, küçük resim, tahmini dosya boyutu ve mevcut altyazı dillerini listeler.
- **Oynatma Listesi (Playlist) ve Toplu İndirme Kuyruğu:** Ders serilerini tek bağlantıyla kuyruğa alıp sırayla indirebilirsiniz.
- **Altyazı İndirme & MP4 İçine Gömme:** Türkçe/İngilizce altyazıları `.srt` olarak indirir veya doğrudan videoya gömer.
- **Zaman Aralığı (Klip Kesme):** Videonun tamamı yerine yalnızca istediğiniz `Başlangıç - Bitiş` aralığını indirir (örn. `01:15 - 03:40`).
- **Güvenli SSL & MEB Fatih Ağı Uyumluluğu:** `truststore` ile Windows sistem sertifika deposunu destekler; gerektiğinde MEB SSL Uyumluluk Modu tek tıkla açılıp kapatılabilir.
- **Akıllı 5 Katmanlı Fallback + Tarayıcı Çerezleri:** Çerezsiz istemci -> `web_safari` -> `cookies.txt` -> Edge/Chrome tarayıcı çerezleri -> başsız Chrome (Selenium) sırasıyla çalışır.
- **Düşük Bellekli Motor Yöneticisi:** ChromeDriver, Deno, FFmpeg, FFprobe ve harici `yt-dlp.exe` dosyalarını RAM'i şişirmeden doğrudan diske akış (streaming) yöntemiyle indirir ve atomik olarak yerleştirir.
- **SQLite İndirme Geçmişi & Tekrar İndirme Uyarısı:** Arama yapılabilir yerel geçmiş ve aynı videoyu yanlışlıkla tekrar indirmeyi önleyen kontrol.
- **MEB Ağ & Sistem Tanılayıcı:** Disk alanı, motorlar, Chrome sürümü, SSL/Truststore, YouTube ve GitHub erişimini tek tıkla test eder.
- **Anlık İptal ve Temiz Kapanış:** Devam eden indirmeyi veya motor kurulumunu dilediğiniz anda güvenle iptal edebilirsiniz.

## Hızlı Başlangıç (Windows)

### 1) Tek Tıkla Çalıştırma
ZIP arşivini bir klasöre çıkarın ve **`run.bat`** dosyasına çift tıklayın. Gerekli `.venv` ve paketler otomatik kurulup uygulama açılır.

### 2) Tek Dosyalı `.exe` Derleme
Windows'ta tek dosya `.exe` oluşturmak için **`build_windows.bat`** dosyasını çalıştırın. Önce tüm otomatik testler çalışır, ardından `dist/MEB-YouTube-Indirici-v2.0.exe` üretilir.

### 3) Testleri Çalıştırma
```bat
set PYTHONPATH=src
python -m unittest discover -s tests -v
```
veya `pytest` kuruluysa:
```bat
pytest -v
```

## Klasör Yapısı

```text
src/meb_ytd/
├── main.py                  # Bağımlılık birleştirme (Composition Root)
├── config.py                # Portable / AppData yol çözümü ve sabitler
├── domain/                  # Modeller (models.py) ve özel hatalar (exceptions.py)
├── core/                    # UI bağımsız iş mantığı (downloader, format_parser, cookie_providers, engine_manager, diagnostics)
├── infra/                   # OS/Winreg, streaming HTTP, JSON ayarlar, SQLite geçmiş, logging
└── ui/                      # Thread-safe EventBus, tema paleti ve 4 sekmeli Tkinter arayüzü
```
