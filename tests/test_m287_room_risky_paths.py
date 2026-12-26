"""M287 (zero API): Focused tests for the 3 riskiest uncovered groups in calls_translator/room.py."""

from __future__ import annotations

import asyncio
import json
from pathlib import Path
import struct
import sys
import tempfile
import unittest
from unittest.mock import AsyncMock, MagicMock, patch

from aiohttp import WSMsgType

APP_DIR = Path(__file__).resolve().parent.parent
if str(APP_DIR) not in sys.path:
    sys.path.insert(0, str(APP_DIR))

from calls_translator import config  # noqa: E402
from calls_translator.room import CallRoom  # noqa: E402


def _cfg(td: str, *, enable_clause_tts: bool = True) -> config.Settings:
    return config.Settings(
        sarvam_api_key="test",
        host="127.0.0.1",
        port=0,
        vad_silence_ms=200,
        echo_hangover_ms=250,
        speculative_min_stable=2,
        enable_speculative=False,
        enable_clause_tts=enable_clause_tts,
        translator_engine="llm_stream",
        utterance_merge_ms=600,
        max_call_seconds=180,
        max_daily_calls=20,
        max_calls_per_ip_day=10,
        demo_disabled=False,
        usage_path=Path(td) / "usage.jsonl",
        cache_dir=Path(td) / "caches",
    )


class _FakeWS:
    def __init__(self, msgs: list[tuple[WSMsgType, object]]):
        self.closed = False
        self._msgs = [MagicMock(type=t, data=d) for t, d in msgs]
        self._idx = 0
        self.sent_json: list[dict] = []
        self.sent_bytes: list[bytes] = []

    def __aiter__(self):
        return self

    async def __anext__(self):
        if self._idx >= len(self._msgs):
            raise StopAsyncIteration
        m = self._msgs[self._idx]
        self._idx += 1
        return m

    async def send_json(self, payload: dict) -> None:
        self.sent_json.append(payload)

    async def send_bytes(self, data: bytes) -> None:
        self.sent_bytes.append(data)

    async def close(self, **_kwargs) -> None:
        self.closed = True


def _fake_tts_factory(stream_fn=None):
    tts = MagicMock(connect=AsyncMock(), close=AsyncMock())

    async def _default_stream(text, on_chunk, note=""):
        await on_chunk(b"\x01\x02" * 160, 12.0)
        return 320, 12.0

    tts.stream_text = AsyncMock(side_effect=stream_fn or _default_stream)
    return tts


