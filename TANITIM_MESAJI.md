# MEB Fatih Ağı Uyumlu YouTube İndirici v2.2.1 — Ekran Ekran Forum Tanıtım Metni

> **Ekran Görüntüsü Dosyaları:** Tüm görseller `docs/screenshots/` klasöründe hazır beklemektedir:
> 1. `docs/screenshots/01_indirici_onizleme.png`
> 2. `docs/screenshots/07_coklu_dublaj_secici.png`
> 3. `docs/screenshots/08_coklu_altyazi_secici.png`
> 4. `docs/screenshots/03_playlist_secici.png`
> 5. `docs/screenshots/02_kuyruk_sekmesi.png`
> 6. `docs/screenshots/04_gecmis_sekmesi.png`
> 7. `docs/screenshots/05_ayarlar_tanilama.png`
> 8. `docs/screenshots/06_koyu_tema.png`

---

## 1) BilgisayarBilisim.net Forum Paylaşımı (Hazır BBCode)

> Forum editörüne yapıştırdıktan sonra `[B][EKRAN GÖRÜNTÜSÜ ...][/B]` satırlarının yerine ilgili PNG dosyasını sürükleyip bırakmanız yeterlidir.

```bbcode
[CENTER][SIZE=5][B]MEB Fatih Ağı Uyumlu YouTube İndirici v2.2.1 Yayınlandı![/B][/SIZE]
[I]MP4/MKV Kayıpsız Remux • M4A/WAV/FLAC • Çoklu Dublaj & Çoklu Altyazı Gömme • 429 Altyazı Kurtarma • Gelişmiş Playlist Seçici • Otomatik Güncelleyici[/I][/CENTER]

Merhaba değerli [B]BilgisayarBilisim.net[/B] üyeleri ve öğretmen arkadaşlarım,

Okul ağlarında (MEB Fatih Ağı) ders materyali hazırlarken karşılaşılan SSL sertifika hataları, YouTube bot doğrulaması, akıllı tahtalarda açılmayan yeni nesil AV1/VP9 codec sorunları ve eksik yardımcı motor (FFmpeg/Deno/ChromeDriver) problemlerini tek çatı altında çözen [B]MEB Fatih Ağı Uyumlu YouTube İndirici[/B], genişletilmiş formatlar (MKV/M4A/WAV/FLAC), çoklu dublaj ve MP4/MKV içine çoklu altyazı gömme desteğiyle [B]v2.2.1[/B] sürümüne yükseldi!

Aşağıda programın tüm ekranlarını ve her ekranda yapabileceklerinizi adım adım inceleyebilirsiniz.

[HR][/HR]

[SIZE=4][B]1. Ana İndirici Ekranı — Önizleme, Akıllı Tahta H.264, Çoklu Dublaj, Altyazı & Klip Kesme[/B][/SIZE]

[B][EKRAN GÖRÜNTÜSÜ 1: docs/screenshots/01_indirici_onizleme.png][/B]

[LIST]
[*][B]Canlı Önizleme Kartı:[/B] Bağlantıyı yapıştırıp [I]Önizle / Formatları Getir[/I] dediğinizde videonun küçük resmi, başlığı, kanalı, süresi, mevcut tüm ses/video akışları, [B]dublaj dilleri[/B] ve altyazı özeti anında listelenir. [I]Temizle[/I] butonuyla tek tıkla yeni videoya geçebilirsiniz.
[*][B]Akıllı Tahta & PowerPoint Uyumlu Profil (H.264 + AAC):[/B] İşaretliyken önizlemede H.264 (avc1) akışı otomatik öne alınır. Yine de AV1/VP9 bir akış seçili kalırsa program indirmeden önce diyalog penceresiyle sorar ([I]H.264 eşdeğerini indir / Seçili akışı indir / İptal[/I]).
[*][B]Tekli & Çoklu Ses / Dublaj Dili Seçimi:[/B] Çok dilli YouTube videolarında orijinal sesi, manuel dublajları ve otomatik dublajları gruplayarak sunar (sesli betimleme akışlarını yanlışlıkla seçmez). İster tek bir dublaj dilini (MP4 veya MP3), ister [B]Çift / Çoklu Ses (MP4)[/B] seçeneğiyle birden fazla dublajı aynı MP4 dosyasına gömerek indirebilirsiniz. Farklı dublajlar [I][tr][/I], [I][tr+en][/I] etiketleriyle birbirinin üzerine yazmaz.
[*][B]Seçilebilir Altyazı & MP4 İçine Gömme:[/B] Videodaki manuel, orijinal otomatik ve otomatik çeviri dillerini gruplayarak sunar. Altyazı bulunamazsa veya YouTube hız sınırı (HTTP 429) yaşanırsa indirme kesilmez, video sorunsuz şekilde altyazısız tamamlanır.
[*][B]Zaman Aralığı (Klip Kesme) + 2 Kesim Modu:[/B] 1 saatlik ders videosunun yalnızca istediğiniz bölümünü (örn. [I]01:15 - 03:40[/I]) indirebilirsiniz. [B]Kare-Hassas (H.264)[/B] veya saniyeler süren [B]Hızlı Kesim (Kopya)[/B] modunu seçebilir, çoklu ses izlerini kaybetmeden kesim yapabilirsiniz. Harici altyazılar da klip saatine göre senkron kesilir.
[*][B]Disk Alanı Ön Kontrolü & Anlık İptal:[/B] İndirme başlamadan boş disk alanı yetersizse uyarır; dilediğiniz anda [I]İptal Et[/I] ile işlemi güvenle durdurabilirsiniz.
[/LIST]

[HR][/HR]

[SIZE=4][B]2. Çoklu Ses / Dublaj & Çoklu Altyazı Seçicileri (MP4 / MKV)[/B][/SIZE]

[B][EKRAN GÖRÜNTÜSÜ 2: docs/screenshots/07_coklu_dublaj_secici.png][/B]
[B][EKRAN GÖRÜNTÜSÜ 3: docs/screenshots/08_coklu_altyazi_secici.png][/B]

[LIST]
[*][B]Çoklu Dublaj & 1. Ses Önceliği:[/B] [I]Çoklu Seç...[/I] penceresinde istediğiniz dublaj dillerini (örn. [I]Türkçe + Orijinal İngilizce[/I]) işaretleyip [B]1. Ses İzi (Varsayılan / PowerPoint)[/B] sırasını belirleyebilirsiniz.
[*][B]Aranabilir Çoklu Altyazı Gömme (MP4 & MKV):[/B] Altyazı satırındaki [I]Çoklu Seç...[/I] ile birden fazla altyazı dilini (örn. [I]Türkçe + İngilizce[/I]) seçip [B]MP4[/B] ([I]mov_text[/I]) veya [B]MKV[/B] ([I]srt[/I]) içine gömebilirsiniz. YouTube [I]HTTP 429[/I] engeli yaşansa bile altyazı kurtarma hattı alternatif istemci ve oturum çerezleriyle altyazıları kurtarıp videoya gömer.
[*][B]Genişletilmiş Formatlar:[/B] Video için [B]MP4[/B] ve kayıpsız remux [B]MKV[/B]; ses için [B]MP3, M4A (hızlı kayıpsız AAC), WAV (PCM)[/B] ve [B]FLAC[/B] desteklenir.
[/LIST]

[HR][/HR]

[SIZE=4][B]3. Oynatma Listesi (Playlist) Video Seçici — Toplu veya Video Bazlı Özel Ayarlar[/B][/SIZE]

[B][EKRAN GÖRÜNTÜSÜ 3: docs/screenshots/03_playlist_secici.png][/B]

[LIST]
[*][B]Tekil Videodan Tamamen Bağımsız:[/B] Bir oynatma listesi getirdiğinizde önceki tekil video seçimleriniz listeye sızmaz; liste temiz varsayılanlarla özel seçim penceresinde açılır.
[*][B]Esnek Seçim & Aralık Girişi:[/B] Tek tek kutucuklarla, [I]Tümünü İşaretle / Hiçbiri / Tersine Çevir[/I] ile veya [I]1-5, 8[/I] gibi aralık yazarak istediğiniz dersleri seçin; seçili video sayısı ve toplam süre anlık hesaplanır.
[*][B]Hem Toplu Hem Tekil Özelleştirme:[/B] Aynı liste içindeki bazı videoları [B]1080p H.264 + Çift Ses (Türkçe + Orijinal) + Altyazı Gömülü[/B], bazılarını [B]Sadece Ses (MP3 320 kbps, Türkçe dublaj)[/B], bazılarını ise [B]01:00 - 04:30 arası kırpılmış klip[/B] olarak ayarlayabilirsiniz!
[*][B]3 Uygulama Seçeneği:[/B] [I]Seçili Videoya Uygula[/I], [I]İşaretlilere Uygula (☑)[/I] veya [I]Tüm Listeye Uygula[/I]. Toplu klip uygularken süresi kısa olan videolar otomatik kırpılır/uyarlanır.
[/LIST]

[HR][/HR]

[SIZE=4][B]4. Kalıcı Kuyruk & Toplu İndirme Yönetimi[/B][/SIZE]

[B][EKRAN GÖRÜNTÜSÜ 4: docs/screenshots/02_kuyruk_sekmesi.png][/B]

[LIST]
[*][B]Otomatik Playlist Pano Yakalama & Yapıştır:[/B] Kopyaladığınız YouTube oynatma listesi bağlantısı ([I]playlist?list=...[/I]) doğrudan Kuyruk sekmesindeki adres kutusuna otomatik yerleşir; isterseniz yanındaki [I]Yapıştır[/I] düğmesini veya [I]Enter[/I] tuşunu kullanabilirsiniz.
[*][B]SQLite Kuyruk Kalıcılığı:[/B] Hazırladığınız kuyruk yerel veritabanında saklanır; bilgisayar kapansa bile programı tekrar açtığınızda bekleyen ve yarım kalan videolar tüm dublaj/altyazı/klip ayarlarıyla otomatik geri yüklenir.
[*][B]Öğe Bazlı Görünüm ve Sonradan Düzenleme:[/B] Her videonun Mod, Kalite/Profil ([I][H.264][/I]), [B]Ses/Dublaj[/B], Altyazı ve Klip özeti tabloda görünür. Kuyruktaki herhangi bir videoya çift tıklayarak veya [I]Seçiliyi Düzenle[/I] ile ayarlarını sonradan değiştirebilirsiniz.
[*][B]Sıralama & Tek Tıkla Tekrar Deneme:[/B] [I]Yukarı ▲ / Aşağı ▼[/I] düğmeleriyle acil dersleri öne alabilir, ağ kesintisi sonucu başarısız olanları [I]Hatalıları Tekrar Dene[/I] ile taze oturumla yeniden başlatabilirsiniz.
[/LIST]

[HR][/HR]

[SIZE=4][B]5. Aranabilir İndirme Geçmişi & Dosyaya Hızlı Erişim[/B][/SIZE]

[B][EKRAN GÖRÜNTÜSÜ 5: docs/screenshots/04_gecmis_sekmesi.png][/B]

[LIST]
[*][B]Anlık Arama & Video ID Tekrar Koruması:[/B] İndirdiğiniz tüm ders videolarını başlık, URL veya moda göre anında arayabilirsiniz. Aynı videoyu [I]youtu.be[/I], [I]shorts[/I] veya zaman damgalı farklı bir linkle tekrar indirmeye çalışırsanız program sizi uyarır.
[*][B]Doğrudan Aç & Klasörde Göster:[/B] Geçmiş satırına çift tıklayarak (veya [I]Dosyayı Aç[/I] ile) videoyu doğrudan oynatabilir, [I]Klasörde Göster[/I] ile Windows Gezgini'nde dosyayı seçili açabilir, [I]Seçili URL'yi İndiriciye Aktar[/I] ile tekrar indirebilirsiniz.
[/LIST]

[HR][/HR]

[SIZE=4][B]6. MEB Fatih Ağı Ayarları, Varsayılan Dublaj, Otomatik Güncelleyici & Sistem Tanılayıcı[/B][/SIZE]

[B][EKRAN GÖRÜNTÜSÜ 6: docs/screenshots/05_ayarlar_tanilama.png][/B]

[LIST]
[*][B]MEB SSL, Okul Proxy, Hız Limiti & Varsayılan Dublaj:[/B] Windows sistem sertifika deposu ([I]truststore[/I]) ve tek tık [I]MEB SSL Uyumluluk Modu[/I] bir arada. Okul internetini kilitlememek için hız limiti ([I]500 KB/s – 10 MB/s[/I]), opsiyonel kurum proxy'si ve tüm indirmeler için [B]Varsayılan Ses / Dublaj[/B] tercihi ([I]Orijinal, Türkçe, Çift Ses tr+orig[/I] vb.) tanımlayabilirsiniz.
[*][B]Otomatik Program Güncelleyici (GitHub Releases):[/B] Açılışta sessizce veya [I]Program Güncellemesini Denetle[/I] düğmesiyle yeni sürümü kontrol eder; güncelleme varsa size sorar. [I]Evet[/I] derseniz yeni [I].exe[/I] SHA-256 ile doğrulanıp otomatik güncellenir, [I]Hayır[/I] derseniz mevcut sürümle kesintisiz devam edersiniz.
[*][B]Canlı Motor Sürüm Takibi & Tek Tık Güncelleme:[/B] [I]ChromeDriver, Deno, FFmpeg, FFprobe[/I] ve harici [I]yt-dlp.exe[/I] (SHA-256 doğrulamalı) için hem [B]Kurulu Sürüm[/B] hem [B]İnternetteki Güncel Sürüm[/B] açılışta 1 kez arka planda sessizce kontrol edilir. İstediğiniz zaman [I]Sürümleri Sorgula[/I] ile kontrol edip [I]Güncel Olmayanları Güncelle[/I] düğmesiyle tümünü tek tıkla güncelleyebilirsiniz.
[*][B]Akıllı Fallback Zinciri:[/B] Çerezsiz → [I]web_safari[/I] → [I]cookies.txt[/I] → Edge/Chrome çerezleri → önbellekli Selenium → güncel harici [I]yt-dlp.exe[/I] sırasıyla çalışır.
[*][B]MEB Ağ & Sistem Tanılayıcı:[/B] Disk alanı, motorlar, kurulu Chrome sürümü, SSL/Truststore, YouTube ve GitHub erişimini tek tıkla test edip çözüm önerisi sunar.
[/LIST]

[HR][/HR]

[SIZE=4][B]7. Göz Yormayan Koyu Tema (Dark Mode) & Yüksek DPI Desteği[/B][/SIZE]

[B][EKRAN GÖRÜNTÜSÜ 7: docs/screenshots/06_koyu_tema.png][/B]

[LIST]
[*][B]Aydınlık & Koyu Tema:[/B] Ayarlar sekmesinden tek tıkla Koyu Tema'ya geçebilirsiniz; tüm butonlar, açılır listeler ve işlem kayıtları yüksek kontrastla anında güncellenir.
[*][B]Yüksek DPI & Taşınabilir (Portable) Yapı:[/B] Akıllı tahtalarda net görüntü sunar; USB bellekte tamamen taşınabilir çalışır, [I]Program Files[/I] gibi korumalı klasöre konursa otomatik [I]%LOCALAPPDATA%[/I] dizinine geçer.
[/LIST]

[HR][/HR]

[SIZE=4][B]Kurulum ve Çalıştırma (Windows)[/B][/SIZE]
[LIST=1]
[*]Arşivi bir klasöre çıkarın ve [B]run.bat[/B] dosyasına çift tıklayın (Python 3.10+ varsa gerekli kütüphaneleri otomatik kurup uygulamayı açar).
[*]Kendi tek dosyalı [B].exe[/B] dosyanızı derlemek isterseniz [B]build_windows.bat[/B] dosyasını çalıştırabilirsiniz (önce tüm otomatik testleri çalıştırır, ardından ikonlu ve sürüm bilgili [I]MEB-YouTube-Indirici-v2.2.1.exe[/I] dosyasını üretir).
[/LIST]

Tüm [B]BilgisayarBilisim.net[/B] ailesine ve öğretmen arkadaşlarımıza faydalı olması dileğiyle; görüş, öneri ve geri bildirimlerinizi bekliyorum!
```

