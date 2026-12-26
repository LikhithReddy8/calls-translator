"""M215 (zero API): Static checks for /try pre-flight live_ready banner and callee home links."""

from __future__ import annotations

from pathlib import Path
import unittest

APP_DIR = Path(__file__).resolve().parent.parent
WEB_DIR = APP_DIR / "web"


class TestM215JudgeFixesStatic(unittest.TestCase):
    def test_try_html_has_no_key_banner_and_live_ready_check(self) -> None:
        try_html = (WEB_DIR / "try.html").read_text(encoding="utf-8")
        self.assertIn("tryNoKeyBanner", try_html)
        self.assertIn("/api/status", try_html)
        self.assertIn("live_ready", try_html)

    def test_app_js_hides_callee_home_link_and_localizes_declined_btn(self) -> None:
        appjs = (WEB_DIR / "app.js").read_text(encoding="utf-8")
        self.assertIn("if (role === 'callee') homeLink.classList.add('hidden');", appjs)
        self.assertIn("ui.memTitle", appjs)
        self.assertIn("declinedHomeBtn", appjs)


if __name__ == "__main__":
    unittest.main()
