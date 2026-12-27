"""M316 (zero API): lock down README numeric claims against code and evals/."""

from __future__ import annotations

from pathlib import Path
import re
import sys
import unittest

APP_DIR = Path(__file__).resolve().parent.parent
if str(APP_DIR) not in sys.path:
    sys.path.insert(0, str(APP_DIR))

from calls_translator.room import CallRoom  # noqa: E402


class TestReadmeClaims(unittest.TestCase):
    def test_readme_has_no_flagged_overclaims_and_matches_slow_pace(self) -> None:
        readme = (APP_DIR / "README.md").read_text(encoding="utf-8")
        self.assertNotIn("16% slower", readme)
        self.assertNotIn("502 ms", readme)
        self.assertNotIn("between any two languages", readme)
        pct = round((1.0 - CallRoom.SLOW_VOICE_PACE) * 100)
        self.assertIn(f"{pct}% slower", readme)

    def test_quoted_i18n_key_count_matches_web_i18n_js(self) -> None:
        i18n = (APP_DIR / "web" / "i18n.js").read_text(encoding="utf-8")
        m = re.search(r"'en-IN':\s*\{(.*?)\n  \},", i18n, re.S)
        self.assertIsNotNone(m)
        actual_keys = len(re.findall(r"^\s*([A-Za-z0-9_]+):", m.group(1), re.M))
        for rel in ("docs/SUBMISSION.md", "docs/JUDGE_WALKTHROUGH.md"):
            text = (APP_DIR / rel).read_text(encoding="utf-8")
            quoted = [int(n) for n in re.findall(r"`(\d+)`\s+keys", text)]
            self.assertTrue(quoted, f"No quoted key count found in {rel}")
            for n in quoted:
                self.assertEqual(n, actual_keys, f"{rel} quotes {n} keys, web/i18n.js has {actual_keys}")


if __name__ == "__main__":
    unittest.main()