---

## 2) GitHub / Modern Forumlar İçin Hazır Markdown Paylaşımı

# MEB Fatih Ağı Uyumlu YouTube İndirici v2.2.1 — Ekran Ekran Tanıtım

Okul ağlarında (**MEB Fatih Ağı**) ders materyali hazırlarken yaşanan SSL sertifika hataları, YouTube bot doğrulaması, akıllı tahtalarda açılmayan AV1/VP9 video codec problemleri ve eksik motor sorunlarını çözen **MEB Fatih Ağı Uyumlu YouTube İndirici**, genişletilmiş formatlar (**MP4, MKV, MP3, M4A, WAV, FLAC**), çoklu dublaj ve MP4/MKV içine çoklu altyazı gömme desteğiyle **v2.2.1** sürümüne yükseldi!

---

### 1. Ana İndirici Ekranı — Önizleme, Akıllı Tahta H.264, Çoklu Dublaj, Altyazı & Klip Kesme

![Ana İndirici Ekranı](docs/screenshots/01_indirici_onizleme.png)

- **Canlı Video Önizleme:** Küçük resim, başlık, kanal, süre, tahmini boyutlu akış listesi, **dublaj dilleri** ve altyazı özetini indirme öncesi gösterir. **Temizle** düğmesiyle tek tıkla yeni videoya geçilebilir.
- **Akıllı Tahta / PowerPoint Uyumlu Profil (H.264 + AAC):** Önizlemede H.264 (`avc1`) akışını otomatik öne alır; uyumsuz (AV1/VP9) akış seçili kalırsa indirme öncesi diyalog kutusuyla tercihinizi sorar.
- **Tekli ve Çoklu Ses / Dublaj Seçimi (MP4 & MP3):** Çok dilli videolarda orijinal sesi, manuel dublajları ve otomatik dublajları ayırır. Tek dublaj (MP4/MP3) ya da tek MP4 içine birden fazla dublaj izi gömerek indirme yapar; farklı dublajlar `[tr]`, `[tr+en]` etiketleriyle çakışmadan kaydedilir.
- **Seçilebilir Altyazı & MP4 Gömme:** Manuel, orijinal otomatik ve otomatik çeviri dillerini gruplar; altyazı yoksa veya HTTP 429 hız sınırı yaşanırsa video altyazısız sorunsuz tamamlanır.
- **Klip Kesme (Kare-Hassas H.264 / Hızlı Kesim):** Yalnızca istediğiniz dakika aralığını çoklu ses izlerini koruyarak indirir, video süresini aşan aralıklarda uyarır ve harici altyazıları klip saatine göre senkron keser.

