"""M201 (zero API): Static checks for hiding /memories?lang= back link and /try mobile caption stability."""

from __future__ import annotations

from pathlib import Path
import re
import unittest

APP_DIR = Path(__file__).resolve().parent.parent
WEB_DIR = APP_DIR / "web"


class TestM201MobilePolishStatic(unittest.TestCase):
    def test_memory_html_hides_back_link_when_lang_param_is_present(self) -> None:
        mem_html = (WEB_DIR / "memory.html").read_text(encoding="utf-8")
        self.assertRegex(
            mem_html,
            r"if\s*\(rawLang\)\s*\$\('memBackLink'\)\.classList\.add\('hidden'\)",
        )

    def test_try_html_locks_panel_captions_height_on_mobile(self) -> None:
        try_html = (WEB_DIR / "try.html").read_text(encoding="utf-8")
        m = re.search(r"@media\s*\(max-width:\s*780px\)\s*\{(.*?)\n\s*\}", try_html, re.S)
        self.assertIsNotNone(m, "Expected @media (max-width: 780px) block in web/try.html")
        block = m.group(1)  # type: ignore[union-attr]
        self.assertIn(".panel-captions", block)
        self.assertIn("height:", block)
        self.assertIn("min-height:", block)


if __name__ == "__main__":
    unittest.main()
