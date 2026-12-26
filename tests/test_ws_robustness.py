"""WebSocket robustness & fuzz tests for /ws/call/{room}/{role} (M43, ZERO Sarvam API calls).

Stubs STT/TTS/LLM clients and hammers a real aiohttp CallRoom server with:
  1. Malformed JSON and non-dict JSON ("[]", "null", "42")
  2. Unknown control message types
  3. Wrong field types (`own_voice: {"enabled": "yes"}`, `roman_captions: {}`, `slow_voice: {"enabled": "no"}`, `mute: {"value": "maybe"}`)
  4. Oversized text frame (> 1 MB) -> closed cleanly without crashing server or peer
  5. Binary frames before peer joins and odd-byte-length binary frames (1 B, 3 B, 0 B)
  6. Rapid join/leave x50
  7. Second socket joining an already-occupied role (replaces stale with code 4000; peer unaffected)
"""

from __future__ import annotations

import asyncio
import json
import logging
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

from aiohttp import WSMsgType
from aiohttp.test_utils import TestClient, TestServer

APP_DIR = Path(__file__).resolve().parent.parent
if str(APP_DIR) not in sys.path:
    sys.path.insert(0, str(APP_DIR))

from calls_translator import config, server  # noqa: E402


class _FakeSTT:
    def __init__(self, *a, **k) -> None:
        self.sent_audio = []

    async def connect(self) -> None:
        return None

    async def send_audio(self, data: bytes) -> None:
        self.sent_audio.append(data)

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