---

### 2. Çoklu Ses / Dublaj & Çoklu Altyazı Seçicileri (MP4 / MKV)

![Çoklu Ses ve Dublaj Seçici](docs/screenshots/07_coklu_dublaj_secici.png)

![Çoklu Altyazı Seçici](docs/screenshots/08_coklu_altyazi_secici.png)

- **Çoklu Dublaj:** **Çoklu Seç...** penceresinden dilediğiniz dilleri işaretleyip **1. Ses İzi (Varsayılan / PowerPoint)** önceliğini belirleyebilirsiniz.
- **Çoklu Altyazı (MP4 & MKV):** Dil arama kutulu **Çoklu Seç...** ile birden fazla altyazı dilini seçip **MP4 (`mov_text`)** veya **MKV (`srt`)** içine gömebilirsiniz; YouTube `HTTP 429` durumunda kurtarma hattı otomatik devreye girer.
- **Genişletilmiş Formatlar:** **MP4**, kayıpsız remux **MKV**, **MP3**, hızlı kayıpsız **M4A**, **WAV (PCM)** ve **FLAC**.

---

### 3. Oynatma Listesi (Playlist) Seçici — Toplu & Video Bazlı Özel Ayarlar

![Oynatma Listesi Seçici](docs/screenshots/03_playlist_secici.png)

