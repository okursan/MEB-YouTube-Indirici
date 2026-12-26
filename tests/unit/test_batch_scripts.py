"""Windows .bat betikleri sözdizimi ve satır sonu doğrulama testleri."""

from __future__ import annotations

import unittest
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[2]


class TestWindowsBatchScripts(unittest.TestCase):
    def test_batch_files_use_crlf_and_no_unescaped_parens_in_if_blocks(self) -> None:
        for name in ("run.bat", "build_windows.bat"):
            bat_path = PROJECT_ROOT / name
            self.assertTrue(bat_path.exists(), f"{name} bulunamadı")
            raw = bat_path.read_bytes()
            self.assertIn(b"\r\n", raw, f"{name} Windows CRLF satır sonu kullanmalıdır")
            self.assertNotIn(
                b"\n",
                raw.replace(b"\r\n", b""),
                f"{name} içinde yalın LF satır sonu bulundu",
            )

            # if (...) blokları içinde kaçışsız ')' olmamalı
            in_block = False
            for idx, line in enumerate(bat_path.read_text(encoding="utf-8").splitlines(), start=1):
                stripped = line.strip()
                if stripped.endswith("("):
                    in_block = True
                    continue
                if stripped == ")" or stripped.startswith(") else ("):
                    in_block = stripped.endswith("(")
                    continue
                if in_block:
                    cleaned = stripped.replace("^)", "")
                    self.assertNotIn(
                        ")",
                        cleaned,
                        f"{name}:{idx} satırında if bloğu içinde kaçışsız ')' var: {stripped}",
                    )


if __name__ == "__main__":
    unittest.main()
