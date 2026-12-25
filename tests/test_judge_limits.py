"""Zero-credit tests for hosted-demo judge protection limits (M8).

Verifies:
  - 20/day global cap (HTTP 429 on 21st room)
  - Per-IP daily cap (HTTP 429 on same IP; different IP allowed)
  - Kill switch DEMO_DISABLED=1 (HTTP 429 + WS error & close)
  - Max call duration cap (`max_call_seconds` emits `limit_reached`)

Run from workspace root:
    python3 -m unittest app/tests/test_judge_limits.py -v
"""

from __future__ import annotations

import asyncio
import json
from pathlib import Path
import sys
import tempfile
import time
import unittest
from aiohttp.test_utils import TestClient, TestServer

APP_DIR = Path(__file__).resolve().parent.parent
if str(APP_DIR) not in sys.path:
    sys.path.insert(0, str(APP_DIR))

from calls_translator import config, server  # noqa: E402


def _make_cfg(td: str, *, max_daily: int = 20, max_ip: int = 10, max_sec: int = 180, disabled: bool = False) -> config.Settings:
    return config.Settings(
        sarvam_api_key="dummy_never_used",
        host="127.0.0.1",
        port=0,
        vad_silence_ms=200,
        echo_hangover_ms=250,
        speculative_min_stable=2,
        enable_speculative=True,
        enable_clause_tts=True,
        translator_engine="llm_stream",
        utterance_merge_ms=600,
        max_call_seconds=max_sec,
        max_daily_calls=max_daily,
        max_calls_per_ip_day=max_ip,
        demo_disabled=disabled,
        usage_path=Path(td) / "usage.jsonl",
        cache_dir=Path(td) / "cache",
        max_concurrent_rooms=30,
    )


class TestJudgeLimits(unittest.TestCase):
    def test_daily_20_cap_and_per_ip_10_cap(self):
        async def run():
            with tempfile.TemporaryDirectory() as td:
                app = server.create_app(_make_cfg(td, max_daily=20, max_ip=10))
                async with TestClient(TestServer(app)) as client:
                    # IP A: 10 allowed, 11th blocked
                    for _ in range(10):
                        r = await client.post("/api/rooms", headers={"X-Forwarded-For": "10.0.0.1"}, json={"lang_a": "en-IN", "lang_b": "kn-IN"})
                        self.assertEqual(r.status, 201)
                    r_ip = await client.post("/api/rooms", headers={"X-Forwarded-For": "10.0.0.1"}, json={"lang_a": "en-IN", "lang_b": "kn-IN"})
                    self.assertEqual(r_ip.status, 429)
                    self.assertIn("device", (await r_ip.json())["error"].lower())

                    # IP B: next 10 allowed -> hits global 20/day cap
                    for _ in range(10):
                        r = await client.post("/api/rooms", headers={"X-Forwarded-For": "10.0.0.2"}, json={"lang_a": "en-IN", "lang_b": "kn-IN"})
                        self.assertEqual(r.status, 201)
                    r_day = await client.post("/api/rooms", headers={"X-Forwarded-For": "10.0.0.3"}, json={"lang_a": "en-IN", "lang_b": "kn-IN"})
                    self.assertEqual(r_day.status, 429)
                    self.assertIn("20", (await r_day.json())["error"])

        asyncio.run(run())

    def test_kill_switch_blocks_http_and_ws(self):
        async def run():
            with tempfile.TemporaryDirectory() as td:
                app = server.create_app(_make_cfg(td, disabled=True))
                async with TestClient(TestServer(app)) as client:
                    st = await (await client.get("/api/status")).json()
                    self.assertTrue(st["limits"]["disabled"])
                    r = await client.post("/api/rooms", json={"lang_a": "en-IN", "lang_b": "kn-IN"})
                    self.assertEqual(r.status, 429)
                    # Force a room into manager to verify WS kill switch too
                    room = app[server.MANAGER_KEY].create_room("en-IN", "kn-IN")
                    async with client.ws_connect(f"/ws/call/{room.room_id}/caller") as ws:
                        msg = json.loads((await ws.receive()).data)
                        self.assertEqual(msg["type"], "error")
                        self.assertIn("paused", msg["message"].lower())

        asyncio.run(run())

    def test_max_call_duration_emits_limit_reached(self):
        async def run():
            with tempfile.TemporaryDirectory() as td:
                app = server.create_app(_make_cfg(td, max_sec=1))
                async with TestClient(TestServer(app)) as client:
                    room_data = await (await client.post("/api/rooms", json={"lang_a": "en-IN", "lang_b": "kn-IN"})).json()
                    rid = room_data["room_id"]
                    room = app[server.MANAGER_KEY].get(rid)
                    async with client.ws_connect(f"/ws/call/{rid}/caller") as ws:
                        # Receive ready (or TTS warmup error since dummy key)
                        for _ in range(3):
                            m = json.loads((await ws.receive()).data)
                            if m.get("type") == "ready":
                                break
                        # Backdate start so the very next frame hits max_call_seconds=1
                        room.started_at = time.monotonic() - 5.0
                        await ws.send_json({"type": "ping"})
                        for _ in range(5):
                            m = json.loads((await ws.receive()).data)
                            if m.get("type") == "limit_reached":
                                self.assertIn("limit", m["message"].lower())
                                return
                        self.fail("Expected limit_reached event!")

        asyncio.run(run())


if __name__ == "__main__":
    unittest.main()
