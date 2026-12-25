"""M80 (zero API): Verify every `#id` in docs/JUDGE_WALKTHROUGH.md exists in web/*.html."""

from __future__ import annotations

from pathlib import Path
import re
import unittest

APP_DIR = Path(__file__).resolve().parent.parent
WALKTHROUGH_PATH = APP_DIR / "docs" / "JUDGE_WALKTHROUGH.md"
WEB_DIR = APP_DIR / "web"


class TestWalkthroughIds(unittest.TestCase):
    def test_all_walkthrough_ids_exist_in_web_html(self):
        md = WALKTHROUGH_PATH.read_text(encoding="utf-8")
        doc_ids = sorted(set(re.findall(r"`#([A-Za-z0-9_-]+)`", md)))
        self.assertGreater(len(doc_ids), 0, "Expected at least one `#id` in JUDGE_WALKTHROUGH.md")

        html_ids: set[str] = set()
        for html_file in WEB_DIR.glob("*.html"):
            html_ids.update(re.findall(r'id="([A-Za-z0-9_-]+)"', html_file.read_text(encoding="utf-8")))

        missing = [i for i in doc_ids if i not in html_ids]
        self.assertEqual(missing, [], f"JUDGE_WALKTHROUGH.md references missing web/*.html ids: {missing}")


if __name__ == "__main__":
    unittest.main()
