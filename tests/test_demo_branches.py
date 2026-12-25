"""M95 (zero API): Mocked tests for uncovered paths in calls_translator/demo.py."""

from __future__ import annotations

import asyncio
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import AsyncMock, MagicMock, patch

from aiohttp import WSMsgType, web

APP_DIR = Path(__file__).resolve().parent.parent
if str(APP_DIR) not in sys.path:
    sys.path.insert(0, str(APP_DIR))

from calls_translator import config, demo  # noqa: E402


def _cfg(td: str) -> config.Settings:
    return config.Settings(
        sarvam_api_key="test-key",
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
        max_calls_per_ip_day=10,
        demo_disabled=False,
        usage_path=Path(td) / "usage.jsonl",
        cache_dir=Path(td) / "caches",
    )


class _FakeRecvMsg:
    def __init__(self, msg_type: WSMsgType, data) -> None:
        self.type = msg_type
        self.data = data


class _FakeRecvWS:
    def __init__(self, msgs: list[_FakeRecvMsg]) -> None:
        self._msgs = list(msgs)

    def __aiter__(self):
        return self

    async def __anext__(self) -> _FakeRecvMsg:
        if not self._msgs:
            raise StopAsyncIteration
        return self._msgs.pop(0)


class _FakeSendWS:
    def __init__(self) -> None:
        self.sent_bytes: list[bytes] = []

    async def send_bytes(self, data: bytes) -> None:
        self.sent_bytes.append(data)


