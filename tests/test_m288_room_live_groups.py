"""M288 (zero API): Focused tests for next 3 live-call groups in calls_translator/room.py."""

from __future__ import annotations

import asyncio
from dataclasses import replace
import json
from pathlib import Path
import struct
import sys
import tempfile
import time
import unittest
from unittest.mock import AsyncMock, MagicMock, patch

from aiohttp import WSMsgType

APP_DIR = Path(__file__).resolve().parent.parent
if str(APP_DIR) not in sys.path:
    sys.path.insert(0, str(APP_DIR))

from calls_translator.room import CallRoom  # noqa: E402
from test_m287_room_risky_paths import _FakeWS, _cfg, _fake_tts_factory  # noqa: E402


class _PacedWS(_FakeWS):
    def __init__(self, msgs: list[tuple[WSMsgType, object]], pace: dict[int, float] | None = None):
        super().__init__(msgs)
        self._pace = pace or {}

    async def __anext__(self):
        delay = self._pace.get(self._idx, 0.0)
        if delay > 0:
            await asyncio.sleep(delay)
        return await super().__anext__()


class TestM288RoomLiveGroups(unittest.TestCase):
    def test_auto_detect_partial_barge_in_and_speech_end_speculative(self) -> None:
        async def run() -> None:
            with tempfile.TemporaryDirectory() as td:
                cfg = replace(_cfg(td, enable_clause_tts=True), enable_speculative=True)
                translator = MagicMock()
                translator.warm_route = AsyncMock()
                spec_calls: list[str] = []

                async def _tr_spec(text, src, tgt, **_kw):
                    spec_calls.append(text)
                    return "Yes child", 20.0, []

                translator.translate = AsyncMock(side_effect=_tr_spec)
                room = CallRoom("r_m288_1", "hi-IN", "unknown", cfg, translator, llm_translator=translator)

                cancelled = asyncio.Event()
                async def _tts_playing():
                    try:
                        await asyncio.sleep(5)
                    except asyncio.CancelledError:
                        cancelled.set()
                        raise
                room.active_tts_tasks["callee"] = asyncio.create_task(_tts_playing())
                await asyncio.sleep(0)
                room.barge_in_guards["callee"].on_tts_start(now=time.monotonic() - 1.0)

                ws_b = _PacedWS(
                    [(WSMsgType.BINARY, b"\x00" * 640), (WSMsgType.TEXT, json.dumps({"type": "hangup"}))],
                    pace={1: 0.15},
                )
                ws_a = _FakeWS([])
                room.sockets = {"caller": ws_a, "callee": ws_b}
                fake_tts = _fake_tts_factory()

                class _FakeSTT:
                    def __init__(self, *_a, **_kw):
                        pass
                    async def connect(self):
                        return None
                    async def send_audio(self, _data: bytes):
                        return None
                    async def finish(self):
                        return None
                    async def close(self, note: str = ""):
                        return None
                    def flush_usage(self, note=""):
                        return None
                    async def events(self):
                        yield {
                            "event": "transcript.partial",
                            "language_code": "kn-IN",
                            "text": "ಹೌದು ಮಗು",
                        }
                        await asyncio.sleep(0.02)
                        yield {"event": "vad.speech_end"}
                        await asyncio.sleep(0.02)
                        yield {"event": "session.end"}

                with patch("calls_translator.room.PersistentSTTStream", _FakeSTT), \
                     patch("calls_translator.room.PersistentTTSStream", return_value=fake_tts):
                    await room.handle_participant("callee", ws_b)

                self.assertEqual(room.lang_b, "kn-IN")
                self.assertTrue(any(m.get("type") == "lang_detected" and m.get("lang") == "kn-IN" for m in ws_a.sent_json))
                self.assertTrue(cancelled.is_set(), "partial >=2 words past grace should trigger barge_in")
                self.assertEqual(room.barge_in_count, 1)
                self.assertIn("ಹೌದು ಮಗು", spec_calls)
                await room.close()

        asyncio.run(run())

    def test_bargein_during_playback_audio_and_open_gate_preroll_flush(self) -> None:
        async def run() -> None:
            with tempfile.TemporaryDirectory() as td:
                cfg = replace(_cfg(td, enable_clause_tts=True), bargein_during_playback=True)
                room = CallRoom("r_m288_2", "en-IN", "kn-IN", cfg, MagicMock(), clone_voice=False)
                loud_pcm = struct.pack("<320h", *([2500] * 320))

                room.echo_gates["caller"].trigger_playback(5.0)
                cancelled = asyncio.Event()
                async def _tts_playing():
                    try:
                        await asyncio.sleep(5)
                    except asyncio.CancelledError:
                        cancelled.set()
                        raise
                room.active_tts_tasks["caller"] = asyncio.create_task(_tts_playing())
                await asyncio.sleep(0)
                room.barge_in_guards["caller"].on_tts_start(now=time.monotonic() - 1.0)

                # Frames 0-1 start speech tracking; 0.42s later frame 2 exceeds 400ms audio barge-in threshold
                ws_a = _PacedWS(
                    [
                        (WSMsgType.BINARY, loud_pcm),
                        (WSMsgType.BINARY, loud_pcm),
                        (WSMsgType.BINARY, loud_pcm),
                        (WSMsgType.TEXT, json.dumps({"type": "hangup"})),
                    ],
                    pace={2: 0.42},
                )
                ws_b = _FakeWS([])
                room.sockets = {"caller": ws_a, "callee": ws_b}
                fake_tts = _fake_tts_factory()

                stt_instances: list[object] = []
                class _FakeSTT:
                    def __init__(self, *_a, **_kw):
                        self.sent_audio: list[bytes] = []
                        stt_instances.append(self)
                    async def connect(self):
                        return None
                    async def send_audio(self, data: bytes):
                        self.sent_audio.append(data)
                    async def finish(self):
                        return None
                    async def close(self, note: str = ""):
                        return None
                    def flush_usage(self, note=""):
                        return None
                    async def events(self):
                        if False:
                            yield {}

                with patch("calls_translator.room.PersistentSTTStream", _FakeSTT), \
                     patch("calls_translator.room.PersistentTTSStream", return_value=fake_tts):
                    await room.handle_participant("caller", ws_a)

                await asyncio.sleep(0)
                self.assertTrue(cancelled.is_set(), "audio >=400ms during playback should barge_in")
                self.assertEqual(room.barge_in_count, 1)
                self.assertTrue(len(stt_instances) == 1 and len(stt_instances[0].sent_audio) >= 1)
                await room.close()

        asyncio.run(run())

    def test_slow_voice_prewarm_and_roman_captions_toggle(self) -> None:
        async def run() -> None:
            with tempfile.TemporaryDirectory() as td:
                cfg = _cfg(td, enable_clause_tts=True)
                room = CallRoom("r_m288_3", "en-IN", "kn-IN", cfg, MagicMock(), clone_voice=False)

                ws_b = _PacedWS(
                    [
                        (WSMsgType.TEXT, json.dumps({"type": "slow_voice", "enabled": True})),
                        (WSMsgType.TEXT, json.dumps({"type": "slow_voice", "enabled": False})),
                        (WSMsgType.TEXT, json.dumps({"type": "roman_captions", "enabled": True})),
                        (WSMsgType.TEXT, json.dumps({"type": "roman_captions", "enabled": False})),
                        (WSMsgType.TEXT, json.dumps({"type": "hangup"})),
                    ],
                    pace={1: 0.03},
                )
                ws_a = _FakeWS([])
                room.sockets = {"caller": ws_a, "callee": ws_b}
                fake_tts = _fake_tts_factory()

                class _FakeSTT:
                    def __init__(self, *_a, **_kw):
                        pass
                    async def connect(self):
                        return None
                    async def send_audio(self, _d: bytes):
                        return None
                    async def finish(self):
                        return None
                    async def close(self, note: str = ""):
                        return None
                    def flush_usage(self, note=""):
                        return None
                    async def events(self):
                        if False:
                            yield {}

                with patch("calls_translator.room.PersistentSTTStream", _FakeSTT), \
                     patch("calls_translator.room.PersistentTTSStream", return_value=fake_tts):
                    await room.handle_participant("callee", ws_b)

                self.assertNotIn("callee", room.slow_voice)
                self.assertNotIn("callee", room.roman_enabled)
                self.assertGreaterEqual(fake_tts.connect.await_count, 2, f"streams={list(room.tts_streams)}")
                await room.close()

        asyncio.run(run())


if __name__ == "__main__":
    unittest.main()
