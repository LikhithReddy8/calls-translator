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


def _cfg(td: str, **overrides) -> config.Settings:
    base = dict(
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
    base.update(overrides)
    return config.Settings(**base)


async def _run_stt_sequence(events_list, src_lang="mr-IN", tgt_lang="hi-IN", **cfg_overrides):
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
        cfg = _cfg(td, **cfg_overrides)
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
                await asyncio.sleep(2.4)
                raise StopAsyncIteration

        await room.handle_participant("caller", _FakeCallerWS())  # type: ignore[arg-type]
        captions = [c.args[0] for c in callee_ws.send_json.call_args_list if c.args[0].get("type") == "caption"]
        await room.close()
        return translated_inputs, captions, caption_times


class TestFragmentMerge(unittest.TestCase):
    @unittest.expectedFailure
    def test_realistic_pause_where_2nd_final_arrives_after_speaking_1_8s(self):
        # Realistic timing: 1st final arrives after 400ms pause, speaker resumes,
        # and 2nd final arrives ~1.8s later after finishing the 2nd clause (>600ms hold).
        inputs, captions, _ = asyncio.run(
            _run_stt_sequence([
                (0.0, {"event": "transcript.final", "text": "तुम्ही सकाळी", "speech_end_ts": 0.0}),
                (1.80, {"event": "transcript.final", "text": "डोलो 650 घेतली का?", "speech_end_ts": 0.0}),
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

    def test_flag_on_merges_realistic_1_8s_pause_when_partial_resumes_within_300ms(self):
        inputs, captions, _ = asyncio.run(
            _run_stt_sequence(
                [
                    (0.0, {"event": "transcript.final", "text": "तुम्ही आज सकाळी", "speech_end_ts": 0.0}),
                    (0.15, {"event": "transcript.partial", "text": "डोलो 650"}),
                    (1.65, {"event": "transcript.final", "text": "डोलो 650 घेतली का?", "speech_end_ts": 0.0}),
                ],
                fragment_hold_on_resume=True,
            )
        )
        self.assertEqual(len(captions), 1)
        self.assertEqual(inputs, ["तुम्ही आज सकाळी डोलो 650 घेतली का?"])

    def test_flag_on_complete_question_0ms_and_unpunctuated_no_resume_under_300ms(self):
        # Complete '?' dispatches immediately (0ms hold)
        _iq, caps_q, ms_q = asyncio.run(
            _run_stt_sequence(
                [(0.0, {"event": "transcript.final", "text": "डोलो 650 घेतली का?", "speech_end_ts": 0.0})],
                fragment_hold_on_resume=True,
            )
        )
        self.assertEqual(len(caps_q), 1)
        self.assertLess(ms_q[0], 200.0)

        # Unpunctuated complete sentence with NO resume flushes after <=300ms probe (+overhead)
        inputs_u, caps_u, ms_u = asyncio.run(
            _run_stt_sequence(
                [(0.0, {"event": "transcript.final", "text": "मी आत्ताच जेवले बीपी ठीक आहे", "speech_end_ts": 0.0})],
                fragment_hold_on_resume=True,
            )
        )
        self.assertEqual(len(caps_u), 1)
        self.assertEqual(inputs_u, ["मी आत्ताच जेवले बीपी ठीक आहे"])
        self.assertLess(ms_u[0], 450.0)


if __name__ == "__main__":
    unittest.main()
