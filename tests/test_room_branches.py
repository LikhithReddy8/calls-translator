"""M92 (zero API): Mocked tests for uncovered live-call branches in calls_translator/room.py."""

from __future__ import annotations

import asyncio
from pathlib import Path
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


def _cfg(td: str) -> config.Settings:
    return config.Settings(
        sarvam_api_key="test",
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


class TestRoomBranches(unittest.TestCase):
    def test_own_voice_toggle_clone_connect_and_fallback_on_error(self):
        async def run():
            with tempfile.TemporaryDirectory() as td:
                cfg = _cfg(td)
                room = CallRoom("r_ov", "en-IN", "kn-IN", cfg, MagicMock(), clone_voice=True)
                ws_a = MagicMock(closed=False, send_json=AsyncMock())
                ws_b = MagicMock(closed=False, send_json=AsyncMock())
                room.sockets = {"caller": ws_a, "callee": ws_b}

                # 1. Opt in + seed voice_refs -> ensure_tts uses CloneTTSStream and broadcasts "on"
                await room.set_own_voice("caller", True)
                self.assertIn("caller", room.voice_consent)
                room.voice_refs["caller"] = b"RIFFfakewav"

                fake_clone = MagicMock(connect=AsyncMock(), close=AsyncMock())
                with patch("calls_translator.room.CloneTTSStream", return_value=fake_clone):
                    st = await room.ensure_tts("kn-IN", "caller")
                self.assertIs(st, fake_clone)
                statuses = [c.args[0].get("status") for c in ws_b.send_json.call_args_list if c.args[0].get("type") == "own_voice"]
                self.assertIn("consented", statuses)
                self.assertIn("on", statuses)

                # 2. Mid-call toggle OFF -> closes clone stream, clears refs, broadcasts "off"
                await room.set_own_voice("caller", False)
                self.assertNotIn("caller", room.voice_consent)
                self.assertNotIn("caller", room.voice_refs)
                fake_clone.close.assert_awaited_once()
                self.assertEqual(ws_b.send_json.call_args_list[-1].args[0]["status"], "off")

                # 3. Clone connect error -> falls back cleanly to PersistentTTSStream
                await room.set_own_voice("caller", True)
                room.voice_refs["caller"] = b"RIFFfakewav"
                broken_clone = MagicMock(connect=AsyncMock(side_effect=RuntimeError("clone 503")))
                fake_std = MagicMock(connect=AsyncMock(), close=AsyncMock())
                with patch("calls_translator.room.CloneTTSStream", return_value=broken_clone), \
                     patch("calls_translator.room.PersistentTTSStream", return_value=fake_std):
                    st2 = await room.ensure_tts("kn-IN", "caller")
                self.assertIs(st2, fake_std)
                self.assertIn("caller", room.clone_failed)
                await room.close()

        asyncio.run(run())

    def test_mute_drops_pcm_frames_until_unmuted(self):
        async def run():
            sent_audio = []

            class _FakeSTT:
                def __init__(self, *_a, **_kw):
                    self._ws = object()

                async def connect(self):
                    return None

                async def send_audio(self, pcm):
                    sent_audio.append(pcm)

                async def finish(self):
                    return None

                def flush_usage(self, **_kw):
                    return None

                async def close(self, **_kw):
                    return None

                async def events(self):
                    await asyncio.sleep(0.2)
                    if False:
                        yield {}

            with tempfile.TemporaryDirectory() as td, \
                 patch("calls_translator.room.PersistentSTTStream", _FakeSTT):
                cfg = _cfg(td)
                room = CallRoom("r_mute", "en-IN", "kn-IN", cfg, MagicMock())

                class _FakeWS:
                    def __init__(self):
                        self.closed = False
                        self.sent = []
                        self._msgs = [
                            MagicMock(type=WSMsgType.TEXT, data='{"type":"gate_mode","mode":"aec_only"}'),
                            MagicMock(type=WSMsgType.TEXT, data='{"type":"mute","value":true}'),
                            MagicMock(type=WSMsgType.BINARY, data=b"\x01\x02" * 160),
                            MagicMock(type=WSMsgType.TEXT, data='{"type":"mute","value":false}'),
                            MagicMock(type=WSMsgType.BINARY, data=b"\x03\x04" * 160),
                        ]

                    async def send_json(self, p):
                        self.sent.append(p)

                    async def send_bytes(self, _b):
                        return None

                    async def close(self):
                        self.closed = True

                    def __aiter__(self):
                        return self

                    async def __anext__(self):
                        if self._msgs:
                            return self._msgs.pop(0)
                        await asyncio.sleep(0.1)
                        raise StopAsyncIteration

                ws = _FakeWS()
                room.sockets["callee"] = MagicMock(closed=False)  # the other person is on the call
                await room.handle_participant("caller", ws)  # type: ignore[arg-type]
                self.assertEqual(room.echo_gates["caller"].dropped_frames, 1)
                self.assertEqual(len(sent_audio), 1)
                await room.close()

        asyncio.run(run())

    def test_audio_is_not_processed_while_alone_in_room(self):
        async def run():
            sent_audio = []

            class _FakeSTT:
                def __init__(self, *_a, **_kw):
                    self._ws = object()

                async def connect(self):
                    return None

                async def send_audio(self, pcm):
                    sent_audio.append(pcm)

                async def finish(self):
                    return None

                def flush_usage(self, **_kw):
                    return None

                async def close(self, **_kw):
                    return None

                async def events(self):
                    await asyncio.sleep(0.2)
                    if False:
                        yield {}

            with tempfile.TemporaryDirectory() as td, \
                 patch("calls_translator.room.PersistentSTTStream", _FakeSTT):
                cfg = _cfg(td)
                room = CallRoom("r_alone", "en-IN", "kn-IN", cfg, MagicMock())

                class _FakeWS:
                    def __init__(self):
                        self.closed = False
                        self.sent = []
                        self._msgs = [
                            MagicMock(type=WSMsgType.TEXT, data='{"type":"gate_mode","mode":"aec_only"}'),
                            MagicMock(type=WSMsgType.TEXT, data='{"type":"mute","value":true}'),
                            MagicMock(type=WSMsgType.BINARY, data=b"\x01\x02" * 160),
                            MagicMock(type=WSMsgType.TEXT, data='{"type":"mute","value":false}'),
                            MagicMock(type=WSMsgType.BINARY, data=b"\x03\x04" * 160),
                        ]

                    async def send_json(self, p):
                        self.sent.append(p)

                    async def send_bytes(self, _b):
                        return None

                    async def close(self):
                        self.closed = True

                    def __aiter__(self):
                        return self

                    async def __anext__(self):
                        if self._msgs:
                            return self._msgs.pop(0)
                        await asyncio.sleep(0.1)
                        raise StopAsyncIteration

                ws = _FakeWS()
                await room.handle_participant("caller", ws)  # type: ignore[arg-type]
                self.assertEqual(sent_audio, [])  # alone in the room: no STT, no credits
                await room.close()

        asyncio.run(run())

    def test_close_during_active_tts_cancels_task_and_clears_state(self):
        async def run():
            with tempfile.TemporaryDirectory() as td:
                cfg = _cfg(td)
                room = CallRoom("r_close", "en-IN", "kn-IN", cfg, MagicMock())
                cancelled = []

                async def slow_tts():
                    try:
                        await asyncio.sleep(10.0)
                    except asyncio.CancelledError:
                        cancelled.append(True)
                        raise

                t = room._track_task(slow_tts())
                room.active_tts_tasks["callee"] = t
                fake_stream = MagicMock(close=AsyncMock())
                room.tts_streams["kn-IN|female"] = fake_stream
                room.voice_samples["caller"].extend(b"abc")
                room.voice_refs["caller"] = b"wav"
                room.spec_inflight["caller:hi"] = t

                await asyncio.sleep(0.01)
                await room.close()
                self.assertTrue(room.ended)
                self.assertEqual(cancelled, [True])
                fake_stream.close.assert_awaited_once()
                self.assertEqual(len(room.voice_samples["caller"]), 0)
                self.assertEqual(len(room.voice_refs), 0)
                self.assertEqual(len(room.spec_inflight), 0)

        asyncio.run(run())


if __name__ == "__main__":
    unittest.main()
