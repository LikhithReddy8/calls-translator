"""M224 (zero API): Static checks for localized headphones toggle and KNOWN_LIMITATIONS entry."""

from __future__ import annotations

from pathlib import Path
import unittest

APP_DIR = Path(__file__).resolve().parent.parent


class TestM224GateToggleStatic(unittest.TestCase):
    def test_gate_toggle_is_outside_dev_drawer_and_has_48px_target(self) -> None:
        call_html = (APP_DIR / "web" / "call.html").read_text(encoding="utf-8")
        # Ensure #gateToggleRow is in #callControls (outside #devDrawer)
        controls_part = call_html.split('<footer id="callControls"', 1)[1]
        self.assertIn('id="gateToggleRow"', controls_part)
        self.assertIn('id="gateToggle"', controls_part)
        self.assertIn("min-height:48px", controls_part)

        appjs = (APP_DIR / "web" / "app.js").read_text(encoding="utf-8")
        self.assertIn("ui.echoGateLabel", appjs)

    def test_known_limitations_documents_speakerphone_gate_and_cites_evals(self) -> None:
        kl = (APP_DIR / "docs" / "KNOWN_LIMITATIONS.md").read_text(encoding="utf-8")
        self.assertIn("evals/M223_BARGEIN_REPRO.md", kl)
        self.assertIn("evals/SMOKE_DEC26_EVENING.md", kl)
        self.assertIn("aec_only", kl)


if __name__ == "__main__":
    unittest.main()
