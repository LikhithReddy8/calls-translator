"""Zero-API focused tests for M63: sarvam_client failover/hedge & room turn handling."""

from __future__ import annotations

import asyncio
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import AsyncMock, MagicMock

APP_DIR = Path(__file__).resolve().parent.parent
if str(APP_DIR) not in sys.path:
    sys.path.insert(0, str(APP_DIR))

from calls_translator import config  # noqa: E402
from calls_translator.room import CallRoom  # noqa: E402
from calls_translator.sarvam_client import StreamingLLMTranslator  # noqa: E402


def _cfg(td: str, **overrides) -> config.Settings:
    base = dict(
        sarvam_api_key="test",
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
        max_daily_calls=20,
        max_calls_per_ip_day=10,
        demo_disabled=False,
        usage_path=Path(td) / "usage.jsonl",
        cache_dir=Path(td) / "caches",
    )
    base.update(overrides)
    return config.Settings(**base)


class TestSarvamClientFailoverAndHedge(unittest.TestCase):
    def test_hedge_wins_when_llm_stalls_and_fallback_on_error(self):
        async def run():
            with tempfile.TemporaryDirectory() as td:
                cfg = _cfg(td)
                fallback = MagicMock()
                fallback.translate = AsyncMock(return_value=("ಹೌದು ಅಜ್ಜಿ", 40.0, ["mayura"]))
                tr = StreamingLLMTranslator(cfg, fallback)

                # 1. Same-lang / empty short-circuits
                out, ms, notes = await tr.translate("  Hello  ", "en-IN", "en-IN")
                self.assertEqual((out, ms, notes), ("Hello", 0.0, []))

                # 2. LLM stalls past hedge_ms -> mayura hedge wins
                async def slow_stream(*_a, **_kw):
                    await asyncio.sleep(0.5)
                    return "late", 500.0, 500.0, []

                tr.stream_clauses = slow_stream  # type: ignore[method-assign]
                out, _ms, notes = await tr.translate("Yes grandma", "en-IN", "kn-IN", hedge_ms=50)
                self.assertEqual(out, "ಹೌದು ಅಜ್ಜಿ")
                self.assertIn("hedged:mayura:v1", notes)

                # 3. LLM raises -> falls back cleanly to mayura
                async def broken_stream(*_a, **_kw):
                    raise RuntimeError("429 upstream")

                tr.stream_clauses = broken_stream  # type: ignore[method-assign]
                out2, _ms2, notes2 = await tr.translate("Did you eat?", "en-IN", "kn-IN", hedge_ms=500)
                self.assertEqual(out2, "ಹೌದು ಅಜ್ಜಿ")
                self.assertIn("mayura", notes2)

                # 4. translator_engine="mayura" goes straight to fallback
                cfg_may = _cfg(td, translator_engine="mayura")
                tr_may = StreamingLLMTranslator(cfg_may, fallback)
                out3, _ms3, _notes3 = await tr_may.translate("Good morning", "en-IN", "kn-IN")
                self.assertEqual(out3, "ಹೌದು ಅಜ್ಜಿ")

                await tr.close()
                await tr_may.close()

        asyncio.run(run())


class TestRoomTurnHandling(unittest.TestCase):
    def test_direct_mode_turn_broadcasts_caption_audio_and_records_transcript(self):
        async def run():
            from unittest.mock import patch
            from aiohttp import WSMsgType

            class _FakeSTT:
                def __init__(self, *_a, **_kw):
                    self._ws = object()

                async def connect(self):
                    return None

                async def send_audio(self, _pcm):
                    return None

                async def finish(self):
                    return None

                def flush_usage(self, **_kw):
                    return None

                async def close(self, **_kw):
                    return None

                async def events(self):
                    yield {"event": "transcript.partial", "text": "Yes child"}
                    yield {"event": "transcript.final", "text": "Yes child, I ate now.", "speech_end_ts": 0.0}
                    await asyncio.sleep(0.15)

            class _FakeTTS:
                def __init__(self, *_a, **_kw):
                    self._ws = object()

                async def connect(self):
                    return None

                async def stream_text(self, text, on_chunk, **_kw):
                    await on_chunk(b"\x01\x02" * 160, 10.0)
                    return 10.0, 18.0

                async def close(self, **_kw):
                    return None

            with tempfile.TemporaryDirectory() as td, \
                 patch("calls_translator.room.PersistentSTTStream", _FakeSTT), \
                 patch("calls_translator.room.PersistentTTSStream", _FakeTTS):
                cfg = _cfg(td, utterance_merge_ms=10)
                fallback = MagicMock()
                llm = MagicMock()
                llm.warm_route = AsyncMock()
                outcomes = []
                room = CallRoom(
                    "r_cov1",
                    "en-IN",
                    "kn-IN",
                    cfg,
                    fallback,
                    llm_translator=llm,
                    on_turn_outcome=lambda err, fb: outcomes.append((err, fb)),
                )

                caller_ws = MagicMock()
                caller_ws.closed = False
                caller_ws.send_json = AsyncMock()
                caller_ws.send_bytes = AsyncMock()
                room.sockets["caller"] = caller_ws

                # Callee WS yields one binary frame then closes cleanly
                class _FakeCalleeWS:
                    def __init__(self):
                        self.closed = False
                        self.sent = []
                        self._msgs = [MagicMock(type=WSMsgType.BINARY, data=b"\x00\x00" * 160)]

                    async def send_json(self, payload):
                        self.sent.append(payload)

                    async def send_bytes(self, _b):
                        return None

                    async def close(self):
                        self.closed = True

                    def __aiter__(self):
                        return self

                    async def __anext__(self):
                        if self._msgs:
                            return self._msgs.pop(0)
                        await asyncio.sleep(0.35)
                        raise StopAsyncIteration

                callee_ws = _FakeCalleeWS()
                await room.handle_participant("callee", callee_ws)  # type: ignore[arg-type]

                captions = [c.args[0] for c in caller_ws.send_json.call_args_list if c.args[0].get("type") == "caption"]
                self.assertEqual(len(captions), 1)
                self.assertEqual(captions[0]["role"], "callee")
                self.assertIn("Yes child", captions[0]["tgt_text"])
                self.assertGreaterEqual(caller_ws.send_bytes.call_count, 1)
                self.assertEqual(len(room.transcript_log), 1)
                self.assertEqual(outcomes, [(False, False)])
                await room.close()

        asyncio.run(run())


if __name__ == "__main__":
    unittest.main()
