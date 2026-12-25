"""Static check: every ui.<key> used in web/app.js exists in every language block of web/i18n.js."""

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


class TestI18nKeys(unittest.TestCase):
    def test_all_app_js_ui_keys_exist_in_all_languages(self):
        appjs = (WEB_DIR / "app.js").read_text(encoding="utf-8")
        i18n = (WEB_DIR / "i18n.js").read_text(encoding="utf-8")

        ui_keys = set(re.findall(r"\bui\.([A-Za-z0-9_]+)\b", appjs))
        self.assertGreater(len(ui_keys), 20)

        blocks = dict(re.findall(r"'([a-z]{2}-IN)':\s*\{(.*?)\n  \},", i18n, re.S))
        for lang in EXPECTED_LANGS:
            self.assertIn(lang, blocks, f"Missing language block {lang} in web/i18n.js")
            keys = set(re.findall(r"^\s*([A-Za-z0-9_]+):", blocks[lang], re.M))
            missing = sorted(ui_keys - keys)
            self.assertEqual(missing, [], f"{lang} missing ui.* keys: {missing}")


if __name__ == "__main__":
    unittest.main()