- **Tekil Videodan Tamamen Bağımsız:** Liste açıldığında önceki tekil video ayarları listeye sızmaz; her zaman temiz varsayılanlarla açılır.
- **Esnek Seçim & Aralık Girişi:** `1-5, 8` gibi aralıklarla veya tek tıkla seçim yapıp seçili video sayısı ve toplam süreyi anlık görebilirsiniz.
- **Toplu veya Tek Tek Özelleştirme:** Aynı listede bazı videoları **1080p H.264 + Çift Ses (`tr+orig`) + Altyazılı**, bazılarını **MP3 (320 kbps, Türkçe dublaj)**, bazılarını **belirli dakikalar arası klip** yapabilirsiniz (*Seçili Videoya Uygula / İşaretlilere Uygula / Tüm Listeye Uygula*).

---

### 4. Kalıcı Kuyruk & Toplu İndirme Yönetimi

![Kuyruk ve Playlist Sekmesi](docs/screenshots/02_kuyruk_sekmesi.png)

- **Otomatik Playlist Pano Yakalama & Yapıştır:** Panoya kopyalanan oynatma listesi bağlantısı doğrudan Kuyruk adres kutusuna otomatik aktarılır; yanında tek tık **Yapıştır** düğmesi ve `Enter` desteği bulunur.
- **SQLite Kuyruk Kalıcılığı:** Program kapansa bile bekleyen ve yarım kalan kuyruk öğeleri tüm dublaj/altyazı/klip ayarlarıyla açılışta otomatik geri yüklenir.
- **Öğe Bazlı Özet & Düzenleme:** Her videonun `[H.264]` profili, **ses/dublaj**, altyazı ve klip özeti tabloda görünür; satıra çift tıklayarak veya **Seçiliyi Düzenle** ile sonradan değiştirilebilir.
- **Sıralama & Hatalıları Tekrar Dene:** `Yukarı ▲ / Aşağı ▼` ile sırayı düzenleyip hatalı videoları tek tıkla taze oturumla yeniden başlatabilirsiniz.

