"""M316 (zero API): lock down README numeric claims against code and evals/."""

from __future__ import annotations

from pathlib import Path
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


if __name__ == "__main__":
    unittest.main()
