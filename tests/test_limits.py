"""Release abuse/limits audit tests for Calls Translator (M44, ZERO Sarvam API calls).

Covers:
  - Daily call cap enforced (HTTP 429)
  - Per-call max duration ends call cleanly with `limit_reached`
  - Max concurrent rooms enforced (HTTP 503)
  - Per-IP burst rate limit (30 req/min/IP) on `/api/*` and `/ws/*` joins
  - `X-Forwarded-For` / `CF-Connecting-IP` trusted ONLY from loopback tunnel (`127.0.0.1` / `::1`)
  - Oversized request bodies (> 4 MB `client_max_size`) rejected (HTTP 413) on `/api/autotalk` and `/api/memories`
"""

from __future__ import annotations

import asyncio
import json
from pathlib import Path
import sys
import tempfile
import time
import unittest
from unittest.mock import MagicMock, patch

from aiohttp.test_utils import TestClient, TestServer

APP_DIR = Path(__file__).resolve().parent.parent
if str(APP_DIR) not in sys.path:
    sys.path.insert(0, str(APP_DIR))

from calls_translator import config, server  # noqa: E402


class _FakeSTT:
    def __init__(self, *a, **k) -> None:
        pass

    async def connect(self) -> None:
        return None

    async def finish(self) -> None:
        return None

    def flush_usage(self, note: str = "") -> None:
        return None

    async def close(self, note: str = "") -> None:
        return None

    async def events(self):
        if False:
            yield {}


class _FakeTTS:
    def __init__(self, *a, **k) -> None:
        pass

    async def connect(self) -> None:
        return None

    async def close(self) -> None:
        return None


def _make_cfg(td: str, **overrides) -> config.Settings:
    base = {
        **config.Settings.from_env().__dict__,
        "sarvam_api_key": "",
        "cache_dir": Path(td) / "caches",
        "usage_path": Path(td) / "usage.jsonl",
        "max_daily_calls": 20,
        "max_calls_per_ip_day": 10,
        "max_call_seconds": 180,
        "max_concurrent_rooms": 4,
        "api_ip_rpm": 30,
        "demo_disabled": False,
    }
    base.update(overrides)
    return config.Settings(**base)


