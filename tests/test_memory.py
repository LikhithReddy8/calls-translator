"""Zero-credit unit tests for M4 Call Memory, Care Nudges, Streak, and HTTP routes.

Run from workspace root:
    python3 -m unittest app/tests/test_memory.py -v
"""

from __future__ import annotations

import asyncio
from pathlib import Path
import sys
import tempfile
import unittest

from aiohttp.test_utils import TestClient, TestServer

APP_DIR = Path(__file__).resolve().parent.parent
if str(APP_DIR) not in sys.path:
    sys.path.insert(0, str(APP_DIR))

from calls_translator import autotalk, config, memory, server  # noqa: E402


class TestMemoryAndCare(unittest.TestCase):
    def test_extract_care_items(self):
        transcript = [
            {"role": "caller", "src_text": "Did you take your BP tablet and Dolo 650?", "tgt_text": "BP tablet ತಗೊಂಡ್ರಾ?"},
            {"role": "callee", "src_text": "Amma will bring Metformin tomorrow morning.", "tgt_text": "Amma will bring Metformin tomorrow morning."},
            {"role": "caller", "src_text": "Weather is nice.", "tgt_text": "ಹವಾಮಾನ ಚೆನ್ನಾಗಿದೆ."},
        ]
        health, promises = memory.extract_care_items(transcript)
        self.assertTrue(any("BP tablet" in h for h in health))
        self.assertTrue(any("Metformin" in p for p in promises))
        # Deduplication when src_text and tgt_text are identical
        self.assertEqual(len(promises), 1)

    def test_reminder_dedup_across_health_and_promises(self):
        async def run():
            with tempfile.TemporaryDirectory() as td:
                cfg = config.Settings(
                    sarvam_api_key="", host="127.0.0.1", port=0,
                    vad_silence_ms=200, echo_hangover_ms=250, speculative_min_stable=2,
                    enable_speculative=True, enable_clause_tts=True,
                    translator_engine="llm_stream", utterance_merge_ms=600,
                    max_call_seconds=180, max_daily_calls=5, max_calls_per_ip_day=5,
                    demo_disabled=False, usage_path=Path(td) / "u.jsonl", cache_dir=Path(td),
                )
                store = memory.MemoryStore(Path(td))
                svc = memory.MemoryService(cfg, store)
                try:
                    mem, rems = await svc.create_memory(
                        room_id="r1", lang_a="en-IN", lang_b="kn-IN",
                        transcript=[
                            {"role": "caller", "src_text": "Amma will bring Metformin tomorrow.", "tgt_text": "Amma will bring Metformin tomorrow."},
                        ],
                        synthesize_recap=False,
                    )
                    self.assertFalse(mem.used_llm)
                    self.assertEqual(mem.fallback_reason, "missing_api_key")
                    self.assertEqual(len(rems), 1)
                finally:
                    await svc.close()

        asyncio.run(run())

    def test_streak_dedup_consecutive_and_reset(self):
        # Multiple calls same day count once; consecutive ending yesterday still active.
        s = memory.compute_streak(
            ["2026-12-22", "2026-12-23", "2026-12-23", "2026-12-24"],
            today_ist="2026-12-25",
            weekly_goal=3,
        )
        self.assertEqual(s["current_streak_days"], 3)
        self.assertEqual(s["longest_streak_days"], 3)
        self.assertEqual(s["calls_last_7_days"], 3)
        self.assertTrue(s["goal_met"])
        self.assertEqual(s["next_suggested_call"], "2026-12-25")

        # Missed a day -> current streak resets to 0
        s2 = memory.compute_streak(["2026-12-20", "2026-12-21"], today_ist="2026-12-25", weekly_goal=3)
        self.assertEqual(s2["current_streak_days"], 0)
        self.assertEqual(s2["longest_streak_days"], 2)
        self.assertFalse(s2["goal_met"])

    def test_parse_memory_json_fenced(self):
        raw = '```json\n{"summary_a": "Warm call.", "summary_b": "ಉತ್ತಮ ಕರೆ.", "highlights": ["ate lunch"], "health_mentions": [], "promises": []}\n```'
        parsed = memory.parse_memory_json(raw)
        self.assertEqual(parsed["summary_a"], "Warm call.")
        self.assertEqual(parsed["summary_b"], "ಉತ್ತಮ ಕರೆ.")

    def test_memory_routes_fallback_cache_and_toggle(self):
        async def run():
            with tempfile.TemporaryDirectory() as td:
                cfg = config.Settings(
                    sarvam_api_key="dummy_secret_never_leak",
                    host="127.0.0.1",
                    port=0,
                    vad_silence_ms=200,
                    echo_hangover_ms=250,
                    speculative_min_stable=2,
                    enable_speculative=True,
                    enable_clause_tts=True,
                    translator_engine="llm_stream",
                    utterance_merge_ms=600,
                    max_call_seconds=180,
                    max_daily_calls=10,
                    max_calls_per_ip_day=10,
                    demo_disabled=False,
                    usage_path=Path(td) / "usage.jsonl",
                    cache_dir=Path(td) / "cache",
                )
                app = server.create_app(cfg)
                svc = app[server.MEMORY_KEY]
                recap_wav = autotalk.wrap_pcm16_wav(b"\x01\x00" * 640)

                async def fake_llm(*_a, **_kw):
                    return None  # verify zero-cost template fallback!

                async def fake_recap(*_a, **_kw):
                    return recap_wav

                svc._summarize_with_llm = fake_llm
                svc._synthesize_recap_wav = fake_recap

                async with TestClient(TestServer(app)) as client:
                    r_page = await client.get("/memories")
                    self.assertEqual(r_page.status, 200)
                    self.assertNotIn("dummy_secret_never_leak", await r_page.text())

                    r_create = await client.post(
                        "/api/memories",
                        json={
                            "lang_a": "en-IN",
                            "lang_b": "kn-IN",
                            "source": "demo",
                            "transcript": [
                                {"role": "caller", "src_text": "Did you take your BP tablet?", "tgt_text": "BP tablet ತಗೊಂಡ್ರಾ?"},
                                {"role": "callee", "src_text": "Call me Sunday.", "tgt_text": "Call me Sunday."},
                            ],
                        },
                    )
                    self.assertEqual(r_create.status, 201)
                    data = await r_create.json()
                    mem = data["memory"]
                    self.assertFalse(mem["used_llm"])
                    self.assertTrue(mem["recap_audio_ready"])
                    self.assertGreaterEqual(len(data["reminders"]), 2)

                    r_wav = await client.get(mem["recap_audio_url"])
                    self.assertEqual(r_wav.status, 200)
                    self.assertEqual(await r_wav.read(), recap_wav)

                    rid = data["reminders"][0]["reminder_id"]
                    r_tog = await client.post(f"/api/reminders/{rid}/toggle")
                    self.assertEqual(r_tog.status, 200)
                    self.assertTrue((await r_tog.json())["done"])

                    r_all = await client.get("/api/memories")
                    all_json = await r_all.json()
                    self.assertEqual(len(all_json["memories"]), 1)
                    self.assertEqual(all_json["streak"]["current_streak_days"], 1)

        asyncio.run(run())


if __name__ == "__main__":
    unittest.main()
