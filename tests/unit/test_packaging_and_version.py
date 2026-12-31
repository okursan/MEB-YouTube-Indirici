"""Tek kaynaklı sürüm, uygulama ikonu ve derleme yapılandırması birim testleri."""

from __future__ import annotations

import re
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from meb_ytd import __version__
from meb_ytd.config import (
    format_release_version_tag,
    parse_version_quad,
    resolve_asset_path,
)

PROJECT_ROOT = Path(__file__).resolve().parents[2]


class TestPackagingAndVersion(unittest.TestCase):
    def test_version_helpers_format_and_quad(self) -> None:
        self.assertEqual(parse_version_quad("2.0.0"), (2, 0, 0, 0))
        self.assertEqual(parse_version_quad("2.1.3"), (2, 1, 3, 0))
        self.assertEqual(parse_version_quad("3.4.5.6"), (3, 4, 5, 6))
        self.assertEqual(format_release_version_tag("2.0.0"), "v2.0")
        self.assertEqual(format_release_version_tag("2.1.3"), "v2.1.3")

    def test_pyproject_version_matches_package_version(self) -> None:
        pyproject_text = (PROJECT_ROOT / "pyproject.toml").read_text(encoding="utf-8")
        match = re.search(r'^version\s*=\s*"([^"]+)"', pyproject_text, re.MULTILINE)
        self.assertIsNotNone(match, "pyproject.toml içinde version alanı bulunamadı")
        assert match is not None
        self.assertEqual(match.group(1), __version__)

    def test_app_icon_exists_and_has_valid_ico_header(self) -> None:
        icon_path = resolve_asset_path("app.ico")
        self.assertTrue(icon_path.exists(), f"İkon bulunamadı: {icon_path}")
        header = icon_path.read_bytes()[:4]
        self.assertEqual(header, b"\x00\x00\x01\x00", "Geçersiz Windows ICO dosya başlığı")

        # PyInstaller _MEIPASS içindeki ikonu önceliklendirmeli
        with tempfile.TemporaryDirectory() as tmp:
            meipass = Path(tmp)
            bundled_icon = meipass / "meb_ytd" / "assets" / "app.ico"
            bundled_icon.parent.mkdir(parents=True, exist_ok=True)
            bundled_icon.write_bytes(b"\x00\x00\x01\x00")
            with mock.patch.object(sys, "_MEIPASS", str(meipass), create=True):
                self.assertEqual(resolve_asset_path("app.ico"), bundled_icon)

    def test_spec_and_release_workflow_use_dynamic_version_and_icon(self) -> None:
        spec_text = (PROJECT_ROOT / "meb_ytd.spec").read_text(encoding="utf-8")
        self.assertIn("__version__", spec_text)
        self.assertIn("VSVersionInfo", spec_text)
        self.assertIn("app.ico", spec_text)
        self.assertNotIn('name="MEB-YouTube-Indirici-v2.0"', spec_text)

        release_text = (PROJECT_ROOT / ".github" / "workflows" / "release.yml").read_text(
            encoding="utf-8"
        )
        self.assertIn("MEB-YouTube-Indirici-v*.exe", release_text)
        self.assertNotIn("MEB-YouTube-Indirici-v2.0.exe", release_text)

    def test_spec_bundles_selenium_and_gitattributes_enforces_crlf(self) -> None:
        spec_path = PROJECT_ROOT / "meb_ytd.spec"
        spec_text = spec_path.read_text(encoding="utf-8")
        compile(spec_text, str(spec_path), "exec")
        self.assertIn('collect_all("selenium")', spec_text)
        self.assertIn("selenium.webdriver.chrome.webdriver", spec_text)
        self.assertIn("upx=False", spec_text)

        gitattributes_path = PROJECT_ROOT / ".gitattributes"
        self.assertTrue(gitattributes_path.exists(), ".gitattributes dosyası bulunamadı")
        gitattributes_text = gitattributes_path.read_text(encoding="utf-8")
        self.assertIn("*.bat text eol=crlf", gitattributes_text)

    def test_current_version_has_release_notes(self) -> None:
        from meb_ytd.release_notes import (
            format_release_note_text,
            get_release_note,
            should_show_release_notes,
        )

        note = get_release_note(__version__)
        self.assertIsNotNone(note, f"v{__version__} için RELEASE_NOTES kaydı eksik!")
        assert note is not None
        self.assertTrue(note.title.strip())
        self.assertTrue(len(note.highlights) > 0)
        formatted = format_release_note_text(note)
        self.assertIn(__version__, formatted)
        self.assertIn("•", formatted)

        self.assertTrue(should_show_release_notes("2.2.3", ""))
        self.assertTrue(should_show_release_notes("2.2.3", "2.2.2"))
        self.assertFalse(should_show_release_notes("2.2.3", "2.2.3"))
        self.assertFalse(should_show_release_notes("2.2.3", "v2.2.3"))
        self.assertTrue(should_show_release_notes("2.2.4", "2.2.3"))
        self.assertFalse(should_show_release_notes("2.2.4", "2.2.4"))
        self.assertFalse(should_show_release_notes("9.9.9", ""))

    def test_all_scripts_and_docs_match_package_version(self) -> None:
        init_text = (PROJECT_ROOT / "src" / "meb_ytd" / "__init__.py").read_text(encoding="utf-8")
        self.assertIn(f"v{__version__}", init_text)

        run_bat = (PROJECT_ROOT / "run.bat").read_text(encoding="utf-8")
        self.assertIn(
            f"MEB Fatih Agi Uyumlu YouTube Indirici v{__version__} - Baslatiliyor",
            run_bat,
        )

        build_bat = (PROJECT_ROOT / "build_windows.bat").read_text(encoding="utf-8")
        self.assertIn(
            f"MEB Fatih Agi Uyumlu YouTube Indirici v{__version__} - EXE Derleyici",
            build_bat,
        )

        readme = (PROJECT_ROOT / "README.md").read_text(encoding="utf-8")
        self.assertIn(f"# MEB Fatih Ağı Uyumlu YouTube İndirici v{__version__}", readme)
        self.assertIn(f"v{__version__}-1D4ED8", readme)

        promo = (PROJECT_ROOT / "TANITIM_MESAJI.md").read_text(encoding="utf-8")
        self.assertIn(f"# MEB Fatih Ağı Uyumlu YouTube İndirici v{__version__}", promo)
        self.assertIn(
            f"MEB Fatih Ağı Uyumlu YouTube İndirici v{__version__} Yayınlandı!",
            promo,
        )
        self.assertIn(
            f"MEB Fatih Ağı Uyumlu YouTube İndirici v{__version__} Yayında!",
            promo,
        )
        exe_tag = format_release_version_tag(__version__)
        self.assertIn(f"MEB-YouTube-Indirici-{exe_tag}.exe", promo)


if __name__ == "__main__":
    unittest.main()
