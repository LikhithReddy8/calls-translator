"""M176 (zero API): Unit tests for POST /api/rooms/{room}/decline."""

from __future__ import annotations

import asyncio
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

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

    async def send_audio(self, _data: bytes) -> None:
        return None

    async def finish(self) -> None:
        return None

    def flush_usage(self, note: str = "") -> None:
        return None

    async def close(self, note: str = "") -> None:
        return None

    async def events(self):
        await asyncio.sleep(30)
        if False:
            yield {}


class _FakeTTS:
    def __init__(self, *a, **k) -> None:
        pass

    async def connect(self) -> None:
        return None

    async def close(self) -> None:
        return None


def _cfg(td: str) -> config.Settings:
    return config.Settings(
        sarvam_api_key="",
        host="127.0.0.1",
        port=0,
        vad_silence_ms=200,
        echo_hangover_ms=250,
        speculative_min_stable=2,
        enable_speculative=False,
        enable_clause_tts=True,
        translator_engine="llm_stream",
        utterance_merge_ms=600,
        max_call_seconds=180,
        max_daily_calls=20,
        max_calls_per_ip_day=20,
        demo_disabled=False,
        usage_path=Path(td) / "usage.jsonl",
        cache_dir=Path(td) / "caches",
    )


class TestDeclineRoomM176(unittest.TestCase):
    def test_decline_404_unknown_and_ended_200_idempotent_and_broadcasts(self):
        async def run():
            with tempfile.TemporaryDirectory() as td, \
                 patch("calls_translator.room.PersistentSTTStream", _FakeSTT), \
                 patch("calls_translator.room.PersistentTTSStream", _FakeTTS):
                app = server.create_app(_cfg(td))
                async with TestClient(TestServer(app)) as client:
                    # Unknown room -> 404
                    r_missing = await client.post("/api/rooms/does-not-exist/decline")
                    self.assertEqual(r_missing.status, 404)

                    # Live room -> create, connect caller, decline twice (idempotent)
                    r_create = await client.post(
                        "/api/rooms",
                        json={"lang_a": "en-IN", "lang_b": "kn-IN"},
                    )
                    self.assertEqual(r_create.status, 201)
                    rid = (await r_create.json())["room_id"]

                    ws = await client.ws_connect(f"/ws/call/{rid}/caller")
                    try:
                        # Drain initial ready/participants frames
                        got_ready = False
                        for _ in range(5):
                            m = await ws.receive_json(timeout=2)
                            if m.get("type") == "ready":
                                got_ready = True
                                break
                        self.assertTrue(got_ready)

                        r1 = await client.post(f"/api/rooms/{rid}/decline")
                        self.assertEqual(r1.status, 200)
                        self.assertEqual(await r1.json(), {"ok": True, "declined": True})

                        got_declined = False
                        for _ in range(5):
                            m = await ws.receive_json(timeout=2)
                            if m.get("type") == "declined":
                                got_declined = True
                                break
                        self.assertTrue(got_declined)

                        # Idempotent second decline -> still 200
                        r2 = await client.post(f"/api/rooms/{rid}/decline")
                        self.assertEqual(r2.status, 200)

                        info = await (await client.get(f"/api/rooms/{rid}")).json()
                        self.assertTrue(info["declined"])
                    finally:
                        await ws.close()

                    # Callee already answered -> 409, the live call is not touched
                    r_c = await client.post("/api/rooms", json={"lang_a": "en-IN", "lang_b": "kn-IN"})
                    rid2 = (await r_c.json())["room_id"]
                    room2 = app[server.MANAGER_KEY].get(rid2)
                    room2.sockets["callee"] = object()
                    r_live = await client.post(f"/api/rooms/{rid2}/decline")
                    self.assertEqual(r_live.status, 409)
                    self.assertFalse(room2.declined)
                    room2.sockets.pop("callee", None)

                    # M178: Callee joined once then briefly disconnected (reconnect gap) -> still 409
                    r_c3 = await client.post("/api/rooms", json={"lang_a": "en-IN", "lang_b": "kn-IN"})
                    rid3 = (await r_c3.json())["room_id"]
                    ws_caller3 = await client.ws_connect(f"/ws/call/{rid3}/caller")
                    ws_callee3 = await client.ws_connect(f"/ws/call/{rid3}/callee")
                    for _ in range(5):
                        m3 = await ws_callee3.receive_json(timeout=2)
                        if m3.get("type") == "ready":
                            break
                    await ws_callee3.close()
                    room3 = app[server.MANAGER_KEY].get(rid3)
                    self.assertIsNotNone(room3)
                    for _ in range(40):
                        if "callee" not in room3.sockets:
                            break
                        await asyncio.sleep(0.025)
                    self.assertNotIn("callee", room3.sockets)
                    self.assertTrue(room3.callee_ever_joined)
                    r_reconn = await client.post(f"/api/rooms/{rid3}/decline")
                    self.assertEqual(r_reconn.status, 409)
                    self.assertFalse(room3.declined)
                    await ws_caller3.close()

                    # Ended room -> 404
                    room = app[server.MANAGER_KEY].get(rid)
                    if room is not None:
                        room.ended = True
                    r_ended = await client.post(f"/api/rooms/{rid}/decline")
                    self.assertEqual(r_ended.status, 404)

        asyncio.run(run())


if __name__ == "__main__":
    unittest.main()
