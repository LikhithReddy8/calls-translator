"""M240 (zero API): Static checks for speakerphone turn cue i18n and state shape."""

from __future__ import annotations

from pathlib import Path
import unittest

APP_DIR = Path(__file__).resolve().parent.parent


class TestM240TurnCueStatic(unittest.TestCase):
    def test_app_js_checks_speaker_status_and_gate_mode_with_wait_turn_i18n(self) -> None:
        appjs = (APP_DIR / "web" / "app.js").read_text(encoding="utf-8")
        self.assertIn("ui.waitTurn", appjs)
        self.assertIn("gateMode === 'aec+gate'", appjs)
        self.assertIn("lastServerState.speaker !== role", appjs)
        self.assertIn("lastServerState.status === 'playing'", appjs)

    def test_state_text_keeps_polite_aria_live(self) -> None:
        call_html = (APP_DIR / "web" / "call.html").read_text(encoding="utf-8")
        self.assertIn('id="stateText" aria-live="polite"', call_html)


if __name__ == "__main__":
    unittest.main()
