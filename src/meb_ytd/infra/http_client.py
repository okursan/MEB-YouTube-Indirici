"""SSL/Truststore destekli, akış (streaming) tabanlı güvenli HTTP istemcisi."""

from __future__ import annotations

import contextlib
import hashlib
import json
import ssl
import threading
import urllib.error
import urllib.request
from collections.abc import Callable
from pathlib import Path
from urllib.parse import urlparse

from meb_ytd.domain.exceptions import DownloadCancelledError, NetworkError

ProgressCallback = Callable[[float, int, int], None]

DEFAULT_USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/134.0.0.0 Safari/537.36"
)


def _validate_http_url(url: str) -> str:
    """Yalnızca http ve https şemalı geçerli URL'lere izin verir."""
    parsed = urlparse((url or "").strip())
    if parsed.scheme.lower() not in {"http", "https"} or not parsed.netloc:
        raise NetworkError(f"Desteklenmeyen URL şeması veya geçersiz adres: {url}")
    return url


def build_ssl_context(ignore_ssl_errors: bool = True) -> ssl.SSLContext:
    """
    SSL bağlamı oluşturur:
    - ignore_ssl_errors=False ise önce Windows sistem sertifika deposunu kullanan
      `truststore` (MEB kök sertifikası yüklüyse otomatik tanır) denenir.
    - ignore_ssl_errors=True ise MEB Fatih Ağı uyumluluğu için doğrulanmamış bağlam döner.
    """
    if ignore_ssl_errors:
        return ssl._create_unverified_context()

    try:
        import truststore

        return truststore.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    except Exception:
        return ssl.create_default_context()


def configure_global_ssl(ignore_ssl_errors: bool) -> str:
    """
    Opsiyonel olarak Python varsayılan SSL davranışını yapılandırır.
    Kullanıcıya hangi modun aktif olduğunu açıklayan kısa bilgi döndürür.
    """
    if ignore_ssl_errors:
        with contextlib.suppress(Exception):
            import truststore

            truststore.extract_from_ssl()
        ssl._create_default_https_context = ssl._create_unverified_context  # type: ignore[assignment]
        return "MEB SSL Uyumluluk Modu (sertifika doğrulaması kapalı)"

    ssl._create_default_https_context = ssl.create_default_context
    try:
        import truststore

        truststore.inject_into_ssl()
        return "Windows Sistem Sertifika Deposu (truststore aktif)"
    except Exception:
        ssl._create_default_https_context = ssl.create_default_context
        return "Standart SSL Sertifika Doğrulaması"