class TestM287RoomRiskyPaths(unittest.TestCase):
    def test_non_streaming_translate_and_clone_failure_recovers_state(self) -> None:
        async def run() -> None:
            with tempfile.TemporaryDirectory() as td:
                cfg = _cfg(td, enable_clause_tts=False)
                outcomes: list[tuple[bool, bool]] = []
                translator = MagicMock()
                translator.translate = AsyncMock(return_value=("ನಮಸ್ಕಾರ", 42.0, []))
                room = CallRoom(
                    "r_m287_1", "en-IN", "kn-IN", cfg, translator,
                    clone_voice=True, on_turn_outcome=lambda e, f: outcomes.append((e, f)),
                )
                ws_a = _FakeWS([
                    (WSMsgType.BINARY, b"\x00" * 640),
                    (WSMsgType.TEXT, json.dumps({"type": "hangup"})),
                ])
                ws_b = _FakeWS([])
                room.sockets = {"caller": ws_a, "callee": ws_b}

                ok_tts = _fake_tts_factory()
                broken_clone = _fake_tts_factory(AsyncMock(side_effect=RuntimeError("clone 500")))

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
                        # Turn 1: non-streaming translate -> ok_tts
                        yield {"event": "transcript.final", "text": "Hello."}
                        await asyncio.sleep(0.05)
                        # Turn 2: switch to broken clone stream -> raises and recovers cleanly
                        room.voice_consent.add("caller")
                        room.voice_refs["caller"] = b"RIFFfake"
                        room.tts_streams["kn-IN|clone:caller"] = broken_clone
                        yield {"event": "transcript.final", "text": "Take tablet."}
                        await asyncio.sleep(0.05)

                async def _paced_next():
                    if ws_a._idx == 1:
                        await asyncio.sleep(0.20)
                    if ws_a._idx >= len(ws_a._msgs):
                        raise StopAsyncIteration
                    m = ws_a._msgs[ws_a._idx]
                    ws_a._idx += 1
                    return m
                ws_a.__anext__ = _paced_next

                with patch("calls_translator.room.PersistentSTTStream", _FakeSTT), \
                     patch("calls_translator.room.PersistentTTSStream", return_value=ok_tts):
                    await room.handle_participant("caller", ws_a)

                self.assertGreaterEqual(len(ws_b.sent_bytes), 1, f"ws_a={ws_a.sent_json} ws_b={ws_b.sent_json}")
                self.assertIn("caller", room.clone_failed)
                self.assertNotIn("kn-IN|clone:caller", room.tts_streams)
                broken_clone.close.assert_awaited_once()
                self.assertEqual(outcomes, [(False, False), (True, False)])
                self.assertTrue(any(m.get("type") == "own_voice" and m.get("status") == "off" for m in ws_b.sent_json))
                self.assertEqual(
                    [m for m in ws_b.sent_json if m.get("type") == "state"][-1]["status"],
                    "listening",
                )
                self.assertTrue(
                    any(m.get("type") == "error" and "Could not deliver" in m.get("message", "") for m in ws_a.sent_json)
                )
                await room.close()

        asyncio.run(run())

    def test_mid_utterance_fragment_cancels_inflight_and_merges(self) -> None:
        async def run() -> None:
            with tempfile.TemporaryDirectory() as td:
                cfg = _cfg(td, enable_clause_tts=True)
                seen_inputs: list[str] = []
                translator = MagicMock()

                async def _slow_stream(text, src, tgt, *, on_clause, **_kw):
                    seen_inputs.append(text)
                    await asyncio.sleep(0.08)
                    await on_clause("ನೀವು ಮಾತ್ರೆ ತಗೊಂಡ್ರಾ", 50.0)
                    return "ನೀವು ಮಾತ್ರೆ ತಗೊಂಡ್ರಾ", 50.0, 90.0, []

                translator.stream_clauses = AsyncMock(side_effect=_slow_stream)
                translator.warm_route = AsyncMock()
                room = CallRoom("r_m287_2", "en-IN", "kn-IN", cfg, translator, llm_translator=translator, clone_voice=False)

                ws_a = _FakeWS([
                    (WSMsgType.BINARY, b"\x00" * 640),
                    (WSMsgType.TEXT, json.dumps({"type": "ping"})),
                    (WSMsgType.TEXT, json.dumps({"type": "hangup"})),
                ])
                ws_b = _FakeWS([])
                room.sockets = {"caller": ws_a, "callee": ws_b}
                fake_tts = _fake_tts_factory()

                class _FakeSTT:
                    def __init__(self, *_a, **_kw):
                        self.sent_audio: list[bytes] = []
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
                        yield {"event": "transcript.final", "text": "Did you take."}
                        await asyncio.sleep(0.01)
                        yield {"event": "transcript.final", "text": "your BP tablet."}
                        await asyncio.sleep(0.15)

                async def _paced_next():
                    if ws_a._idx == 2:
                        await asyncio.sleep(0.25)
                    if ws_a._idx >= len(ws_a._msgs):
                        raise StopAsyncIteration
                    m = ws_a._msgs[ws_a._idx]
                    ws_a._idx += 1
                    return m
                ws_a.__anext__ = _paced_next

                with patch("calls_translator.room.PersistentSTTStream", _FakeSTT), \
                     patch("calls_translator.room.PersistentTTSStream", return_value=fake_tts):
                    await room.handle_participant("caller", ws_a)

                self.assertTrue(any("Did you take your BP tablet." in s for s in seen_inputs), f"seen={seen_inputs}")
                await room.close()

        asyncio.run(run())

    def test_echo_gate_preroll_and_forced_barge_in_flushes_to_stt(self) -> None:
        async def run() -> None:
            with tempfile.TemporaryDirectory() as td:
                cfg = _cfg(td, enable_clause_tts=True)
                room = CallRoom("r_m287_3", "en-IN", "kn-IN", cfg, MagicMock(), clone_voice=False)
                loud_pcm = struct.pack("<320h", *([2500] * 320))

                room.echo_gates["caller"].trigger_playback(0.0)

                cancelled = asyncio.Event()
                async def _tts_playing():
                    try:
                        await asyncio.sleep(5)
                    except asyncio.CancelledError:
                        cancelled.set()
                        raise
                room.active_tts_tasks["caller"] = asyncio.create_task(_tts_playing())
                await asyncio.sleep(0)

                ws_a = _FakeWS([
                    (WSMsgType.BINARY, loud_pcm),
                    (WSMsgType.BINARY, loud_pcm),
                    (WSMsgType.TEXT, json.dumps({"type": "barge_in"})),
                    (WSMsgType.TEXT, json.dumps({"type": "hangup"})),
                ])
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
                self.assertTrue(cancelled.is_set(), "active TTS task should be cancelled on barge_in")
                self.assertEqual(room.barge_in_count, 1)
                self.assertTrue(any(m.get("type") == "gate" for m in ws_a.sent_json))
                self.assertTrue(len(stt_instances) == 1 and len(stt_instances[0].sent_audio) >= 1)
                await room.close()

        asyncio.run(run())


if __name__ == "__main__":
    unittest.main()
