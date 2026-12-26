"""M200 (zero API): Static checks for memory.html i18n keys and callee after-call home href."""

from __future__ import annotations

from pathlib import Path
import re
import unittest

APP_DIR = Path(__file__).resolve().parent.parent
WEB_DIR = APP_DIR / "web"

EXPECTED_LANGS = (
    "en-IN", "kn-IN", "hi-IN", "te-IN", "ta-IN",
    "ml-IN", "mr-IN", "bn-IN", "gu-IN", "pa-IN", "od-IN",
)


class TestM200MemoryI18nStatic(unittest.TestCase):
    def test_all_memory_html_ui_keys_exist_in_all_languages(self) -> None:
        mem_html = (WEB_DIR / "memory.html").read_text(encoding="utf-8")
        i18n = (WEB_DIR / "i18n.js").read_text(encoding="utf-8")

        self.assertIn('/static/i18n.js', mem_html)
        self.assertIn('CT_GET_LOCALE', mem_html)

        ui_keys = set(re.findall(r"\bui\.([A-Za-z0-9_]+)\b", mem_html))
        self.assertGreaterEqual(len(ui_keys), 15)

        blocks = dict(re.findall(r"'([a-z]{2}-IN)':\s*\{(.*?)\n  \},", i18n, re.S))
        for lang in EXPECTED_LANGS:
            self.assertIn(lang, blocks, f"Missing language block {lang} in web/i18n.js")
            keys = set(re.findall(r"^\s*([A-Za-z0-9_]+):", blocks[lang], re.M))
            missing = sorted(ui_keys - keys)
            self.assertEqual(missing, [], f"{lang} missing memory.html ui.* keys: {missing}")

    def test_app_js_keeps_callee_after_call_home_in_their_language(self) -> None:
        appjs = (WEB_DIR / "app.js").read_text(encoding="utf-8")
        self.assertIn("afterCallHomeBtn", appjs)
        self.assertIn("/memories?lang=", appjs)


if __name__ == "__main__":
    unittest.main()
