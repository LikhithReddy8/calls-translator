"""M237 (zero API): Static checks for #replayBtn ('Say that again') 48px target, i18n, and mic pause."""

from __future__ import annotations

from pathlib import Path
import unittest

APP_DIR = Path(__file__).resolve().parent.parent


class TestM237SayAgainStatic(unittest.TestCase):
    def test_call_html_has_replay_btn_with_48px_and_aria(self) -> None:
        call_html = (APP_DIR / "web" / "call.html").read_text(encoding="utf-8")
        self.assertIn('id="replayBtn"', call_html)
        self.assertIn("min-height:48px", call_html)
        self.assertIn('aria-label="Say that again"', call_html)

    def test_app_js_wires_say_again_i18n_and_pauses_mic_during_replay(self) -> None:
        appjs = (APP_DIR / "web" / "app.js").read_text(encoding="utf-8")
        self.assertIn("ui.sayAgain", appjs)
        self.assertIn("ui.sayAgainAria", appjs)
        self.assertIn("muted || replaying", appjs)
        self.assertIn("replayLastLine", appjs)


if __name__ == "__main__":
    unittest.main()
