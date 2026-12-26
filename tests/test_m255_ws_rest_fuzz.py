"""M255 (zero API): Fuzz call WebSocket handler and REST JSON endpoints with malformed/huge inputs."""

from __future__ import annotations

import asyncio
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import AsyncMock, MagicMock, patch

from aiohttp import WSMsgType
from aiohttp.test_utils import TestClient, TestServer

APP_DIR = Path(__file__).resolve().parent.parent
if str(APP_DIR) not in sys.path:
    sys.path.insert(0, str(APP_DIR))

from calls_translator import config, server  # noqa: E402
from calls_translator.room import CallRoom  # noqa: E402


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


class _FakeWS:
    def __init__(self, msgs):
        self._msgs = list(msgs)
        self.closed = False
        self.sent_json = []
        self.sent_bytes = []

    def __aiter__(self):
        return self

    async def __anext__(self):
        if not self._msgs:
            raise StopAsyncIteration
        return self._msgs.pop(0)

    async def send_json(self, data):
        self.sent_json.append(data)

    async def send_bytes(self, data):
        self.sent_bytes.append(data)

    async def close(self, **_kwargs):
        self.closed = True


def _msg(mtype: WSMsgType, data):
    return MagicMock(type=mtype, data=data)


class TestM255WsRestFuzz(unittest.TestCase):
    def test_ws_fuzz_bad_json_wrong_types_huge_text_odd_empty_binary_and_ping_burst(self) -> None:
        async def run() -> None:
            with tempfile.TemporaryDirectory() as td:
                cfg = _cfg(td)
                room = CallRoom("r_fuzz", "en-IN", "kn-IN", cfg, MagicMock())
                ws_peer = _FakeWS([])
                # Inject peer so binary frames reach the audio pipeline
                room.sockets["callee"] = ws_peer  # type: ignore[assignment]

                fuzz_msgs = [
                    _msg(WSMsgType.TEXT, "{bad json"),
                    _msg(WSMsgType.TEXT, "[1, 2, 3]"),
                    _msg(WSMsgType.TEXT, "42"),
                    _msg(WSMsgType.TEXT, '"just a string"'),
                    _msg(WSMsgType.TEXT, json.dumps({"type": "nonexistent_cmd"})),
                    _msg(WSMsgType.TEXT, json.dumps({"type": None})),
                    _msg(WSMsgType.TEXT, json.dumps({"type": "mute", "value": "yes"})),
                    _msg(WSMsgType.TEXT, json.dumps({"type": "gate_mode", "mode": 123})),
                    _msg(WSMsgType.TEXT, json.dumps({"type": "own_voice", "enabled": None})),
                    _msg(WSMsgType.TEXT, json.dumps({"type": "roman_captions", "enabled": "true"})),
                    _msg(WSMsgType.TEXT, json.dumps({"type": "slow_voice", "enabled": 1})),
                    _msg(WSMsgType.TEXT, "x" * (1024 * 1024)),
                    _msg(WSMsgType.BINARY, b""),
                    _msg(WSMsgType.BINARY, b"\x00\x01\x02"),
                ]
                fuzz_msgs.extend(_msg(WSMsgType.TEXT, json.dumps({"type": "ping"})) for _ in range(500))
                # Trailing valid control message to prove the handler stayed alive
                fuzz_msgs.append(_msg(WSMsgType.TEXT, json.dumps({"type": "mute", "value": True})))

                ws_caller = _FakeWS(fuzz_msgs)
                fake_stt = MagicMock(
                    connect=AsyncMock(),
                    send_audio=AsyncMock(),
                    finish=AsyncMock(),
                    flush_usage=MagicMock(),
                    close=AsyncMock(),
                )
                with patch("calls_translator.room.PersistentSTTStream", return_value=fake_stt), \
                     patch("calls_translator.room.PersistentTTSStream") as mock_tts:
                    await room.handle_participant("caller", ws_caller)  # type: ignore[arg-type]

                # No Sarvam STT/TTS calls triggered by bad input
                fake_stt.connect.assert_not_called()
                fake_stt.send_audio.assert_not_called()
                mock_tts.return_value.stream_text.assert_not_called()
                # Peer was not disconnected
                self.assertFalse(ws_peer.closed)
                # Trailing valid mute worked
                gate_msgs = [m for m in ws_caller.sent_json if m.get("type") == "gate"]
                self.assertTrue(gate_msgs and gate_msgs[-1].get("muted") is True)
                pongs = [m for m in ws_caller.sent_json if m.get("type") == "pong"]
                self.assertEqual(len(pongs), 500)
                await room.close()

        asyncio.run(run())

    def test_rest_bad_bodies_return_400_not_500(self) -> None:
        async def run() -> None:
            with tempfile.TemporaryDirectory() as td:
                app = server.create_app(_cfg(td))
                async with TestClient(TestServer(app)) as client:
                    bad_bodies = [
                        [1, 2, 3],
                        "string-body",
                        {"lang_a": "x" * 5000, "lang_b": "kn-IN"},
                        {"lang_a": 123, "lang_b": "kn-IN"},
                        {"lang_a": "en-IN", "lang_b": ["kn-IN"]},
                    ]
                    for body in bad_bodies:
                        resp = await client.post("/api/rooms", json=body)
                        self.assertEqual(resp.status, 400, f"Expected 400 for {type(body).__name__}, got {resp.status}")

        asyncio.run(run())


if __name__ == "__main__":
    unittest.main()
