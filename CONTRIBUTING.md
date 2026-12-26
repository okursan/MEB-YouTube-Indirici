# Katkı Rehberi (CONTRIBUTING)

Bu proje çok yazılımcılı ekip çalışmasına uygun katmanlı mimariyle yapılandırılmıştır.

## Temel Mimari Kurallar

1. **UI ↔ Core İzolasyonu:** `src/meb_ytd/core/` ve `src/meb_ytd/domain/` altındaki hiçbir dosya `tkinter` import edemez.
2. **Thread Güvenliği:** Arka plan iş parçacıkları Tkinter widget'larına doğrudan dokunamaz; yalnızca `EventBus.publish(...)` kullanır.
3. **Yeni Çerez/İstemci Stratejisi:** `core/cookie_providers.py` içindeki `AuthStrategy` protokolünü uygulayıp `build_auth_strategies()` listesine ekleyin.
4. **Hata Sınıflandırması:** Disk dolu, izin hatası veya geçersiz URL gibi ölümcül hataları `domain/exceptions.py` altındaki uygun sınıfla fırlatın ki gereksiz fallback çalışmasın.

## Geliştirme Akışı

```bash
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements-dev.txt

# Kod kalitesi ve tip kontrolü
ruff check src tests
mypy src

# Testler
set PYTHONPATH=src
pytest -v
```

## Pull Request Kontrol Listesi

- [ ] Yeni eklenen veya değiştirilen mantık için `tests/` altında birim test yazıldı.
- [ ] `ruff check`, `mypy` ve `pytest` hatasız geçti.
- [ ] Commit mesajları Conventional Commits (`feat:`, `fix:`, `refactor:`, `test:`, `docs:`) biçiminde.
