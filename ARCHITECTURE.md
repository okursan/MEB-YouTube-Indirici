# Mimari Karar Kayıtları (ARCHITECTURE)

## 1. Katmanlı Mimari & Bağımlılık Yönü

```text
ui (Tkinter + EventBus)
   ↓
core (DownloaderService, EngineManager, FormatParser, CookieProviders, Diagnostics)
   ↓
domain (Modeller & Hata Hiyerarşisi)  ←  infra (HttpClient, SettingsStore, HistoryStore, OsUtils)
```

- **Neden?** İş mantığı tamamen UI'dan ayrıldığı için 100% deterministik birim testleri Tkinter penceresi açmadan milisaniyeler içinde çalışır. İleride CustomTkinter, PySide6 veya CLI arayüzü eklemek için `core/` katmanına dokunmak gerekmez.

## 2. Queue Tabanlı EventBus (Thread-Safety)

Eski tek dosyalı sürümde worker thread içinden `self.kalite_combo.get()` okunması ve `self.format_haritasi` sözlüğünün güncellenmesi yarış durumlarına (race condition) açıktı. v2.0'da tüm arka plan işleri yalnızca `EventBus` üzerinden `queue.Queue`'ya olay yazar; ana UI thread'i bunları `50 ms` aralıklarla tüketir.

## 3. Streaming ZIP İndirme & Atomik Değiştirme

FFmpeg gibi 150 MB+ arşivlerin RAM'de `BytesIO` ile tutulması bellek sıçramalarına yol açıyordu. `HttpClient.download_to_file()` ve `EngineManager.download_and_extract_zip()` doğrudan geçici diske akış (64 KB chunk) ve `shutil.copyfileobj` kullanarak bellek tüketimini sabit ve düşük tutar.

## 4. Portable vs AppData Otomatik Yol Çözümü

`AppPaths.resolve()` çalışma dizininin yazılabilir olup olmadığını test eder. USB bellekte veya Masaüstü'nde tamamen taşınabilir (`Indirilenler/`, `settings.json`, `history.db`) çalışır; `C:\Program Files` gibi korumalı bir dizine kurulursa UAC hatası vermeden `%LOCALAPPDATA%\MebYouTubeIndirici` dizinine geçer.
