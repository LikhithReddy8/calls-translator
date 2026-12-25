"""Short soak test for pytest (< 20 s, M47, ZERO Sarvam API calls)."""

from __future__ import annotations

from pathlib import Path
import sys
import unittest

APP_DIR = Path(__file__).resolve().parent.parent
if str(APP_DIR) not in sys.path:
    sys.path.insert(0, str(APP_DIR))

from scripts.soak_m47 import run_soak  # noqa: E402


class TestSoakShort(unittest.IsolatedAsyncioTestCase):
    async def test_soak_returns_all_counters_to_baseline(self) -> None:
        rep = await run_soak(long_turns=25, short_calls=5, write_md=False)
        base = rep["baseline"]
        after = rep["after"]

        self.assertLessEqual(after["tasks"], base["tasks"])
        self.assertEqual(after["active_rooms"], 0)
        self.assertEqual(after["stored_rooms"], 0)
        self.assertEqual(after["open_tts_streams"], 0)
        self.assertEqual(after["voice_samples_bytes"], 0)
        self.assertEqual(after["voice_refs_count"], 0)
        self.assertEqual(after["spec_inflight"], 0)
        # RSS stays tightly bounded (< +25 MB even after GC)
        self.assertLess(after["rss_mb"] - base["rss_mb"], 25.0)


if __name__ == "__main__":
    unittest.main()
