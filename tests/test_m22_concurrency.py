"""Zero-credit unit tests for M22 WS open spacing pacer and concurrent-room cap.

Run from workspace root:
    python3 -m unittest app/tests/test_m22_concurrency.py -v
"""

from __future__ import annotations

import asyncio
from pathlib import Path
import sys
import tempfile
import time
import unittest

from aiohttp.test_utils import TestClient, TestServer

APP_DIR = Path(__file__).resolve().parent.parent
if str(APP_DIR) not in sys.path:
    sys.path.insert(0, str(APP_DIR))

from calls_translator import config, sarvam_client, server  # noqa: E402


class TestConcurrencyAndBurstSafety(unittest.TestCase):
    def test_ws_open_pacer_spaces_concurrent_opens(self):
        async def run():
            stamps: list[float] = []

            async def worker():
                await sarvam_client.acquire_ws_open_slot(min_spacing_s=0.06)
                stamps.append(time.monotonic())

            await asyncio.gather(worker(), worker(), worker())
            self.assertEqual(len(stamps), 3)
            self.assertGreaterEqual(stamps[1] - stamps[0], 0.05)
            self.assertGreaterEqual(stamps[2] - stamps[1], 0.05)

        asyncio.run(run())

    def test_concurrent_room_cap_returns_503_without_burning_quota(self):
        async def run():
            with tempfile.TemporaryDirectory() as td:
                cfg = config.Settings(
                    sarvam_api_key="dummy_key",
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
                    usage_path=Path(td) / "u.jsonl",
                    cache_dir=Path(td),
                    max_concurrent_rooms=2,
                )
                app = server.create_app(cfg)
                mgr = app[server.MANAGER_KEY]
                async with TestClient(TestServer(app)) as client:
                    r1 = await client.post("/api/rooms", json={"lang_a": "en-IN", "lang_b": "kn-IN"})
                    self.assertEqual(r1.status, 201)
                    rid1 = (await r1.json())["room_id"]
                    r2 = await client.post("/api/rooms", json={"lang_a": "en-IN", "lang_b": "hi-IN"})
                    self.assertEqual(r2.status, 201)

                    # 3rd concurrent room rejected with friendly 503 busy message
                    r3 = await client.post("/api/rooms", json={"lang_a": "en-IN", "lang_b": "te-IN"})
                    self.assertEqual(r3.status, 503)
                    body3 = await r3.json()
                    self.assertIn("busy", body3["error"].lower())

                    # Status shows active_rooms=2, max_concurrent_rooms=2, and daily quota only counted 2
                    st = await (await client.get("/api/status")).json()
                    self.assertEqual(st["active_rooms"], 2)
                    self.assertEqual(st["max_concurrent_rooms"], 2)
                    self.assertEqual(st["limits"]["calls_today"], 2)

                    # Closing room 1 frees a slot immediately
                    await mgr.get(rid1).close()
                    r4 = await client.post("/api/rooms", json={"lang_a": "en-IN", "lang_b": "ta-IN"})
                    self.assertEqual(r4.status, 201)

        asyncio.run(run())


if __name__ == "__main__":
    unittest.main()


class TestAbandonedRoomsReleaseSlots(unittest.TestCase):
    def test_unjoined_rooms_stop_counting_after_grace(self):
        import time as _time
        from calls_translator import room as room_mod

        class _R:
            def __init__(self, created_at, sockets=None):
                self.created_at = created_at
                self.sockets = sockets or {}
                self.ended = False

        mgr = room_mod.RoomManager.__new__(room_mod.RoomManager)
        now = _time.time()
        mgr.rooms = {
            "fresh": _R(now - 10),
            "abandoned": _R(now - 600),
            "live": _R(now - 600, sockets={"caller": object()}),
        }
        self.assertEqual(mgr.active_count(now=now), 2)