class TestDemoBranches(unittest.TestCase):
    def test_find_clip_path_raw_cache_and_missing(self):
        with tempfile.TemporaryDirectory() as td:
            cfg = _cfg(td)
            cdir = demo.demo_cache_dir(cfg)
            cdir.mkdir(parents=True, exist_ok=True)
            raw_path = cdir / "custom_raw_clip.raw"
            raw_path.write_bytes(b"\x01\x02\x03\x04")

            script = (
                demo.DemoTurn("demo_01_callee_kn", "callee", "kn-IN", "hi"),
                demo.DemoTurn("custom_raw_clip", "caller", "en-IN", "hello"),
                demo.DemoTurn("missing_clip_xyz", "caller", "en-IN", "missing"),
            )
            found_wav, is_wav = demo._find_clip_path(cfg, "demo_01_callee_kn")
            self.assertIsNotNone(found_wav)
            self.assertTrue(is_wav)

            found_raw, is_raw_wav = demo._find_clip_path(cfg, "custom_raw_clip")
            self.assertEqual(found_raw, raw_path)
            self.assertFalse(is_raw_wav)

            found_none, is_none_wav = demo._find_clip_path(cfg, "missing_clip_xyz")
            self.assertIsNone(found_none)
            self.assertFalse(is_none_wav)

            status = demo.clip_cache_status(cfg, script)
            self.assertEqual([s["cached"] for s in status], [True, True, False])

    def test_play_turn_pads_short_pcm_and_collects_caption_hud_audio(self):
        async def run():
            send_ws = _FakeSendWS()
            recv_ws = _FakeRecvWS([
                _FakeRecvMsg(WSMsgType.TEXT, json.dumps({
                    "type": "caption",
                    "src_text": "Hello",
                    "tgt_text": "ನಮಸ್ಕಾರ",
                })),
                _FakeRecvMsg(WSMsgType.BINARY, b"\xaa\xbb" * 50),
                _FakeRecvMsg(WSMsgType.TEXT, json.dumps({
                    "type": "latency",
                    "hud": {"last": {"eos_to_first_audio_ms": 120.0, "tts_ttfa_ms": 45.0}},
                })),
            ])
            # 700 bytes -> 1 full 640-byte frame + 1 padded 640-byte frame
            res = await demo._play_turn(send_ws, recv_ws, b"\x01" * 700)
            self.assertEqual(res["src_text"], "Hello")
            self.assertEqual(res["tgt_text"], "ನಮಸ್ಕಾರ")
            self.assertEqual(res["audio_bytes"], 100)
            self.assertEqual(res["vad_end_ms"], 120.0)
            self.assertEqual(res["tts_ttfa_ms"], 45.0)
            self.assertGreaterEqual(len(send_ws.sent_bytes), 2)
            self.assertEqual(len(send_ws.sent_bytes[1]), demo.FRAME_BYTES)

        asyncio.run(run())

    def test_play_turn_raises_on_error_frame(self):
        async def run():
            send_ws = _FakeSendWS()
            recv_ws = _FakeRecvWS([
                _FakeRecvMsg(WSMsgType.TEXT, json.dumps({"type": "error", "message": "boom"})),
            ])
            with self.assertRaises(RuntimeError):
                await demo._play_turn(send_ws, recv_ws, b"\x01" * 640)

        asyncio.run(run())

    def test_run_scripted_demo_against_stubbed_app(self):
        async def run():
            with tempfile.TemporaryDirectory() as td:
                cfg = _cfg(td)
                sockets: dict[str, web.WebSocketResponse] = {}

                async def create_room(_req):
                    return web.json_response({"room_id": "demo_room_1"})

                async def ws_call(req):
                    role = req.match_info["role"]
                    ws = web.WebSocketResponse()
                    await ws.prepare(req)
                    sockets[role] = ws
                    await ws.send_json({"type": "joined", "role": role})
                    other = "callee" if role == "caller" else "caller"
                    responded = False
                    async for msg in ws:
                        if msg.type == WSMsgType.BINARY and not responded:
                            responded = True
                            peer = sockets.get(other)
                            if peer is not None:
                                await peer.send_json({
                                    "type": "caption",
                                    "src_text": "Did you eat?",
                                    "tgt_text": "ತಿಂದ್ರಾ?",
                                })
                                await peer.send_bytes(b"\x02" * 320)
                                await peer.send_json({
                                    "type": "latency",
                                    "hud": {"last": {"eos_to_first_audio_ms": 110.0, "tts_ttfa_ms": 40.0}},
                                })
                        elif msg.type == WSMsgType.TEXT:
                            data = json.loads(msg.data)
                            if data.get("type") == "hangup":
                                break
                    return ws

                app = web.Application()
                app.router.add_post("/api/rooms", create_room)
                app.router.add_get("/ws/call/{rid}/{role}", ws_call)

                mem_obj = MagicMock()
                mem_obj.to_dict.return_value = {"id": "mem1", "summary_a": "Summary A", "summary_b": "Summary B"}
                rem_obj = MagicMock()
                rem_obj.to_dict.return_value = {"id": "rem1", "text": "Take Dolo 650"}
                mem_svc = MagicMock()
                mem_svc.create_memory = AsyncMock(return_value=(mem_obj, [rem_obj]))
                mem_svc.store.streak.return_value = {"days": 2}

                script = (
                    demo.DemoTurn("demo_02_caller_en", "caller", "en-IN", "Did you take your Dolo 650 after lunch?"),
                )
                with patch.object(
                    demo,
                    "ensure_demo_clips",
                    AsyncMock(return_value={"demo_02_caller_en": (b"\x01" * 640, True)}),
                ):
                    report = await demo.run_scripted_demo(
                        app, cfg, mem_svc, script=script, owner="owner-1"
                    )

                self.assertEqual(report["room_id"], "demo_room_1")
                self.assertEqual(report["tts_clips_generated"], 0)
                self.assertEqual(len(report["turns"]), 1)
                self.assertEqual(report["turns"][0]["tgt_text"], "ತಿಂದ್ರಾ?")
                self.assertEqual(report["streak"], {"days": 2})
                mem_svc.create_memory.assert_awaited_once()

        asyncio.run(run())

    def test_cli_main_prints_summary(self):
        async def run():
            with tempfile.TemporaryDirectory() as td:
                cfg = _cfg(td)
                fake_report = {
                    "room_id": "r_cli",
                    "tts_clips_generated": 0,
                    "turns": [
                        {"role": "caller", "clip_eos_ms": 95, "clip_cached": True, "tgt_text": "ತಿಂದ್ರಾ?"}
                    ],
                    "memory": {"summary_a": "Sum A", "summary_b": "Sum B"},
                    "reminders": [{"text": "Dolo 650"}],
                    "streak": {"days": 1},
                }
                fake_app = {"memory": MagicMock()}
                fake_usage = MagicMock()
                fake_usage.format_line.return_value = "0.00 cr"
                with patch.object(demo.Settings, "from_env", return_value=cfg), \
                     patch("calls_translator.server.MEMORY_KEY", "memory"), \
                     patch("calls_translator.server.create_app", return_value=fake_app), \
                     patch.object(demo, "run_scripted_demo", AsyncMock(return_value=fake_report)), \
                     patch("calls_translator.usage.summarize_usage", return_value=fake_usage):
                    rc = await demo._cli_main()
                self.assertEqual(rc, 0)

        asyncio.run(run())


if __name__ == "__main__":
    unittest.main()
