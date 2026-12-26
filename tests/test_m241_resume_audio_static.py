"""M241 (zero API): Static checks for #resumeAudioBtn ('Tap to hear the call') i18n and rules."""

from __future__ import annotations

from pathlib import Path
import re
import unittest

APP_DIR = Path(__file__).resolve().parent.parent
EXPECTED_LANGS = (
    "en-IN", "kn-IN", "hi-IN", "te-IN", "ta-IN",
    "ml-IN", "mr-IN", "bn-IN", "gu-IN", "pa-IN", "od-IN",
)


class TestM241ResumeAudioStatic(unittest.TestCase):
    def test_tap_to_resume_key_exists_in_all_11_languages(self) -> None:
        i18n = (APP_DIR / "web" / "i18n.js").read_text(encoding="utf-8")
        blocks = dict(re.findall(r"'([a-z]{2}-IN)':\s*\{(.*?)\n  \},", i18n, re.S))
        for lang in EXPECTED_LANGS:
            self.assertIn(lang, blocks)
            self.assertIn("tapToResume:", blocks[lang], f"{lang} missing tapToResume")

    def test_call_html_has_hidden_48px_resume_btn_and_app_js_wires_statechange(self) -> None:
        call_html = (APP_DIR / "web" / "call.html").read_text(encoding="utf-8")
        self.assertIn('id="resumeAudioBtn"', call_html)
        self.assertIn("min-height:48px", call_html)
        self.assertIn("hidden", call_html.split('id="resumeAudioBtn"', 1)[1].split(">", 1)[0])

        appjs = (APP_DIR / "web" / "app.js").read_text(encoding="utf-8")
        self.assertIn("ui.tapToResume", appjs)
        self.assertIn("statechange", appjs)


if __name__ == "__main__":
    unittest.main()
