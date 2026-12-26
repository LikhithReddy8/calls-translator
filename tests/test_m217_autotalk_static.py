"""M217 (zero API): Static checks for README local-open notes, demo_v4 video player, and /autotalk banner."""

from __future__ import annotations

from pathlib import Path
import unittest

APP_DIR = Path(__file__).resolve().parent.parent


class TestM217AutotalkAndDocsStatic(unittest.TestCase):
    def test_readme_and_video_index_use_demo_v4_and_local_open_notes(self) -> None:
        readme = (APP_DIR / "README.md").read_text(encoding="utf-8")
        self.assertIn("open docs/video/index.html", readme)
        self.assertIn("open docs/deck/index.html", readme)
        self.assertIn("demo_v4.mp4", readme)

        video_html = (APP_DIR / "docs" / "video" / "index.html").read_text(encoding="utf-8")
        self.assertIn('<source src="demo_v4.mp4"', video_html)
        self.assertNotIn("demo_draft.mp4</code> keeps burnt-in English subtitles as the default", video_html)

    def test_autotalk_html_has_live_ready_banner_and_disables_send(self) -> None:
        at_html = (APP_DIR / "web" / "autotalk.html").read_text(encoding="utf-8")
        self.assertIn("atNoKeyBanner", at_html)
        self.assertIn("live_ready", at_html)
        self.assertIn("sendOutBtn", at_html)


if __name__ == "__main__":
    unittest.main()
