# MEB Fatih Ağı Uyumlu YouTube İndirici v2.2.2

![Sürüm](https://img.shields.io/badge/s%C3%BCr%C3%BCm-v2.2.2-1D4ED8)
![Platform](https://img.shields.io/badge/platform-Windows%2010%2F11-0F172A)
![Python](https://img.shields.io/badge/python-3.10%2B-15803D)
![Mimari](https://img.shields.io/badge/mimari-Katmanl%C4%B1%20%26%20Thread--Safe-C2410C)

**BilgisayarBilisim.net** topluluğu, öğretmenler ve okul bilişim ortamları için sıfırdan modüler mimariyle tasarlanmış; **MEB Fatih Ağı** ve **Akıllı Tahta (H.264 + AAC)** uyumlu Windows masaüstü YouTube video/ses indiricisidir.

---

## Öne Çıkan Özellikler

- **Genişletilmiş Video & Ses Formatları + Kayıpsız Remux:** Video için **MP4** (Standart / Akıllı Tahta H.264) ve **MKV** (kayıpsız remux, çoklu ses/altyazı dostu); ses için **MP3**, **M4A** (yeniden kodlamasız hızlı AAC remux), **WAV** (kayıpsız PCM / ses düzenleme) ve **FLAC** (kayıpsız arşiv) desteği — hem tekil hem oynatma listesi ve kuyruk indirmelerinde!
- **Akıllı Tahta & PowerPoint Uyumlu Profil (H.264 + AAC):** MP4 modunda önizlemede H.264 (`avc1`) akışını otomatik öne alır; uyumsuz AV1/VP9 akışı seçili kalırsa indirme öncesi diyalog kutusuyla tercihinizi sorar (MKV kayıpsız remux modunda gereksiz uyarı çıkarmaz).
- **Canlı Video Önizleme Kartı:** Küçük resim, başlık, kanal, süre, tahmini boyutlu akış listesi, mevcut dublaj dilleri ve gruplanmış altyazı özetini indirme öncesi gösterir.
- **Tekli ve Çoklu Ses / Dublaj Dili Seçimi (MP4/MKV & Ses):** Çok dilli YouTube videolarında orijinal dil, manuel dublaj ve yapay zeka otomatik dublajları otomatik ayırır (sesli betimleme akışlarını yanlışlıkla seçmez). İster **tek dublaj**, ister **`Çoklu Seç...`** diyaloğuyla **aynı MP4 veya MKV dosyasına birden fazla dublaj izi** (ör. *1. Ses: Türkçe Dublaj + 2. Ses: Orijinal İngilizce*) gömerek indirebilirsiniz; aynı videonun farklı dublajları `[tr]`, `[tr+en]` etiketleriyle birbirinin üzerine yazmaz.
- **Çoklu Altyazı Seçimi, 429 Kurtarma & MP4/MKV İçine Çoklu Gömme:** Aranabilir **`Çoklu Seç...`** diyaloğuyla hem tekil hem oynatma listesinde birden fazla altyazı dili (ör. *Türkçe + İngilizce*) seçip **MP4 (`mov_text`) veya MKV (`srt`)** içine ISO 639-2 dil etiketleriyle gömebilirsiniz. İlk denemede YouTube `HTTP 429` hız sınırı yaşanırsa videoyu baştan indirmeden `android`/`web_safari`/oturum çerezi (Selenium) ve harici `yt-dlp.exe` ile yalnızca altyazıları kurtarıp çoklu ses izlerini bozmadan videoya gömer.
- **Gelişmiş Oynatma Listesi (Playlist) Seçici:** Tekil video ayarlarından tamamen bağımsız açılır; aralık girişi (`1-5, 8`) ile seçim yapabilir, **toplu** (*Tüm Listeye / İşaretlilere Uygula*) veya **video bazlı** ayrı format (`MP4/MKV/MP3/M4A/WAV/FLAC`), kalite, H.264 profili, **tekli/çoklu dublaj dili**, **çoklu altyazı** ve klip aralığı atayabilirsiniz.
- **Kalıcı Kuyruk (SQLite) & Sıralama:** Uygulama kapansa bile kuyruk tüm format, dublaj, altyazı ve klip ayarlarıyla saklanıp açılışta geri yüklenir; otomatik playlist pano yakalama, `Yapıştır` düğmesi, `Yukarı ▲ / Aşağı ▼` sıralama, çift tıkla sonradan düzenleme ve tek tıkla *Hatalıları Tekrar Dene* içerir.
- **Zaman Aralığı (Klip Kesme) & 2 Kesim Modu:** **Kare-Hassas (H.264)** veya saniyeler süren **Hızlı Kesim (Kopya)** (`-c copy`), MP4/MKV/MP3/M4A/WAV/FLAC destekli ve çoklu ses/altyazı izlerini koruyan FFmpeg kesimi (`-map 0:a?`), video süresi aşım uyarısı ve klip saatine senkron kesilen harici altyazılar.
- **Otomatik Program Güncelleyici (GitHub Releases):** Açılışta veya Ayarlar'dan tek tıkla yeni uygulama sürümünü kontrol eder; güncelleme varsa onayınızla SHA-256 doğrulamalı yeni `.exe`'yi indirip uygulamayı otomatik günceller (Hayır derseniz mevcut sürümle devam eder).
- **Otomatik Motor Sürüm Takibi & Tek Tık Güncelleme:** `ChromeDriver`, `Deno`, `FFmpeg`, `FFprobe` ve SHA-256 doğrulamalı harici `yt-dlp.exe` için hem **Kurulu Sürüm** hem **Güncel Sürüm** açılışta 1 kez kontrol edilir; tek tıkla sorgulanıp güncellenebilir.
- **MEB Fatih Ağı Uyumu, Okul Proxy & Hız Limiti:** `truststore` sistem sertifika deposu + MEB SSL Uyumluluk Modu, 5+1 katmanlı akıllı fallback, opsiyonel kurum proxy'si ve `500 KB/s – 10 MB/s` hız sınırı.
- **Aranabilir SQLite Geçmiş & Hızlı Dosya Erişimi:** Video ID bazlı tekrar indirme uyarısı, çift tıkla **Dosyayı Aç** ve Windows Gezgini'nde seçili açan **Klasörde Göster**.
- **Aydınlık / Koyu Tema, Yüksek DPI & Taşınabilir (Portable) Yapı:** USB bellekte taşınabilir çalışır; `Program Files` gibi korumalı dizinlerde otomatik `%LOCALAPPDATA%` dizinine geçer.

---

## Ekran Ekran Uygulama Tanıtımı

### 1. Ana İndirici — Önizleme, Akıllı Tahta H.264, Çoklu Dublaj, Altyazı & Klip Kesme

![Ana İndirici Ekranı](docs/screenshots/01_indirici_onizleme.png)

- Bağlantıyı yapıştırıp **Önizle / Formatları Getir** dediğinizde video bilgileri, akışlar, mevcut **dublaj dilleri** ve altyazılar listelenir; **Temizle** ile tek tıkla sıfırlanır.
- **Ses / Dublaj** kutusundan ister tek bir dublaj dilini (MP4 veya MP3), ister **Çift / Çoklu Ses (MP4)** seçeneğini seçebilirsiniz.
- İndirme öncesi hedef sürücüde boş disk alanı yetersizse otomatik ön uyarı verir.

---

### 2. Çoklu Ses / Dublaj ve Çoklu Altyazı Seçicileri (MP4 / MKV)

![Çoklu Ses ve Dublaj Seçici](docs/screenshots/07_coklu_dublaj_secici.png)

![Çoklu Altyazı Seçici](docs/screenshots/08_coklu_altyazi_secici.png)

- **Çoklu Ses / Dublaj (`Çoklu Seç...`):** Videodaki dilediğiniz ses/dublaj dillerini işaretleyip **1. Ses İzi (Varsayılan / PowerPoint)** önceliğini belirleyebilirsiniz.
- **Çoklu Altyazı (`Çoklu Seç...`):** Dil arama kutusuyla birden fazla altyazı dilini (ör. *Türkçe + İngilizce*) işaretleyip **MP4 (`mov_text`) veya MKV (`srt`)** içine çoklu iz olarak gömebilirsiniz.

---

### 3. Oynatma Listesi Seçici — Toplu ve Video Bazlı Özel Ayarlar

![Oynatma Listesi Seçici](docs/screenshots/03_playlist_secici.png)

- Tekil video sekmesindeki eski seçimler listeye sızmaz; her zaman temiz uygulama varsayılanlarıyla açılır.
- Aynı liste içinde bazı videoları **MP4 1080p H.264**, bazılarını **MKV Kayıpsız Remux + Çift Ses (`tr+en`) + Çoklu Altyazı (`tr,en`)**, bazılarını **FLAC / WAV / M4A / MP3**, bazılarını ise **belirli dakikalar arası kırpılmış klip** olarak ayarlayabilirsiniz.

---

### 4. Kalıcı Kuyruk & Toplu İndirme Yönetimi

![Kuyruk ve Playlist Sekmesi](docs/screenshots/02_kuyruk_sekmesi.png)

- Panoya kopyalanan playlist bağlantıları (`playlist?list=...`) otomatik algılanır; dilerseniz **Yapıştır** düğmesi veya `Enter` ile hemen yükleyebilirsiniz.
- Her videonun `[H.264]` profili, **ses/dublaj (`Ses:tr+orig(Çoklu)`)**, altyazı ve klip özeti tabloda görünür; satıra çift tıklayarak veya **Seçiliyi Düzenle** ile ayarlar sonradan değiştirilebilir.

---

### 5. Aranabilir İndirme Geçmişi & Dosyaya Hızlı Erişim

![İndirme Geçmişi Sekmesi](docs/screenshots/04_gecmis_sekmesi.png)

- Başlık, URL veya moda göre anlık arama yapar; `youtu.be`, `shorts` veya `?t=...` gibi farklı link biçimlerinde dahi aynı videoyu yakalar.
- Çift tık / **Dosyayı Aç** ile doğrudan oynatabilir veya **Klasörde Göster** ile dosyayı Windows Gezgini'nde seçili açabilirsiniz.

---

### 6. MEB Fatih Ağı Ayarları, Varsayılan Dublaj, Motor & Program Güncellemesi

![Ayarlar ve Tanılama Sekmesi](docs/screenshots/05_ayarlar_tanilama.png)

- **Varsayılan Format & Ses / Dublaj Politikası:** Tüm yeni tekil ve oynatma listesi indirmeleri için varsayılan çıktı formatını (`MP4`, `MKV`, `MP3`, `M4A`, `WAV`, `FLAC`) ve varsayılan dublaj dilini (*Orijinal*, *Türkçe*, *Çift Ses `tr+orig`* vb.) tanımlayabilirsiniz.
- **Otomatik Program Güncellemesi:** Açılışta 1 kez sessizce veya **Program Güncellemesini Denetle** düğmesiyle GitHub Releases üzerinden yeni sürümü kontrol eder; onay verirseniz SHA-256 doğrulamasıyla indirip uygulamayı otomatik güncelleyip yeniden başlatır.
- **Yardımcı Motor Yönetimi:** 5 zorunlu motorun kurulu ve internetteki güncel sürümlerini GitHub API hız sınırına takılmadan karşılaştırır; **Sürümleri Sorgula** ve **Güncel Olmayanları Güncelle** düğmeleriyle tek tıkla güncel tutar.
- **MEB Ağ & Sistem Tanılayıcı:** Boş disk alanı, motorlar, Google Chrome, Windows sertifika deposu (`truststore`), YouTube ve GitHub erişimini tek tıkla test eder.

---

### 7. Koyu Tema (Dark Mode)

![Koyu Tema Görünümü](docs/screenshots/06_koyu_tema.png)

- Ayarlar sekmesinden tek tıkla yüksek kontrastlı **Koyu Tema** görünümüne geçilebilir.

---

## Hızlı Başlangıç (Windows)

### 1) Tek Tıkla Çalıştırma
Depoyu indirin veya ZIP arşivini bir klasöre çıkarın ve **`run.bat`** dosyasına çift tıklayın. Gerekli `.venv` ve Python kütüphaneleri otomatik kurulup uygulama başlatılır.

### 2) Tek Dosyalı `.exe` Derleme
Windows'ta ikonlu ve sürüm bilgili tek dosya `.exe` üretmek için **`build_windows.bat`** dosyasını çalıştırın. Önce tüm otomatik testler çalışır, ardından `dist/MEB-YouTube-Indirici-v*.exe` oluşturulur.

### 3) Geliştirici Komutları (Test, Lint ve Tip Kontrolü)
```bat
set PYTHONPATH=src
ruff check src tests
mypy src
pytest -v
```

---

## Klasör Yapısı & Mimari

Mimari tasarım kararları için [ARCHITECTURE.md](ARCHITECTURE.md), katkı kuralları için [CONTRIBUTING.md](CONTRIBUTING.md) dosyasına bakabilirsiniz.

```text
src/meb_ytd/
├── main.py                  # Bağımlılık birleştirme (Composition Root)
├── config.py                # Portable / AppData yol çözümü, asset ve sürüm yardımcıları
├── assets/                  # Çok çözünürlüklü Windows uygulama ikonu (app.ico)
├── domain/                  # Tip güvenli modeller (models.py) ve hata hiyerarşisi (exceptions.py)
├── core/                    # UI bağımsız iş mantığı (downloader, format_parser, cookie_providers, engine_manager, diagnostics)
├── infra/                   # OS/Winreg, streaming HTTP, JSON ayarlar, SQLite geçmiş & kuyruk, logging
└── ui/                      # Thread-safe EventBus, tema paleti, Çoklu Dublaj & Playlist Seçicileri, modüler sekmeler (tabs/)
```
