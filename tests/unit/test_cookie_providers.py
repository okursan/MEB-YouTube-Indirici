"""cookie_providers modülü birim testleri."""

from __future__ import annotations

import sys
import tempfile
import types
import unittest
from pathlib import Path
from unittest import mock

from meb_ytd.core.cookie_providers import (
    BrowserCookieStrategy,
    DefaultNoCookieStrategy,
    SeleniumCookieStrategy,
    StaticCookieFileStrategy,
    WebSafariStrategy,
    build_auth_strategies,
    write_netscape_cookies,
)
from meb_ytd.domain.exceptions import MebYtdError


class TestCookieProviders(unittest.TestCase):
    def test_write_netscape_cookies_format(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            dest = Path(tmp) / "cookies.txt"
            write_netscape_cookies(
                dest,
                [
                    {
                        "domain": ".youtube.com",
                        "path": "/",
                        "secure": True,
                        "expiry": 1999999999,
                        "name": "CONSENT",
                        "value": "YES+1",
                    },
                    {
                        "domain": "youtube.com",
                        "path": "/watch",
                        "secure": False,
                        "expiry": 1999999999,
                        "name": "PREF",
                        "value": "hl=tr",
                    },
                ],
            )
            lines = dest.read_text(encoding="utf-8").splitlines()
            self.assertEqual(lines[0], "# Netscape HTTP Cookie File")
            self.assertEqual(lines[1], ".youtube.com\tTRUE\t/\tTRUE\t1999999999\tCONSENT\tYES+1")
            self.assertEqual(lines[2], "youtube.com\tFALSE\t/watch\tFALSE\t1999999999\tPREF\thl=tr")

    def test_write_netscape_cookies_handles_none_expiry_and_sanitizes_fields(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            dest = Path(tmp) / "cookies.txt"
            write_netscape_cookies(
                dest,
                [
                    {
                        "domain": ".youtube.com\r\n",
                        "path": "/\tfoo",
                        "secure": True,
                        "expiry": None,
                        "name": "SID\tX",
                        "value": "abc\r\ndef",
                    },
                    {
                        "domain": ".youtube.com",
                        "path": "/",
                        "secure": False,
                        "expiry": "1700000000.9",
                        "name": "FLOAT_EXP",
                        "value": "1",
                    },
                    {
                        "domain": ".youtube.com",
                        "path": "/",
                        "secure": False,
                        "expiry": "not-a-number",
                        "name": "BAD_EXP",
                        "value": "2",
                    },
                    {
                        "domain": "",
                        "name": "EMPTY_DOMAIN",
                        "value": "skip",
                    },
                ],
            )
            lines = dest.read_text(encoding="utf-8").splitlines()
            self.assertEqual(len(lines), 4)
            parts1 = lines[1].split("\t")
            self.assertEqual(len(parts1), 7)
            self.assertEqual(parts1[0], ".youtube.com")
            self.assertEqual(parts1[2], "/foo")
            self.assertTrue(parts1[4].isdigit())
            self.assertEqual(parts1[5], "SIDX")
            self.assertEqual(parts1[6], "abcdef")
            self.assertEqual(lines[2].split("\t")[4], "1700000000")
            self.assertTrue(lines[3].split("\t")[4].isdigit())

    def test_selenium_acquire_validates_url_and_always_quits_driver(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            strat = SeleniumCookieStrategy(root / "chromedriver.exe", temp_dir=root)

            # Geçersiz URL şeması reddedilmeli
            with self.assertRaises(MebYtdError):
                strat.acquire("file:///etc/passwd")

            # Sahte selenium modülleri
            fake_selenium = types.ModuleType("selenium")
            fake_webdriver = types.ModuleType("selenium.webdriver")
            fake_common = types.ModuleType("selenium.common")
            fake_exc = types.ModuleType("selenium.common.exceptions")
            fake_chrome = types.ModuleType("selenium.webdriver.chrome")
            fake_chrome_wd = types.ModuleType("selenium.webdriver.chrome.webdriver")
            fake_chrome_opt = types.ModuleType("selenium.webdriver.chrome.options")
            fake_chrome_srv = types.ModuleType("selenium.webdriver.chrome.service")
            fake_support = types.ModuleType("selenium.webdriver.support")
            fake_ui = types.ModuleType("selenium.webdriver.support.ui")

            class _FakeOptions:
                def add_argument(self, _arg: str) -> None:
                    return

            class _FakeService:
                def __init__(self, **_kw) -> None:
                    self.creation_flags = 0

            class _FakeWait:
                def __init__(self, *_a, **_kw) -> None:
                    return

                def until(self, _fn):
                    return True

            fake_exc.SessionNotCreatedException = type("SessionNotCreatedException", (Exception,), {})
            fake_exc.WebDriverException = type("WebDriverException", (Exception,), {})
            fake_chrome_opt.Options = _FakeOptions
            fake_chrome_srv.Service = _FakeService
            fake_ui.WebDriverWait = _FakeWait
            fake_selenium.webdriver = fake_webdriver
            fake_chrome.webdriver = fake_chrome_wd

            modules = {
                "selenium": fake_selenium,
                "selenium.webdriver": fake_webdriver,
                "selenium.common": fake_common,
                "selenium.common.exceptions": fake_exc,
                "selenium.webdriver.chrome": fake_chrome,
                "selenium.webdriver.chrome.webdriver": fake_chrome_wd,
                "selenium.webdriver.chrome.options": fake_chrome_opt,
                "selenium.webdriver.chrome.service": fake_chrome_srv,
                "selenium.webdriver.support": fake_support,
                "selenium.webdriver.support.ui": fake_ui,
            }

            # 1) Boş çerez döndüğünde MebYtdError fırlatmalı ve driver.quit() çağrılmalı
            fake_driver_empty = mock.MagicMock()
            fake_driver_empty.get_cookies.return_value = []
            with mock.patch.dict(sys.modules, modules), mock.patch.object(
                strat, "_start_driver", return_value=fake_driver_empty
            ), self.assertRaises(MebYtdError):
                strat.acquire("https://www.youtube.com/watch?v=dQw4w9WgXcQ")
            fake_driver_empty.quit.assert_called_once()

            # 2) _create_temp_cookie_path hata fırlatsa bile driver.quit() çağrılmalı
            fake_driver_err = mock.MagicMock()
            with mock.patch.dict(sys.modules, modules), mock.patch.object(
                strat, "_start_driver", return_value=fake_driver_err
            ), mock.patch.object(
                strat, "_create_temp_cookie_path", side_effect=OSError("disk full")
            ), self.assertRaises(OSError):
                strat.acquire("https://www.youtube.com/watch?v=dQw4w9WgXcQ")
            fake_driver_err.quit.assert_called_once()

    def test_build_auth_strategies_respects_order_and_preferences(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            static_cookie = root / "cookies.txt"
            static_cookie.write_text("# Netscape HTTP Cookie File\n", encoding="utf-8")

            strategies = build_auth_strategies(
                static_cookie_path=static_cookie,
                chromedriver_path=root / "chromedriver.exe",
                browser_preference="edge",
            )
            self.assertIsInstance(strategies[0], DefaultNoCookieStrategy)
            self.assertIsInstance(strategies[1], WebSafariStrategy)
            self.assertIsInstance(strategies[2], StaticCookieFileStrategy)
            self.assertIsInstance(strategies[3], BrowserCookieStrategy)
            self.assertEqual(strategies[3].browser, "edge")

    def test_build_auth_strategies_omits_browser_when_none(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            strategies = build_auth_strategies(
                static_cookie_path=root / "missing.txt",
                chromedriver_path=root / "chromedriver.exe",
                browser_preference="none",
            )
            self.assertFalse(any(isinstance(s, BrowserCookieStrategy) for s in strategies))
            self.assertFalse(any(isinstance(s, StaticCookieFileStrategy) for s in strategies))


if __name__ == "__main__":
    unittest.main()
