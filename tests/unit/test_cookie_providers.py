"""cookie_providers modülü birim testleri."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from meb_ytd.core.cookie_providers import (
    BrowserCookieStrategy,
    DefaultNoCookieStrategy,
    StaticCookieFileStrategy,
    WebSafariStrategy,
    build_auth_strategies,
    write_netscape_cookies,
)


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
