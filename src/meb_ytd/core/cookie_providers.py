"""Strategy Pattern ile YouTube istemci ve çerez sağlayıcıları."""

from __future__ import annotations

import contextlib
import logging
import os
import tempfile
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol
from urllib.parse import urlparse

from meb_ytd.domain.exceptions import DownloadCancelledError, MebYtdError
from meb_ytd.infra.os_utils import get_installed_chrome_version, strip_ansi

logger = logging.getLogger("meb_ytd.cookies")


@dataclass
class AuthContext:
    """yt-dlp'ye geçirilecek tek bir deneme oturumu yapılandırması."""

    name: str
    cookiefile: Path | None = None
    cookiesfrombrowser: tuple[str, ...] | None = None
    player_clients: list[str] | None = None
    cleanup_file: Path | None = None
    on_cleanup: Callable[[], None] | None = None

    def cleanup(self) -> None:
        if self.cleanup_file and self.cleanup_file.exists():
            with contextlib.suppress(OSError):
                self.cleanup_file.unlink()
        if self.on_cleanup is not None:
            callback = self.on_cleanup
            self.on_cleanup = None
            with contextlib.suppress(Exception):
                callback()


class AuthStrategy(Protocol):
    """Tüm çerez/istemci stratejilerinin uyması gereken arayüz."""

    name: str

    def is_available(self) -> bool: ...

    def acquire(
        self,
        url: str,
        ignore_ssl_errors: bool = True,
        cancel_event: threading.Event | None = None,
    ) -> AuthContext: ...


class DefaultNoCookieStrategy:
    name = "Çerezsiz varsayılan istemci"

    def is_available(self) -> bool:
        return True

    def acquire(
        self,
        url: str,
        ignore_ssl_errors: bool = True,
        cancel_event: threading.Event | None = None,
    ) -> AuthContext:
        return AuthContext(name=self.name)


class WebSafariStrategy:
    name = "Çerezsiz web_safari istemcisi"

    def is_available(self) -> bool:
        return True

    def acquire(
        self,
        url: str,
        ignore_ssl_errors: bool = True,
        cancel_event: threading.Event | None = None,
    ) -> AuthContext:
        return AuthContext(name=self.name, player_clients=["web_safari"])


class StaticCookieFileStrategy:
    """Kullanıcının kendi cookies.txt dosyasını kullanır."""

    def __init__(self, cookie_path: Path) -> None:
        self.cookie_path = cookie_path
        self.name = f"Sabit çerez dosyası ({cookie_path.name})"

    def is_available(self) -> bool:
        return self.cookie_path.exists() and self.cookie_path.stat().st_size > 0

    def acquire(
        self,
        url: str,
        ignore_ssl_errors: bool = True,
        cancel_event: threading.Event | None = None,
    ) -> AuthContext:
        return AuthContext(name=self.name, cookiefile=self.cookie_path)


class BrowserCookieStrategy:
    """yt-dlp yerleşik cookiesfrombrowser özelliğiyle Edge/Chrome/Firefox çerezlerini okur."""

    def __init__(self, browser: str) -> None:
        self.browser = browser.lower()
        self.name = f"Tarayıcı çerezleri ({self.browser.capitalize()})"

    def is_available(self) -> bool:
        return self.browser in {"edge", "chrome", "firefox", "brave", "opera"}

    def acquire(
        self,
        url: str,
        ignore_ssl_errors: bool = True,
        cancel_event: threading.Event | None = None,
    ) -> AuthContext:
        return AuthContext(name=self.name, cookiesfrombrowser=(self.browser,))