---

### 5. Aranabilir İndirme Geçmişi & Hızlı Dosya Erişimi

![İndirme Geçmişi Sekmesi](docs/screenshots/04_gecmis_sekmesi.png)

- **Anlık Arama & Video ID Koruması:** Aynı videoyu farklı URL biçimleriyle (`youtu.be`, `shorts`, `?t=...`) tekrar indirmeye çalışırsanız uyarır.
- **Dosyayı Aç & Klasörde Göster:** Satıra çift tıklayarak videoyu doğrudan açabilir veya Windows Gezgini'nde seçili olarak gösterebilirsiniz.

---

### 6. MEB Fatih Ağı Ayarları, Varsayılan Dublaj, Motor & Program Güncelleyici

![Ayarlar ve Tanılama Sekmesi](docs/screenshots/05_ayarlar_tanilama.png)

- **MEB SSL, Okul Proxy, Hız Limiti & Varsayılan Dublaj:** `truststore` + MEB SSL Uyumluluk Modu, opsiyonel kurum proxy'si, `500 KB/s – 10 MB/s` indirme hız limiti ve **Varsayılan Ses / Dublaj** tercihi.
- **Otomatik Program Güncelleyici (GitHub Releases):** Açılışta veya **Program Güncellemesini Denetle** düğmesiyle yeni sürümü denetler; onaylarsanız SHA-256 doğrulamalı yeni `.exe`'yi indirip otomatik günceller (*Hayır* derseniz mevcut sürümle devam eder).
- **Kurulu & Güncel Motor Sürüm Karşılaştırması:** 5 yardımcı motorun (`ChromeDriver`, `Deno`, `FFmpeg`, `FFprobe`, SHA-256 doğrulamalı `yt-dlp.exe`) hem kurulu hem internetteki güncel sürümünü açılışta 1 kez kontrol eder; **Sürümleri Sorgula** ve **Güncel Olmayanları Güncelle** ile tek tıkla güncel tutar.
- **Tek Tık MEB Ağ Tanılayıcı:** Disk, motorlar, Chrome, SSL/Truststore, YouTube ve GitHub erişimini anında raporlar.

