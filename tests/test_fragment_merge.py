"""M73 (Zero API): Test fragment merging on 400 ms mid-sentence pause vs complete '?' sentence."""

from __future__ import annotations

import asyncio
from pathlib import Path
import sys
import tempfile
import time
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


async def _run_stt_sequence(events_list, src_lang="mr-IN", tgt_lang="hi-IN"):
    translated_inputs = []
    caption_times = []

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
            for delay_s, ev in events_list:
                if delay_s > 0:
                    await asyncio.sleep(delay_s)
                yield ev
            await asyncio.sleep(0.25)

    class _FakeTTS:
        def __init__(self, *_a, **_kw):
            self._ws = object()

        async def connect(self):
            return None

        async def stream_text(self, text, on_chunk, **_kw):
            await on_chunk(b"\x01\x02" * 80, 5.0)
            return 5.0, 10.0

        async def close(self, **_kw):
            return None

    with tempfile.TemporaryDirectory() as td, \
         patch("calls_translator.room.PersistentSTTStream", _FakeSTT), \
         patch("calls_translator.room.PersistentTTSStream", _FakeTTS):
        cfg = _cfg(td)
        fallback = MagicMock()
        llm = MagicMock()
        llm.warm_route = AsyncMock()

        async def fake_stream_clauses(src_text, _sl, _tl, *, on_clause, **_kw):
            translated_inputs.append(src_text)
            out = f"TR({src_text})"
            await on_clause(out, 10.0)
            return out, 10.0, 15.0, []

        llm.stream_clauses = fake_stream_clauses
        room = CallRoom("r_m73", src_lang, tgt_lang, cfg, fallback, llm_translator=llm)

        callee_ws = MagicMock()
        callee_ws.closed = False
        t0 = time.perf_counter()

        async def _send_json(payload):
            if payload.get("type") == "caption":
                caption_times.append(round((time.perf_counter() - t0) * 1000.0, 1))

        callee_ws.send_json = AsyncMock(side_effect=_send_json)
        callee_ws.send_bytes = AsyncMock()
        room.sockets["callee"] = callee_ws

        class _FakeCallerWS:
            def __init__(self):
                self.closed = False
                self._msgs = [MagicMock(type=WSMsgType.BINARY, data=b"\x00\x00" * 160)]

            async def send_json(self, _p):
                return None

            async def send_bytes(self, _b):
                return None

            async def close(self):
                self.closed = True

            def __aiter__(self):
                return self

            async def __anext__(self):
                if self._msgs:
                    return self._msgs.pop(0)
                await asyncio.sleep(0.85)
                raise StopAsyncIteration

        await room.handle_participant("caller", _FakeCallerWS())  # type: ignore[arg-type]
        captions = [c.args[0] for c in callee_ws.send_json.call_args_list if c.args[0].get("type") == "caption"]
        await room.close()
        return translated_inputs, captions, caption_times


class TestFragmentMerge(unittest.TestCase):
    def test_two_word_no_punct_fragment_merges_across_400ms_pause(self):
        inputs, captions, _ = asyncio.run(
            _run_stt_sequence([
                (0.0, {"event": "transcript.final", "text": "तुम्ही सकाळी", "speech_end_ts": 0.0}),
                (0.40, {"event": "transcript.final", "text": "डोलो 650 घेतली का?", "speech_end_ts": 0.0}),
            ])
        )
        self.assertEqual(len(captions), 1)
        self.assertEqual(inputs, ["तुम्ही सकाळी डोलो 650 घेतली का?"])

    def test_complete_question_with_question_mark_dispatches_immediately(self):
        inputs, captions, cap_ms = asyncio.run(
            _run_stt_sequence([
                (0.0, {"event": "transcript.final", "text": "डोलो 650 घेतली का?", "speech_end_ts": 0.0}),
            ])
        )
        self.assertEqual(len(captions), 1)
        self.assertEqual(inputs, ["डोलो 650 घेतली का?"])
        # Must NOT wait for the 600 ms utterance_merge_ms hold
        self.assertLess(cap_ms[0], 250.0)

    @unittest.expectedFailure
    def test_three_word_no_punct_fragment_currently_not_held(self):
        # Documents gap: 3+ word fragments without terminal punctuation (e.g. 'You in the morning,')
        # bypass is_likely_incomplete() because of `len(all_tokens) <= 2`.
        inputs, captions, _ = asyncio.run(
            _run_stt_sequence([
                (0.0, {"event": "transcript.final", "text": "तुम्ही आज सकाळी", "speech_end_ts": 0.0}),
                (0.40, {"event": "transcript.final", "text": "डोलो 650 घेतली का?", "speech_end_ts": 0.0}),
            ])
        )
        self.assertEqual(len(captions), 1)


if __name__ == "__main__":
    unittest.main()