class SeleniumCookieStrategy:
    """Son çare olarak başsız Chrome ile taze YouTube çerezi üretir."""

    name = "Selenium taze oturum çerezi"

    def __init__(self, chromedriver_path: Path, temp_dir: Path | None = None) -> None:
        self.chromedriver_path = chromedriver_path
        self.temp_dir = temp_dir

    def is_available(self) -> bool:
        try:
            import selenium  # noqa: F401

            return True
        except ImportError:
            return False

    def _build_dynamic_user_agent(self) -> str:
        installed = get_installed_chrome_version()
        major = installed.split(".")[0] if installed else "134"
        return (
            f"Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
            f"AppleWebKit/537.36 (KHTML, like Gecko) Chrome/{major}.0.0.0 Safari/537.36"
        )

    def acquire(
        self,
        url: str,
        ignore_ssl_errors: bool = True,
        cancel_event: threading.Event | None = None,
    ) -> AuthContext:
        if cancel_event and cancel_event.is_set():
            raise DownloadCancelledError("İşlem iptal edildi.")

        parsed_url = urlparse((url or "").strip())
        if parsed_url.scheme.lower() not in {"http", "https"} or not parsed_url.hostname:
            raise MebYtdError(f"Geçersiz Selenium hedef URL'si: {url}")

        from selenium import webdriver
        from selenium.common.exceptions import SessionNotCreatedException, WebDriverException
        from selenium.webdriver.chrome import webdriver as _chrome_webdriver  # noqa: F401
        from selenium.webdriver.chrome.options import Options
        from selenium.webdriver.chrome.service import Service
        from selenium.webdriver.support.ui import WebDriverWait

        logger.info("[*] Selenium ile taze YouTube oturumu açılıyor...")

        options = Options()
        options.add_argument("--headless=new")
        options.add_argument("--disable-gpu")
        options.add_argument("--no-sandbox")
        options.add_argument("--disable-blink-features=AutomationControlled")
        options.add_argument("--window-size=1920,1080")
        options.add_argument(f"user-agent={self._build_dynamic_user_agent()}")
        options.add_argument("--log-level=3")
        if ignore_ssl_errors:
            options.add_argument("--ignore-certificate-errors")

        driver = None
        cookie_file: Path | None = None
        try:
            driver = self._start_driver(webdriver, Service, SessionNotCreatedException, WebDriverException, options)
            cookie_file = self._create_temp_cookie_path()
            driver.set_page_load_timeout(25)
            driver.get(url)

            # Sabit time.sleep(5) yerine sayfa hazır olana ve çerezler oluşana kadar akıllı bekleme
            def _cookies_ready(drv) -> bool:
                if cancel_event and cancel_event.is_set():
                    return True
                ready_state = drv.execute_script("return document.readyState")
                cookies_now = drv.get_cookies()
                return ready_state == "complete" and len(cookies_now) >= 2

            with contextlib.suppress(Exception):
                WebDriverWait(driver, 8, poll_frequency=0.4).until(_cookies_ready)

            if cancel_event and cancel_event.is_set():
                raise DownloadCancelledError("Selenium çerez alımı kullanıcı tarafından iptal edildi.")

            cookies = driver.get_cookies() or []
            if not cookies:
                raise MebYtdError("Selenium YouTube oturumundan geçerli çerez alınamadı.")

            write_netscape_cookies(cookie_file, cookies)
            written_lines = [
                ln
                for ln in cookie_file.read_text(encoding="utf-8").splitlines()
                if ln.strip() and not ln.startswith("#")
            ]
            if not written_lines:
                raise MebYtdError("Selenium YouTube oturumundan geçerli çerez satırı yazılamadı.")
            logger.info("[✓] Taze çerezler başarıyla oluşturuldu.")
        except Exception:
            if cookie_file is not None:
                cookie_file.unlink(missing_ok=True)
            raise
        finally:
            if driver is not None:
                with contextlib.suppress(Exception):
                    driver.quit()

        return AuthContext(name=self.name, cookiefile=cookie_file, cleanup_file=cookie_file)

    def _start_driver(self, webdriver_mod, service_cls, session_exc, driver_exc, options):
        create_no_window = 0x08000000

        if self.chromedriver_path.exists():
            try:
                service = service_cls(executable_path=str(self.chromedriver_path))
                service.creation_flags = create_no_window
                return webdriver_mod.Chrome(service=service, options=options)
            except session_exc:
                logger.warning(
                    "[!] Yerel chromedriver.exe Chrome sürümüyle uyuşmuyor, Selenium Manager deneniyor..."
                )
            except driver_exc as exc:
                lines = strip_ansi(exc).splitlines()
                short = (lines[0] if lines else str(exc))[:80]
                logger.warning("[!] Yerel sürücü açılamadı (%s), Selenium Manager deneniyor...", short)

        service = service_cls()
        service.creation_flags = create_no_window
        return webdriver_mod.Chrome(service=service, options=options)

    def _create_temp_cookie_path(self) -> Path:
        base = self.temp_dir or Path(tempfile.gettempdir())
        base.mkdir(parents=True, exist_ok=True)
        fd, path_str = tempfile.mkstemp(prefix="meb_ytd_cookies_", suffix=".txt", dir=str(base))
        with contextlib.suppress(OSError):
            os.close(fd)
        cookie_path = Path(path_str)
        cookie_path.write_text("", encoding="utf-8")
        return cookie_path