class TestWSRobustness(unittest.IsolatedAsyncioTestCase):
    async def _make_app(self, tmp: Path):
        cfg = config.Settings(
            **{
                **config.Settings.from_env().__dict__,
                "sarvam_api_key": "",
                "cache_dir": tmp / "caches",
                "usage_path": tmp / "usage.jsonl",
                "max_concurrent_rooms": 10,
                "max_daily_calls": 100,
                "max_calls_per_ip_day": 100,
                "api_ip_rpm": 200,
            }
        )
        return server.create_app(cfg)

    async def _drain_until_type(self, ws, target_type: str, timeout_s: float = 2.0) -> dict:
        deadline = asyncio.get_running_loop().time() + timeout_s
        while True:
            rem = deadline - asyncio.get_running_loop().time()
            if rem <= 0:
                raise TimeoutError(f"Did not receive {target_type!r}")
            msg = await asyncio.wait_for(ws.receive(), timeout=rem)
            if msg.type == WSMsgType.TEXT:
                data = json.loads(msg.data)
                if data.get("type") == target_type:
                    return data
            elif msg.type in (WSMsgType.CLOSE, WSMsgType.CLOSED, WSMsgType.ERROR):
                raise AssertionError(f"WS closed unexpectedly while waiting for {target_type!r}: {msg}")

    async def test_malformed_unknown_wrong_types_and_odd_binary_keep_room_alive(self) -> None:
        with tempfile.TemporaryDirectory() as td, \
             patch("calls_translator.room.PersistentSTTStream", _FakeSTT), \
             patch("calls_translator.room.PersistentTTSStream", _FakeTTS):
            app = await self._make_app(Path(td))
            async with TestClient(TestServer(app)) as client:
                r = await client.post("/api/rooms", json={"lang_a": "en-IN", "lang_b": "kn-IN", "clone_voice": True})
                self.assertEqual(r.status, 201)
                rid = (await r.json())["room_id"]
                room = app[server.MANAGER_KEY].get(rid)

                ws_a = await client.ws_connect(f"/ws/call/{rid}/caller")
                await self._drain_until_type(ws_a, "ready")

                # Binary frames BEFORE peer joins + odd-byte-length binary frames
                for payload in (b"", b"\x01", b"\x01\x02\x03", b"\x00\x01" * 160):
                    await ws_a.send_bytes(payload)

                # Join peer
                ws_b = await client.ws_connect(f"/ws/call/{rid}/callee")
                await self._drain_until_type(ws_b, "ready")

                # Malformed JSON and non-dict JSON must NOT disconnect caller or peer
                for bad in ("{not json", "[]", "null", "42", '"hello"'):
                    await ws_a.send_str(bad)

                # Unknown control type must be safely ignored
                await ws_a.send_json({"type": "totally_unknown_cmd", "foo": "bar"})

                # Wrong field types must NOT enable own_voice / roman / slow_voice or crash
                await ws_a.send_json({"type": "own_voice", "enabled": "yes"})
                await ws_a.send_json({"type": "roman_captions"})  # missing field
                await ws_a.send_json({"type": "roman_captions", "enabled": "yes"})
                await ws_a.send_json({"type": "slow_voice", "enabled": "no"})
                await ws_a.send_json({"type": "mute", "value": "not-a-bool"})
                await ws_a.send_json({"type": "gate_mode", "mode": 12345})

                # Caller MUST still respond to ping (socket alive, did not crash!)
                await ws_a.send_json({"type": "ping"})
                pong_a = await self._drain_until_type(ws_a, "pong")
                self.assertEqual(pong_a["type"], "pong")

                # None of the invalid strings/missing fields flipped boolean flags ON!
                self.assertNotIn("caller", room.voice_consent)
                self.assertNotIn("caller", room.roman_enabled)
                self.assertNotIn("caller", room.slow_voice)

                # Peer is completely unaffected
                await ws_b.send_json({"type": "ping"})
                pong_b = await self._drain_until_type(ws_b, "pong")
                self.assertEqual(pong_b["type"], "pong")

                await ws_a.close()
                await ws_b.close()

    async def test_oversized_text_frame_closes_offender_and_keeps_peer_alive(self) -> None:
        with tempfile.TemporaryDirectory() as td, \
             patch("calls_translator.room.PersistentSTTStream", _FakeSTT), \
             patch("calls_translator.room.PersistentTTSStream", _FakeTTS):
            app = await self._make_app(Path(td))
            async with TestClient(TestServer(app)) as client:
                r = await client.post("/api/rooms", json={"lang_a": "en-IN", "lang_b": "kn-IN"})
                rid = (await r.json())["room_id"]
                ws_a = await client.ws_connect(f"/ws/call/{rid}/caller")
                await self._drain_until_type(ws_a, "ready")
                ws_b = await client.ws_connect(f"/ws/call/{rid}/callee")
                await self._drain_until_type(ws_b, "ready")

                # Send > 1 MB text frame from caller. Newer aiohttp cuts the offender off while the
                # frame is still being written, so a failed send also counts as "offender closed".
                try:
                    await ws_a.send_str("x" * (1024 * 1024 + 1024))
                except ConnectionError:
                    pass
                else:
                    # Expect offender socket to close (1009 Message Too Big)
                    msg = await asyncio.wait_for(ws_a.receive(), timeout=2.0)
                    while msg.type == WSMsgType.TEXT:
                        msg = await asyncio.wait_for(ws_a.receive(), timeout=2.0)
                    self.assertIn(msg.type, (WSMsgType.CLOSE, WSMsgType.CLOSED, WSMsgType.ERROR))
                    self.assertTrue(ws_a.closed or msg.data == 1009)

                # Peer stays alive and healthy
                await ws_b.send_json({"type": "ping"})
                self.assertEqual((await self._drain_until_type(ws_b, "pong"))["type"], "pong")
                await ws_b.close()

    async def test_second_socket_same_role_replaces_stale_and_peer_unaffected(self) -> None:
        with tempfile.TemporaryDirectory() as td, \
             patch("calls_translator.room.PersistentSTTStream", _FakeSTT), \
             patch("calls_translator.room.PersistentTTSStream", _FakeTTS):
            app = await self._make_app(Path(td))
            async with TestClient(TestServer(app)) as client:
                r = await client.post("/api/rooms", json={"lang_a": "en-IN", "lang_b": "kn-IN"})
                rid = (await r.json())["room_id"]
                ws_a1 = await client.ws_connect(f"/ws/call/{rid}/caller")
                await self._drain_until_type(ws_a1, "ready")
                ws_b = await client.ws_connect(f"/ws/call/{rid}/callee")
                await self._drain_until_type(ws_b, "ready")

                # Second caller joins occupied role -> first caller closed with 4000
                ws_a2 = await client.ws_connect(f"/ws/call/{rid}/caller")
                await self._drain_until_type(ws_a2, "ready")
                closed_code = None
                for _ in range(10):
                    msg = await asyncio.wait_for(ws_a1.receive(), timeout=2.0)
                    if msg.type in (WSMsgType.CLOSE, WSMsgType.CLOSED):
                        closed_code = msg.data
                        break
                self.assertEqual(closed_code, 4000)

                # New caller and existing peer are both healthy
                await ws_a2.send_json({"type": "ping"})
                await ws_b.send_json({"type": "ping"})
                self.assertEqual((await self._drain_until_type(ws_a2, "pong"))["type"], "pong")
                self.assertEqual((await self._drain_until_type(ws_b, "pong"))["type"], "pong")
                await ws_a2.close()
                await ws_b.close()

    async def test_rapid_join_leave_50_times(self) -> None:
        with tempfile.TemporaryDirectory() as td, \
             patch("calls_translator.room.PersistentSTTStream", _FakeSTT), \
             patch("calls_translator.room.PersistentTTSStream", _FakeTTS):
            app = await self._make_app(Path(td))
            async with TestClient(TestServer(app)) as client:
                r = await client.post("/api/rooms", json={"lang_a": "en-IN", "lang_b": "kn-IN"})
                rid = (await r.json())["room_id"]
                ws_peer = await client.ws_connect(f"/ws/call/{rid}/callee")
                await self._drain_until_type(ws_peer, "ready")
                for _ in range(50):
                    ws = await client.ws_connect(f"/ws/call/{rid}/caller")
                    await self._drain_until_type(ws, "ready")
                    await ws.close()
                # Peer and server are both still healthy afterwards
                await ws_peer.send_json({"type": "ping"})
                self.assertEqual((await self._drain_until_type(ws_peer, "pong"))["type"], "pong")
                await ws_peer.close()
                st = await client.get("/api/status")
                self.assertEqual(st.status, 200)