class HttpClient:
    """Düşük bellek tüketimli, iptal edilebilir ve opsiyonel proxy destekli HTTP/HTTPS istemcisi."""

    def __init__(
        self,
        ignore_ssl_errors: bool = True,
        user_agent: str = DEFAULT_USER_AGENT,
        proxy_url: str = "",
    ) -> None:
        self.ignore_ssl_errors = ignore_ssl_errors
        self.user_agent = user_agent
        self.proxy_url = (proxy_url or "").strip()

    def _open(self, req: urllib.request.Request, timeout: int):
        _validate_http_url(req.full_url)
        ctx = build_ssl_context(self.ignore_ssl_errors)
        proxy = (self.proxy_url or "").strip()
        if proxy:
            opener = urllib.request.build_opener(
                urllib.request.ProxyHandler({"http": proxy, "https": proxy}),
                urllib.request.HTTPSHandler(context=ctx),
            )
            return opener.open(req, timeout=timeout)
        return urllib.request.urlopen(req, timeout=timeout, context=ctx)

    def fetch_json(
        self,
        url: str,
        timeout: int = 20,
        max_bytes: int = 10 * 1024 * 1024,
    ) -> dict:
        data = self.fetch_bytes(url, timeout=timeout, max_bytes=max_bytes)
        try:
            return json.loads(data.decode("utf-8"))
        except Exception as exc:
            raise NetworkError(f"JSON verisi ayrıştırılamadı ({url}): {exc}") from exc

    def fetch_text(self, url: str, timeout: int = 20, max_bytes: int = 2 * 1024 * 1024) -> str:
        data = self.fetch_bytes(url, timeout=timeout, max_bytes=max_bytes)
        return data.decode("utf-8", errors="replace")

    def fetch_bytes(self, url: str, timeout: int = 15, max_bytes: int = 5 * 1024 * 1024) -> bytes:
        req = urllib.request.Request(url, headers={"User-Agent": self.user_agent})
        try:
            with self._open(req, timeout=timeout) as resp:
                data = resp.read(max_bytes + 1)
                if len(data) > max_bytes:
                    raise NetworkError("İndirilen veri izin verilen boyut sınırını aştı.")
                return data
        except NetworkError:
            raise
        except Exception as exc:
            raise NetworkError(f"Veri indirilemedi ({url}): {exc}") from exc

    def resolve_redirect_url(self, url: str, timeout: int = 12) -> str:
        """Yönlendirmeleri izleyerek hedef son URL'yi döndürür (örn. GitHub releases/latest)."""
        for method in ("HEAD", "GET"):
            req = urllib.request.Request(
                url,
                headers={"User-Agent": self.user_agent},
                method=method,
            )
            try:
                with self._open(req, timeout=timeout) as resp:
                    return str(resp.geturl())
            except urllib.error.HTTPError as exc:
                if method == "HEAD" and exc.code in {403, 405, 501}:
                    continue
                raise NetworkError(f"Yönlendirme çözümlenemedi ({url}): {exc}") from exc
            except Exception as exc:
                raise NetworkError(f"Yönlendirme çözümlenemedi ({url}): {exc}") from exc
        raise NetworkError(f"Yönlendirme çözümlenemedi ({url})")

    def head_headers(self, url: str, timeout: int = 12) -> dict[str, str]:
        """Hedef URL'nin küçük harfli HTTP yanıt başlıklarını döndürür (örn. last-modified)."""
        for method in ("HEAD", "GET"):
            headers = {"User-Agent": self.user_agent}
            if method == "GET":
                headers["Range"] = "bytes=0-0"
            req = urllib.request.Request(url, headers=headers, method=method)
            try:
                with self._open(req, timeout=timeout) as resp:
                    return {k.lower(): v for k, v in resp.headers.items()}
            except urllib.error.HTTPError as exc:
                if method == "HEAD" and exc.code in {403, 405, 501}:
                    continue
                raise NetworkError(f"Başlık bilgisi alınamadı ({url}): {exc}") from exc
            except Exception as exc:
                raise NetworkError(f"Başlık bilgisi alınamadı ({url}): {exc}") from exc
        return {}

    def download_to_file(
        self,
        url: str,
        destination: Path,
        *,
        timeout: int = 120,
        chunk_size: int = 65536,
        expected_sha256: str | None = None,
        progress_cb: ProgressCallback | None = None,
        cancel_event: threading.Event | None = None,
    ) -> str:
        """
        Uzak dosyayı RAM'de biriktirmeden doğrudan diske yazar ve SHA-256 özetini döndürür.
        """
        destination.parent.mkdir(parents=True, exist_ok=True)
        req = urllib.request.Request(url, headers={"User-Agent": self.user_agent})
        hasher = hashlib.sha256()

        try:
            with self._open(req, timeout=timeout) as resp:
                total = int(resp.headers.get("Content-Length") or 0)
                downloaded = 0

                with destination.open("wb") as out_file:
                    while True:
                        if cancel_event and cancel_event.is_set():
                            raise DownloadCancelledError("İndirme kullanıcı tarafından iptal edildi.")
                        chunk = resp.read(chunk_size)
                        if not chunk:
                            break
                        out_file.write(chunk)
                        hasher.update(chunk)
                        downloaded += len(chunk)
                        if progress_cb and total > 0:
                            progress_cb((downloaded / total) * 100.0, downloaded, total)
        except DownloadCancelledError:
            destination.unlink(missing_ok=True)
            raise
        except Exception as exc:
            destination.unlink(missing_ok=True)
            raise NetworkError(f"Dosya indirilemedi ({url}): {exc}") from exc

        actual_sha256 = hasher.hexdigest()
        if expected_sha256 and actual_sha256.lower() != expected_sha256.lower():
            destination.unlink(missing_ok=True)
            raise NetworkError(
                f"SHA-256 bütünlük doğrulaması başarısız! Beklenen: {expected_sha256[:12]}..., "
                f"Alınan: {actual_sha256[:12]}..."
            )
        return actual_sha256

    def head_check(self, url: str, timeout: int = 10) -> tuple[bool, str]:
        """Tanılama için hedef URL'ye erişim testi yapar; HEAD reddedilirse hafif GET dener."""
        req = urllib.request.Request(url, headers={"User-Agent": self.user_agent}, method="HEAD")
        try:
            with self._open(req, timeout=timeout) as resp:
                return True, f"HTTP {resp.status}"
        except urllib.error.HTTPError as exc:
            if exc.code in {403, 405, 501}:
                get_req = urllib.request.Request(
                    url,
                    headers={"User-Agent": self.user_agent, "Range": "bytes=0-0"},
                    method="GET",
                )
                try:
                    with self._open(get_req, timeout=timeout) as resp:
                        return True, f"HTTP {resp.status}"
                except Exception as get_exc:
                    return False, str(get_exc)
            return False, str(exc)
        except Exception as exc:
            return False, str(exc)