class TestReleaseLimits(unittest.IsolatedAsyncioTestCase):
    async def test_client_ip_trusts_forwarded_only_from_loopback(self) -> None:
        # Non-loopback remote trying to spoof X-Forwarded-For -> ignored!
        req_ext = MagicMock()
        req_ext.remote = "203.0.113.9"
        req_ext.headers = {"X-Forwarded-For": "10.0.0.1", "CF-Connecting-IP": "10.0.0.2"}
        self.assertEqual(server._client_ip(req_ext), "203.0.113.9")

        # Loopback tunnel proxy -> forwarded header trusted!
        req_local = MagicMock()
        req_local.remote = "127.0.0.1"
        req_local.headers = {"X-Forwarded-For": "198.51.100.7, 127.0.0.1"}
        self.assertEqual(server._client_ip(req_local), "198.51.100.7")

    async def test_daily_cap_and_concurrent_room_cap(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            app = server.create_app(_make_cfg(td, max_daily_calls=3, max_calls_per_ip_day=10, max_concurrent_rooms=2))
            async with TestClient(TestServer(app)) as client:
                r1 = await client.post("/api/rooms", json={"lang_a": "en-IN", "lang_b": "kn-IN"})
                r2 = await client.post("/api/rooms", json={"lang_a": "en-IN", "lang_b": "kn-IN"})
                self.assertEqual(r1.status, 201)
                self.assertEqual(r2.status, 201)
                # 3rd active room hits concurrent room cap (503)
                r3 = await client.post("/api/rooms", json={"lang_a": "en-IN", "lang_b": "kn-IN"})
                self.assertEqual(r3.status, 503)

                # Close active rooms so concurrent cap clears, then hit daily cap (429)
                for room in app[server.MANAGER_KEY].rooms.values():
                    await room.close()
                r4 = await client.post("/api/rooms", json={"lang_a": "en-IN", "lang_b": "kn-IN"})
                self.assertEqual(r4.status, 201)
                for room in app[server.MANAGER_KEY].rooms.values():
                    await room.close()
                r5 = await client.post("/api/rooms", json={"lang_a": "en-IN", "lang_b": "kn-IN"})
                self.assertEqual(r5.status, 429)

    async def test_per_ip_rate_limit_on_api_and_ws_join(self) -> None:
        with tempfile.TemporaryDirectory() as td, \
             patch("calls_translator.room.PersistentSTTStream", _FakeSTT), \
             patch("calls_translator.room.PersistentTTSStream", _FakeTTS):
            app = server.create_app(_make_cfg(td, api_ip_rpm=30))
            async with TestClient(TestServer(app)) as client:
                # Create a room from IP B first so IP A uses all 30 req/min cleanly
                rr = await client.post(
                    "/api/rooms",
                    headers={"X-Forwarded-For": "198.51.100.2"},
                    json={"lang_a": "en-IN", "lang_b": "kn-IN"},
                )
                self.assertEqual(rr.status, 201)
                rid = (await rr.json())["room_id"]

                # IP A makes 30 /api/status calls -> all 200
                for _ in range(30):
                    r = await client.get("/api/status", headers={"X-Forwarded-For": "198.51.100.1"})
                    self.assertEqual(r.status, 200)
                # 31st /api call from IP A -> 429
                r_block = await client.get("/api/status", headers={"X-Forwarded-For": "198.51.100.1"})
                self.assertEqual(r_block.status, 429)
                # WS join from IP A -> also 429
                r_ws = await client.get(f"/ws/call/{rid}/caller", headers={"X-Forwarded-For": "198.51.100.1"})
                self.assertEqual(r_ws.status, 429)
                # IP B is unaffected
                r_other = await client.get("/api/status", headers={"X-Forwarded-For": "198.51.100.2"})
                self.assertEqual(r_other.status, 200)

    async def test_max_call_duration_closes_cleanly_with_message(self) -> None:
        with tempfile.TemporaryDirectory() as td, \
             patch("calls_translator.room.PersistentSTTStream", _FakeSTT), \
             patch("calls_translator.room.PersistentTTSStream", _FakeTTS):
            app = server.create_app(_make_cfg(td, max_call_seconds=1))
            async with TestClient(TestServer(app)) as client:
                rid = (await (await client.post("/api/rooms", json={"lang_a": "en-IN", "lang_b": "kn-IN"})).json())["room_id"]
                room = app[server.MANAGER_KEY].get(rid)
                async with client.ws_connect(f"/ws/call/{rid}/caller") as ws:
                    msg = json.loads((await ws.receive()).data)
                    self.assertEqual(msg["type"], "ready")
                    room.started_at = time.monotonic() - 5.0
                    await ws.send_json({"type": "ping"})
                    got_limit = False
                    for _ in range(5):
                        m = json.loads((await ws.receive()).data)
                        if m.get("type") == "limit_reached":
                            got_limit = True
                            self.assertIn("limit", m["message"].lower())
                            break
                    self.assertTrue(got_limit)

    async def test_oversized_bodies_rejected_on_autotalk_and_memories(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            app = server.create_app(_make_cfg(td))
            big_body = json.dumps({"text": "a" * (4 * 1024 * 1024 + 4096)}).encode("utf-8")
            async with TestClient(TestServer(app)) as client:
                r_at = await client.post("/api/autotalk", data=big_body, headers={"Content-Type": "application/json"})
                self.assertEqual(r_at.status, 413)
                r_mem = await client.post("/api/memories", data=big_body, headers={"Content-Type": "application/json"})
                self.assertEqual(r_mem.status, 413)
                # Also verify Auto-Talk character guard rejects >500 chars with 400
                r_chars = await client.post("/api/autotalk", json={"text": "a" * 501, "lang_a": "en-IN", "lang_b": "kn-IN"})
                self.assertEqual(r_chars.status, 400)


if __name__ == "__main__":
    unittest.main()