class _ListLogHandler(logging.Handler):
    def __init__(self) -> None:
        super().__init__(level=logging.ERROR)
        self.records: list[logging.LogRecord] = []

    def emit(self, record: logging.LogRecord) -> None:
        self.records.append(record)


class TestWSRobustnessM108(unittest.IsolatedAsyncioTestCase):
    async def test_valid_json_wrong_types_and_null_type_no_server_traceback(self) -> None:
        handler = _ListLogHandler()
        aio_log = logging.getLogger("aiohttp.server")
        app_log = logging.getLogger("calls_translator")
        aio_log.addHandler(handler)
        app_log.addHandler(handler)
        try:
            with tempfile.TemporaryDirectory() as td, \
                 patch("calls_translator.room.PersistentSTTStream", _FakeSTT), \
                 patch("calls_translator.room.PersistentTTSStream", _FakeTTS):
                cfg = config.Settings(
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
                    max_daily_calls=100,
                    max_calls_per_ip_day=100,
                    demo_disabled=False,
                    usage_path=Path(td) / "usage.jsonl",
                    cache_dir=Path(td) / "caches",
                )
                app = server.create_app(cfg)
                async with TestClient(TestServer(app)) as client:
                    r = await client.post("/api/rooms", json={"lang_a": "en-IN", "lang_b": "kn-IN"})
                    self.assertEqual(r.status, 201)
                    rid = (await r.json())["room_id"]
                    ws = await client.ws_connect(f"/ws/call/{rid}/caller")
                    while True:
                        m = await asyncio.wait_for(ws.receive(), timeout=2.0)
                        if m.type == WSMsgType.TEXT and json.loads(m.data).get("type") == "ready":
                            break

                    for payload in ("[]", "42", '"str"', '{"type":null}', '{"type":123}', '{"type":[]}', '{"type":{}}'):
                        await ws.send_str(payload)

                    await ws.send_json({"type": "ping"})
                    got_pong = False
                    while True:
                        m = await asyncio.wait_for(ws.receive(), timeout=2.0)
                        if m.type in (WSMsgType.CLOSE, WSMsgType.CLOSED, WSMsgType.ERROR):
                            break
                        if m.type == WSMsgType.TEXT and json.loads(m.data).get("type") == "pong":
                            got_pong = True
                            break
                    self.assertTrue(got_pong, "WS should stay open and answer ping after wrong-type JSON frames")
                    await ws.close()

            bad_logs = [
                f"{rec.name}: {rec.getMessage()}"
                for rec in handler.records
                if rec.exc_info is not None or "Traceback" in rec.getMessage() or rec.levelno >= logging.ERROR
            ]
            self.assertEqual(bad_logs, [], "\n".join(bad_logs))
        finally:
            aio_log.removeHandler(handler)
            app_log.removeHandler(handler)


if __name__ == "__main__":
    unittest.main()
