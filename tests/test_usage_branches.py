"""M100 (zero API): Tests for calls_translator/usage.py CLI and edge branches.

Uses temp files exclusively; never touches app/usage.jsonl.
"""

from __future__ import annotations

import contextlib
import io
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

APP_DIR = Path(__file__).resolve().parent.parent
if str(APP_DIR) not in sys.path:
    sys.path.insert(0, str(APP_DIR))

from calls_translator import usage  # noqa: E402


class TestUsageBranches(unittest.TestCase):
    def test_missing_usage_file_returns_zero_summary_and_cost(self):
        with tempfile.TemporaryDirectory() as td:
            missing = Path(td) / "does_not_exist.jsonl"
            summary = usage.summarize_usage(missing, date_str="2026-12-26")
            self.assertEqual(summary.total_calls, 0)
            self.assertEqual(summary.total_credits, 0.0)
            self.assertEqual(summary.remaining_credits, usage.STARTING_CREDITS)
            self.assertFalse(summary.freeze_active)
            self.assertFalse(summary.daily_cap_reached)

            cost = usage.summarize_cost_per_minute(missing)
            self.assertEqual(cost["rooms_analyzed"], 0)
            self.assertEqual(cost["inr_per_twoway_call_min"], 0.0)

    def test_corrupt_and_blank_jsonl_lines_skipped(self):
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "usage.jsonl"
            rows = [
                "",
                "{not valid json",
                json.dumps({
                    "date": "2026-12-26",
                    "api": "stt",
                    "model": "saaras:v4",
                    "audio_sec": 40.0,
                    "est_credits": 0.3333,
                    "note": "room:r1:caller",
                }),
                "   ",
                json.dumps({
                    "date": "2026-12-26",
                    "api": "stt",
                    "model": "saaras:v4",
                    "audio_sec": 40.0,
                    "est_credits": 0.3333,
                    "note": "room:r1:callee",
                }),
                "corrupt trailing line",
                json.dumps({
                    "date": "2026-12-26",
                    "api": "tts",
                    "model": "bulbul:v4-flash",
                    "chars": 100,
                    "est_credits": 0.2,
                    "note": "room:r1:caller",
                }),
            ]
            p.write_text("\n".join(rows) + "\n", encoding="utf-8")

            summary = usage.summarize_usage(p, date_str="2026-12-26")
            self.assertEqual(summary.total_calls, 3)
            self.assertEqual(summary.today_calls, 3)
            self.assertAlmostEqual(summary.total_credits, 0.8666, places=4)
            self.assertEqual(set(summary.by_api.keys()), {"stt", "tts"})

            cost = usage.summarize_cost_per_minute(p)
            self.assertEqual(cost["rooms_analyzed"], 1)
            self.assertEqual(cost["full_calls_ge_30s"], 1)
            self.assertGreater(cost["inr_per_twoway_call_min"], 0.0)
            self.assertGreater(cost["full_calls_inr_per_min"], 0.0)

    def test_estimate_credits_unknown_api_and_format_line_flags(self):
        self.assertEqual(usage.estimate_credits("unknown_api", chars=500), 0.0)
        flagged = usage.UsageSummary(
            date="2026-12-26",
            today_credits=130.0,
            total_credits=600.0,
            remaining_credits=500.0,
            daily_cap=120.0,
            today_calls=10,
            total_calls=50,
            by_api={"tts": 600.0},
            freeze_active=True,
            daily_cap_reached=True,
        )
        line = flagged.format_line()
        self.assertIn("FREEZE(<520)", line)
        self.assertIn("DAILY_CAP_REACHED", line)

    def test_main_cli_cost_and_json_output_from_temp_file(self):
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "usage.jsonl"
            p.write_text(
                "\n".join([
                    json.dumps({
                        "date": "2026-12-26",
                        "api": "stt",
                        "audio_sec": 60.0,
                        "est_credits": 0.5,
                        "note": "room:r9:caller",
                    }),
                    "{bad",
                    json.dumps({
                        "date": "2026-12-26",
                        "api": "llm",
                        "est_credits": 0.1,
                        "note": "room:r9:caller",
                    }),
                ]) + "\n",
                encoding="utf-8",
            )
            buf = io.StringIO()
            with patch.object(usage, "DEFAULT_USAGE_PATH", p), \
                 contextlib.redirect_stdout(buf):
                rc = usage.main(["--cost", "--json"])
            self.assertEqual(rc, 0)
            out = buf.getvalue()
            self.assertIn("by_api:", out)
            self.assertIn("cost_per_min:", out)
            json_start = out.index("{")
            payload = json.loads(out[json_start:])
            self.assertEqual(payload["total_calls"], 2)
            self.assertEqual(payload["cost_per_minute"]["rooms_analyzed"], 1)


if __name__ == "__main__":
    unittest.main()
