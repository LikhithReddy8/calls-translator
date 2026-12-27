"""M320 (zero API): every tests/*_pw.py must call pytest.importorskip('playwright') before importing playwright."""

from __future__ import annotations

from pathlib import Path
import re
import unittest

APP_DIR = Path(__file__).resolve().parent.parent


class TestPWImportOrSkip(unittest.TestCase):
    def test_every_pw_file_calls_importorskip_before_playwright_import(self) -> None:
        pw_files = sorted((APP_DIR / "tests").glob("*_pw.py"))
        self.assertTrue(pw_files, "Expected at least one tests/*_pw.py file")
        for path in pw_files:
            text = path.read_text(encoding="utf-8")
            skip_m = re.search(r"""pytest\.importorskip\(\s*["']playwright["']\s*\)""", text)
            self.assertIsNotNone(skip_m, f"{path.name} must call pytest.importorskip('playwright')")
            imp_m = re.search(r"""^\s*(?:from\s+playwright|import\s+playwright)\b""", text, re.M)
            if imp_m is not None:
                self.assertLess(
                    skip_m.start(),
                    imp_m.start(),
                    f"{path.name} imports playwright before pytest.importorskip('playwright')",
                )


if __name__ == "__main__":
    unittest.main()