def _sanitize_cookie_field(value: object) -> str:
    """Netscape çerez alanlarındaki satır sonu ve sekme karakterlerini temizler."""
    return str(value).replace("\r", "").replace("\n", "").replace("\t", "")


def write_netscape_cookies(destination: Path, cookies: list[dict]) -> None:
    """Selenium çerez sözlüklerini Netscape HTTP Cookie File formatında yazar."""
    lines = ["# Netscape HTTP Cookie File"]
    default_expiry = int(time.time() + 3600)
    for cookie in cookies:
        domain = _sanitize_cookie_field(cookie.get("domain") or "")
        name = _sanitize_cookie_field(cookie.get("name") or "")
        if not domain or not name:
            continue
        flag = "TRUE" if domain.startswith(".") else "FALSE"
        path = _sanitize_cookie_field(cookie.get("path") or "/") or "/"
        secure = "TRUE" if cookie.get("secure") else "FALSE"
        raw_expiry = cookie.get("expiry")
        try:
            expiry_int = int(float(raw_expiry)) if raw_expiry is not None else default_expiry
        except (TypeError, ValueError):
            expiry_int = default_expiry
        value = _sanitize_cookie_field(cookie.get("value") or "")
        lines.append(f"{domain}\t{flag}\t{path}\t{secure}\t{expiry_int}\t{name}\t{value}")

    destination.write_text("\n".join(lines) + "\n", encoding="utf-8")


def build_auth_strategies(
    static_cookie_path: Path,
    chromedriver_path: Path,
    browser_preference: str = "auto",
    temp_dir: Path | None = None,
) -> list[AuthStrategy]:
    """Öncelik sırasına göre kullanılabilir çerez/istemci strateji zincirini oluşturur."""
    strategies: list[AuthStrategy] = [
        DefaultNoCookieStrategy(),
        WebSafariStrategy(),
    ]

    static_strategy = StaticCookieFileStrategy(static_cookie_path)
    if static_strategy.is_available():
        strategies.append(static_strategy)

    pref = (browser_preference or "none").lower()
    if pref == "auto":
        # Windows'ta Edge ve Chrome en yaygın tarayıcılardır
        strategies.append(BrowserCookieStrategy("edge"))
        strategies.append(BrowserCookieStrategy("chrome"))
    elif pref in {"edge", "chrome", "firefox", "brave", "opera"}:
        strategies.append(BrowserCookieStrategy(pref))

    selenium_strategy = SeleniumCookieStrategy(chromedriver_path, temp_dir=temp_dir)
    if selenium_strategy.is_available():
        strategies.append(selenium_strategy)

    return strategies