---

### 7. Koyu Tema (Dark Mode)

![Koyu Tema Görünümü](docs/screenshots/06_koyu_tema.png)

- Ayarlar sekmesinden tek tıkla **Aydınlık / Koyu Tema** geçişi, yüksek DPI (Akıllı Tahta) desteği ve USB bellekte tamamen taşınabilir (Portable) çalışma.

---

## 3) Kısa Duyuru (WhatsApp / Telegram / Sosyal Medya)

🎬 **MEB Fatih Ağı Uyumlu YouTube İndirici v2.2.1 Yayında!**

Öğretmenler ve akıllı tahtalar için ücretsiz Windows aracımız büyük v2.2 güncellemesiyle yenilendi:
✅ **Genişletilmiş Formatlar:** Video için **MP4** ve kayıpsız remux **MKV**; ses için **MP3, M4A, WAV, FLAC**
✅ **Çoklu Altyazı Seçimi & MP4/MKV Gömme + 429 Kurtarma:** Aynı videoya birden fazla altyazı dili gömme ve YouTube 429 kurtarma hattı
✅ **Tekli & Çoklu Ses / Dublaj Dili Seçimi:** Tek dublaj veya aynı MP4/MKV içine birden fazla dublaj izi gömme (VLC / Akıllı Tahta'da anında dil geçişi!)
✅ **Akıllı Tahta / PowerPoint Uyumlu MP4 (H.264 + AAC)** + uyumsuzluk seçim diyalogu
✅ **Gelişmiş Playlist Seçici:** Toplu veya video bazlı ayrı format, kalite, dublaj, çoklu altyazı ve klip aralığı
✅ **Kalıcı Kuyruk (SQLite):** Sıralama, sonradan düzenleme ve tek tık *Hatalıları Tekrar Dene*
✅ **Otomatik Program & Motor Güncelleyici:** Yeni sürüm adıyla SHA-256 doğrulamalı güncelleme
✅ **Okul Proxy, İndirme Hız Limiti, Geçmişten Dosya Açma, Koyu Tema & MEB Ağ Tanılayıcı**

Arşivi çıkarıp `run.bat` dosyasına tıklamanız yeterli. Tüm BilgisayarBilisim.net topluluğuna hayırlı olsun!
