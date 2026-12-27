"""M99 (zero API): Mocked round-2 branch tests for calls_translator/room.py.

Covers:
1. STT stream error/reconnect mid-call (transient reconnect, max retries, SarvamAPIError).
2. Speculative translation reuse (spec_inflight hit and timeout miss).
3. Fragment-hold path with FRAGMENT_HOLD_ON_RESUME=1 (hold then merge, max-hold flush, re-hold).
"""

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
from calls_translator.sarvam_client import SarvamAPIError  # noqa: E402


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


class _FakeCallerWS:
    def __init__(self, hold_s: float = 0.15) -> None:
        self.closed = False
        self.sent_json: list[dict] = []
        self._hold_s = hold_s
        self._step = 0

    async def send_json(self, payload: dict) -> None:
        self.sent_json.append(payload)

    async def send_bytes(self, _data: bytes) -> None:
        return None

    def __aiter__(self):
        return self

    async def __anext__(self):
        if self._step == 0:
            self._step = 1
            return MagicMock(type=WSMsgType.BINARY, data=b"\x01\x02" * 160)
        if self._step == 1:
            self._step = 2
            await asyncio.sleep(self._hold_s)
            return MagicMock(type=WSMsgType.TEXT, data='{"type": "hangup"}')
        raise StopAsyncIteration


class _FakeTTS:
    def __init__(self, *_a, **_kw) -> None:
        self._ws = object()

    async def connect(self) -> None:
        return None

    async def stream_text(self, _text, on_chunk, **_kw):
        await on_chunk(b"\x01\x02" * 80, 5.0)
        return 160, 10.0

    async def close(self, **_kw) -> None:
        return None


async def _run_room(
    stt_cls,
    llm,
    *,
    src_lang: str = "en-IN",
    tgt_lang: str = "kn-IN",
    hold_s: float = 0.15,
    spec_wait_s: float | None = None,
    **cfg_overrides,
):
    captions: list[dict] = []
    callee_ws = MagicMock()
    callee_ws.closed = False

    async def _callee_send_json(payload: dict) -> None:
        if payload.get("type") == "caption":
            captions.append(payload)

    callee_ws.send_json = AsyncMock(side_effect=_callee_send_json)
    callee_ws.send_bytes = AsyncMock()
    caller_ws = _FakeCallerWS(hold_s=hold_s)

    with tempfile.TemporaryDirectory() as td, \
         patch("calls_translator.room.PersistentSTTStream", stt_cls), \
         patch("calls_translator.room.PersistentTTSStream", _FakeTTS):
        cfg = _cfg(td, **cfg_overrides)
        room = CallRoom("r_m99", src_lang, tgt_lang, cfg, MagicMock(), llm_translator=llm)
        if spec_wait_s is not None:
            room.SPEC_INFLIGHT_MAX_WAIT_S = spec_wait_s
        room.sockets["callee"] = callee_ws
        await room.handle_participant("caller", caller_ws)
        return captions, caller_ws.sent_json, room


class TestRoomBranches2(unittest.TestCase):
    def test_stt_transient_error_reconnects_and_delivers_caption(self):
        attempts = {"n": 0}
        close_calls = {"n": 0}

        class _FlakySTT:
            def __init__(self, *_a, **_kw) -> None:
                self._ws = object()

            async def connect(self) -> None:
                return None

            async def send_audio(self, _pcm) -> None:
                return None

            async def finish(self) -> None:
                return None

            def flush_usage(self, **_kw) -> None:
                return None

            async def close(self, **_kw) -> None:
                close_calls["n"] += 1

            async def events(self):
                attempts["n"] += 1
                if attempts["n"] == 1:
                    raise RuntimeError("ws reset")
                yield {"event": "transcript.final", "text": "Hello grandma."}
                await asyncio.sleep(0.15)
                yield {"event": "session.end"}

        llm = MagicMock()
        llm.warm_route = AsyncMock()

        async def fake_stream(src_text, _sl, _tl, *, on_clause, **_kw):
            out = f"TR({src_text})"
            await on_clause(out, 10.0)
            return out, 10.0, 15.0, []

        llm.stream_clauses = fake_stream

        _real_sleep = asyncio.sleep

        async def _fast_sleep(delay: float, *args, **kwargs):
            return await _real_sleep(min(delay, 0.005), *args, **kwargs)

        async def events_fast():
            attempts["n"] += 1
            if attempts["n"] == 1:
                raise RuntimeError("ws reset")
            yield {"event": "transcript.final", "text": "Hello grandma."}
            await asyncio.sleep(0.02)
            yield {"event": "session.end"}

        _FlakySTT.events = staticmethod(events_fast)
        with patch("calls_translator.room.asyncio.sleep", side_effect=_fast_sleep):
            captions, caller_msgs, _room = asyncio.run(_run_room(_FlakySTT, llm, hold_s=0.08))
        self.assertEqual(attempts["n"], 2)
        self.assertGreaterEqual(close_calls["n"], 2)  # reconnect close + final close
        self.assertTrue(
            any(m.get("type") == "state" and m.get("status") == "reconnecting" for m in caller_msgs)
        )
        self.assertEqual(len(captions), 1)
        self.assertEqual(captions[0]["src_text"], "Hello grandma.")

    def test_stt_persistent_error_gives_up_after_max_retries(self):
        attempts = {"n": 0}

        class _BrokenSTT:
            def __init__(self, *_a, **_kw) -> None:
                self._ws = object()

            async def connect(self) -> None:
                return None

            async def send_audio(self, _pcm) -> None:
                return None

            async def finish(self) -> None:
                return None

            def flush_usage(self, **_kw) -> None:
                return None

            async def close(self, **_kw) -> None:
                return None

            async def events(self):
                attempts["n"] += 1
                raise RuntimeError("upstream dead")
                yield  # pragma: no cover

        llm = MagicMock()
        llm.warm_route = AsyncMock()

        _real_sleep = asyncio.sleep

        async def _fast_sleep(delay: float, *args, **kwargs):
            return await _real_sleep(min(delay, 0.005), *args, **kwargs)

        with patch("calls_translator.room.asyncio.sleep", side_effect=_fast_sleep):
            captions, caller_msgs, _room = asyncio.run(_run_room(_BrokenSTT, llm, hold_s=0.08))
        self.assertEqual(attempts["n"], 3)
        self.assertEqual(captions, [])
        errs = [m for m in caller_msgs if m.get("type") == "error"]
        self.assertEqual(len(errs), 1)
        self.assertIn("Speech recognition", errs[0]["message"])
        self.assertNotIn("stt-drop", errs[0]["message"])

    def test_stt_sarvam_api_error_broadcasts_and_stops(self):
        attempts = {"n": 0}

        class _ApiErrSTT:
            def __init__(self, *_a, **_kw) -> None:
                self._ws = object()

            async def connect(self) -> None:
                return None

            async def send_audio(self, _pcm) -> None:
                return None

            async def finish(self) -> None:
                return None

            def flush_usage(self, **_kw) -> None:
                return None

            async def close(self, **_kw) -> None:
                return None

            async def events(self):
                attempts["n"] += 1
                raise SarvamAPIError(402, "credits exhausted")
                yield  # pragma: no cover

        llm = MagicMock()
        llm.warm_route = AsyncMock()

        captions, caller_msgs, _room = asyncio.run(_run_room(_ApiErrSTT, llm, hold_s=0.04))
        self.assertEqual(attempts["n"], 1)
        self.assertEqual(captions, [])
        self.assertTrue(
            any(m.get("type") == "error" and m.get("status") == 402 for m in caller_msgs)
        )

    def test_speculative_inflight_hit_reuses_translation(self):
        phrase = "I took Dolo 650 after lunch."
        stream_calls: list[str] = []
        spec_calls: list[str] = []

        class _SpecSTT:
            def __init__(self, *_a, **_kw) -> None:
                self._ws = object()

            async def connect(self) -> None:
                return None

            async def send_audio(self, _pcm) -> None:
                return None

            async def finish(self) -> None:
                return None

            def flush_usage(self, **_kw) -> None:
                return None

            async def close(self, **_kw) -> None:
                return None

            async def events(self):
                yield {"event": "transcript.partial", "text": phrase}
                await asyncio.sleep(0.01)
                yield {"event": "transcript.partial", "text": phrase}
                await asyncio.sleep(0.01)  # final arrives while llm.translate is still inflight
                yield {"event": "transcript.final", "text": phrase}
                await asyncio.sleep(0.08)
                yield {"event": "session.end"}

        llm = MagicMock()
        llm.warm_route = AsyncMock()

        async def fake_translate(src_text, _sl, _tl, **_kw):
            spec_calls.append(src_text)
            await asyncio.sleep(0.03)
            return "ಊಟದ ನಂತರ ಡೋಲೋ 650 ತಗೊಂಡೆ.", 30.0, ["spec"]

        async def fake_stream(src_text, _sl, _tl, *, on_clause, **_kw):
            stream_calls.append(src_text)
            out = "STREAMED"
            await on_clause(out, 10.0)
            return out, 10.0, 15.0, []

        llm.translate = fake_translate
        llm.stream_clauses = fake_stream

        captions, _msgs, room = asyncio.run(
            _run_room(
                _SpecSTT,
                llm,
                enable_speculative=True,
                speculative_min_stable=2,
                hold_s=0.10,
            )
        )
        self.assertEqual(len(spec_calls), 1)
        self.assertEqual(stream_calls, [])
        self.assertEqual(len(captions), 1)
        self.assertTrue(captions[0]["speculative"])
        self.assertEqual(captions[0]["tgt_text"], "ಊಟದ ನಂತರ ಡೋಲೋ 650 ತಗೊಂಡೆ.")
        self.assertEqual(room.spec_inflight, {})

    def test_speculative_inflight_miss_falls_back_to_stream_clauses(self):
        phrase = "I took Dolo 650 after lunch."
        stream_calls: list[str] = []
        spec_calls: list[str] = []

        class _SpecMissSTT:
            def __init__(self, *_a, **_kw) -> None:
                self._ws = object()

            async def connect(self) -> None:
                return None

            async def send_audio(self, _pcm) -> None:
                return None

            async def finish(self) -> None:
                return None

            def flush_usage(self, **_kw) -> None:
                return None

            async def close(self, **_kw) -> None:
                return None

            async def events(self):
                yield {"event": "transcript.partial", "text": phrase}
                await asyncio.sleep(0.01)
                yield {"event": "transcript.partial", "text": phrase}
                await asyncio.sleep(0.01)
                yield {"event": "transcript.final", "text": phrase}
                await asyncio.sleep(0.08)
                yield {"event": "session.end"}

        llm = MagicMock()
        llm.warm_route = AsyncMock()

        async def slow_translate(src_text, _sl, _tl, **_kw):
            spec_calls.append(src_text)
            await asyncio.sleep(0.15)  # exceeds spec_wait_s=0.02
            return "LATE_SPEC", 150.0, []

        async def fake_stream(src_text, _sl, _tl, *, on_clause, **_kw):
            stream_calls.append(src_text)
            out = "STREAM_FALLBACK 650"
            await on_clause(out, 10.0)
            return out, 10.0, 15.0, []

        llm.translate = slow_translate
        llm.stream_clauses = fake_stream

        captions, _msgs, _room = asyncio.run(
            _run_room(
                _SpecMissSTT,
                llm,
                enable_speculative=True,
                speculative_min_stable=2,
                spec_wait_s=0.02,
                hold_s=0.10,
            )
        )
        self.assertEqual(len(spec_calls), 1)
        self.assertEqual(stream_calls, [phrase])
        self.assertEqual(len(captions), 1)
        self.assertFalse(captions[0]["speculative"])
        self.assertEqual(captions[0]["tgt_text"], "STREAM_FALLBACK 650")

    def test_fragment_hold_on_resume_holds_then_merges(self):
        translated: list[str] = []

        class _ResumeSTT:
            def __init__(self, *_a, **_kw) -> None:
                self._ws = object()

            async def connect(self) -> None:
                return None

            async def send_audio(self, _pcm) -> None:
                return None

            async def finish(self) -> None:
                return None

            def flush_usage(self, **_kw) -> None:
                return None

            async def close(self, **_kw) -> None:
                return None

            async def events(self):
                # Unpunctuated >2-word final triggers 120ms probe when fragment_hold_on_resume=True.
                yield {"event": "transcript.final", "text": "Good morning grandma I wanted to ask"}
                await asyncio.sleep(0.02)
                yield {"event": "vad.speech_start"}
                yield {"event": "transcript.partial", "text": "whether you took"}
                await asyncio.sleep(0.02)
                yield {"event": "transcript.final", "text": "whether you took your medicine."}
                await asyncio.sleep(0.05)
                yield {"event": "session.end"}

        llm = MagicMock()
        llm.warm_route = AsyncMock()

        async def fake_stream(src_text, _sl, _tl, *, on_clause, **_kw):
            translated.append(src_text)
            out = f"TR({src_text})"
            await on_clause(out, 10.0)
            return out, 10.0, 15.0, []

        llm.stream_clauses = fake_stream

        captions, _msgs, _room = asyncio.run(
            _run_room(
                _ResumeSTT,
                llm,
                fragment_hold_on_resume=True,
                fragment_resume_probe_ms=120,
                fragment_max_hold_ms=300,
                hold_s=0.10,
            )
        )
        self.assertEqual(len(translated), 1)
        self.assertEqual(
            translated[0],
            "Good morning grandma I wanted to ask whether you took your medicine.",
        )
        self.assertEqual(len(captions), 1)

    def test_fragment_hold_on_resume_max_hold_flushes(self):
        translated: list[str] = []

        class _MaxHoldSTT:
            def __init__(self, *_a, **_kw) -> None:
                self._ws = object()

            async def connect(self) -> None:
                return None

            async def send_audio(self, _pcm) -> None:
                return None

            async def finish(self) -> None:
                return None

            def flush_usage(self, **_kw) -> None:
                return None

            async def close(self, **_kw) -> None:
                return None

            async def events(self):
                yield {"event": "transcript.final", "text": "Good morning grandma I wanted to ask"}
                await asyncio.sleep(0.01)
                # Partial extends hold until fragment_max_hold_ms=80ms, then no final ever arrives.
                yield {"event": "transcript.partial", "text": "about your"}
                await asyncio.sleep(0.14)
                yield {"event": "session.end"}

        llm = MagicMock()
        llm.warm_route = AsyncMock()

        async def fake_stream(src_text, _sl, _tl, *, on_clause, **_kw):
            translated.append(src_text)
            out = f"TR({src_text})"
            await on_clause(out, 10.0)
            return out, 10.0, 15.0, []

        llm.stream_clauses = fake_stream

        captions, _msgs, _room = asyncio.run(
            _run_room(
                _MaxHoldSTT,
                llm,
                fragment_hold_on_resume=True,
                fragment_resume_probe_ms=60,
                fragment_max_hold_ms=80,
                hold_s=0.16,
            )
        )
        self.assertEqual(translated, ["Good morning grandma I wanted to ask"])
        self.assertEqual(len(captions), 1)

    def test_fragment_hold_consecutive_incomplete_reholds_and_merges(self):
        translated: list[str] = []

        class _DoubleIncompleteSTT:
            def __init__(self, *_a, **_kw) -> None:
                self._ws = object()

            async def connect(self) -> None:
                return None

            async def send_audio(self, _pcm) -> None:
                return None

            async def finish(self) -> None:
                return None

            def flush_usage(self, **_kw) -> None:
                return None

            async def close(self, **_kw) -> None:
                return None

            async def events(self):
                yield {"event": "transcript.final", "text": "Me"}
                await asyncio.sleep(0.01)
                yield {"event": "transcript.final", "text": "and mom"}
                await asyncio.sleep(0.01)
                yield {"event": "transcript.final", "text": "called you."}
                await asyncio.sleep(0.05)
                yield {"event": "session.end"}

        llm = MagicMock()
        llm.warm_route = AsyncMock()

        async def fake_stream(src_text, _sl, _tl, *, on_clause, **_kw):
            translated.append(src_text)
            out = f"TR({src_text})"
            await on_clause(out, 10.0)
            return out, 10.0, 15.0, []

        llm.stream_clauses = fake_stream

        captions, _msgs, _room = asyncio.run(
            _run_room(
                _DoubleIncompleteSTT,
                llm,
                fragment_hold_on_resume=True,
                fragment_resume_probe_ms=120,
                fragment_max_hold_ms=300,
                hold_s=0.10,
            )
        )
        self.assertEqual(translated, ["Me and mom called you."])
        self.assertEqual(len(captions), 1)

    def test_tts_runtime_error_resets_state_notifies_speaker_and_next_turn_works(self):
        peer_events: list[dict] = []
        outcomes: list[tuple[bool, bool]] = []
        tts_calls = {"n": 0}

        class _TwoTurnSTT:
            def __init__(self, *_a, **_kw) -> None:
                self._ws = object()

            async def connect(self) -> None:
                return None

            async def send_audio(self, _pcm) -> None:
                return None

            async def finish(self) -> None:
                return None

            def flush_usage(self, **_kw) -> None:
                return None

            async def close(self, **_kw) -> None:
                return None

            async def events(self):
                yield {"event": "transcript.final", "text": "First line."}
                await asyncio.sleep(0.05)
                yield {"event": "transcript.final", "text": "Second line."}
                await asyncio.sleep(0.05)
                yield {"event": "session.end"}

        class _FailOnceTTS:
            def __init__(self, *_a, **_kw) -> None:
                self._ws = object()

            async def connect(self) -> None:
                return None

            async def stream_text(self, _text, on_chunk, **_kw):
                tts_calls["n"] += 1
                if tts_calls["n"] == 1:
                    raise RuntimeError("tts boom")
                await on_chunk(b"\x01\x02" * 80, 5.0)
                return 160, 10.0

            async def close(self, **_kw) -> None:
                return None

        llm = MagicMock()
        llm.warm_route = AsyncMock()

        async def fake_stream(src_text, _sl, _tl, *, on_clause, **_kw):
            out = f"TR({src_text})"
            await on_clause(out, 10.0)
            return out, 10.0, 15.0, []

        llm.stream_clauses = fake_stream

        async def run():
            callee_ws = MagicMock()
            callee_ws.closed = False

            async def _callee_send(payload: dict) -> None:
                peer_events.append(payload)

            callee_ws.send_json = AsyncMock(side_effect=_callee_send)
            callee_ws.send_bytes = AsyncMock()
            caller_ws = _FakeCallerWS(hold_s=0.18)

            with tempfile.TemporaryDirectory() as td, \
                 patch("calls_translator.room.PersistentSTTStream", _TwoTurnSTT), \
                 patch("calls_translator.room.PersistentTTSStream", _FailOnceTTS):
                cfg = _cfg(td)
                room = CallRoom(
                    "r_m184",
                    "en-IN",
                    "kn-IN",
                    cfg,
                    MagicMock(),
                    llm_translator=llm,
                    on_turn_outcome=lambda err, fb: outcomes.append((err, fb)),
                )
                room.sockets["callee"] = callee_ws
                await room.handle_participant("caller", caller_ws)
                return caller_ws.sent_json

        caller_msgs = asyncio.run(run())
        self.assertEqual(tts_calls["n"], 2)
        peer_states = [e.get("status") for e in peer_events if e.get("type") == "state" and e.get("status") in ("playing", "listening")]
        self.assertEqual(peer_states, ["playing", "listening", "playing", "listening"])
        caller_errors = [m.get("message") for m in caller_msgs if m.get("type") == "error"]
        self.assertEqual(caller_errors, ["Could not deliver that line. Please say it again."])
        captions = [e.get("tgt_text") for e in peer_events if e.get("type") == "caption"]
        self.assertEqual(captions, ["TR(Second line.)"])
        self.assertEqual(outcomes, [(True, False), (False, False)])

    def test_tts_connect_error_gets_same_recovery_and_next_turn_works(self):
        peer_events: list[dict] = []
        outcomes: list[tuple[bool, bool]] = []
        tts_calls = {"n": 0}

        class _TwoTurnSTT:
            def __init__(self, *_a, **_kw) -> None:
                self._ws = object()

            async def connect(self) -> None:
                return None

            async def send_audio(self, _pcm) -> None:
                return None

            async def finish(self) -> None:
                return None

            def flush_usage(self, **_kw) -> None:
                return None

            async def close(self, **_kw) -> None:
                return None

            async def events(self):
                yield {"event": "transcript.final", "text": "First line."}
                await asyncio.sleep(0.05)
                yield {"event": "transcript.final", "text": "Second line."}
                await asyncio.sleep(0.05)
                yield {"event": "session.end"}

        class _FailOnceTTS:
            def __init__(self, *_a, **_kw) -> None:
                self._ws = object()

            async def connect(self) -> None:
                tts_calls["n"] += 1
                # 1 = warm-up at join, 2 = first turn: both fail, so the turn itself hits a connect error.
                if tts_calls["n"] <= 2:
                    raise RuntimeError("tts connect boom")

            async def stream_text(self, _text, on_chunk, **_kw):
                await on_chunk(b"\x01\x02" * 80, 5.0)
                return 160, 10.0

            async def close(self, **_kw) -> None:
                return None

        llm = MagicMock()
        llm.warm_route = AsyncMock()

        async def fake_stream(src_text, _sl, _tl, *, on_clause, **_kw):
            out = f"TR({src_text})"
            await on_clause(out, 10.0)
            return out, 10.0, 15.0, []

        llm.stream_clauses = fake_stream

        async def run():
            callee_ws = MagicMock()
            callee_ws.closed = False

            async def _callee_send(payload: dict) -> None:
                peer_events.append(payload)

            callee_ws.send_json = AsyncMock(side_effect=_callee_send)
            callee_ws.send_bytes = AsyncMock()
            caller_ws = _FakeCallerWS(hold_s=0.18)

            with tempfile.TemporaryDirectory() as td, \
                 patch("calls_translator.room.PersistentSTTStream", _TwoTurnSTT), \
                 patch("calls_translator.room.PersistentTTSStream", _FailOnceTTS):
                cfg = _cfg(td)
                room = CallRoom(
                    "r_connect",
                    "en-IN",
                    "kn-IN",
                    cfg,
                    MagicMock(),
                    llm_translator=llm,
                    on_turn_outcome=lambda err, fb: outcomes.append((err, fb)),
                )
                room.sockets["callee"] = callee_ws
                await room.handle_participant("caller", caller_ws)
                return caller_ws.sent_json

        caller_msgs = asyncio.run(run())
        self.assertEqual(tts_calls["n"], 3)
        peer_states = [e.get("status") for e in peer_events if e.get("type") == "state" and e.get("status") in ("playing", "listening")]
        self.assertEqual(peer_states, ["playing", "listening", "playing", "listening"])
        caller_errors = [m.get("message") for m in caller_msgs if m.get("type") == "error"]
        self.assertEqual(
            caller_errors,
            [
                "Voice setup had a problem. Your call still works; please try again if you can't hear them.",
                "Could not deliver that line. Please say it again.",
            ],
        )
        captions = [e.get("tgt_text") for e in peer_events if e.get("type") == "caption"]
        self.assertEqual(captions, ["TR(Second line.)"])
        self.assertEqual(outcomes, [(True, False), (True, False), (False, False)])  # warm-up fail, turn fail, turn ok

    def test_clone_connect_failure_broadcasts_own_voice_off(self):
        class _FailConnectClone:
            def __init__(self, *_a, **_kw) -> None:
                pass

            async def connect(self) -> None:
                raise RuntimeError("clone connect denied")

            async def close(self) -> None:
                return None

        async def run():
            caller_ws = MagicMock()
            caller_ws.closed = False
            caller_ws.sent_json = []
            caller_ws.send_json = AsyncMock(side_effect=caller_ws.sent_json.append)
            callee_ws = MagicMock()
            callee_ws.closed = False
            callee_events: list[dict] = []
            callee_ws.send_json = AsyncMock(side_effect=callee_events.append)

            with tempfile.TemporaryDirectory() as td, \
                 patch("calls_translator.room.CloneTTSStream", _FailConnectClone), \
                 patch("calls_translator.room.PersistentTTSStream", _FakeTTS):
                room = CallRoom(
                    "r_m186a",
                    "en-IN",
                    "kn-IN",
                    _cfg(td),
                    MagicMock(),
                    clone_voice=True,
                )
                room.sockets["caller"] = caller_ws
                room.sockets["callee"] = callee_ws
                room.voice_consent.add("caller")
                room.voice_refs["caller"] = b"RIFFfakewav"
                tts = await room.ensure_tts("kn-IN", "caller", listener_role="callee")
                return room, tts, caller_ws.sent_json, callee_events

        room, tts, caller_msgs, callee_events = asyncio.run(run())
        self.assertIsInstance(tts, _FakeTTS)
        self.assertIn("caller", room.clone_failed)
        expected = {"type": "own_voice", "role": "caller", "status": "off", "reason": "unavailable"}
        self.assertIn(expected, caller_msgs)
        self.assertIn(expected, callee_events)

    def test_clone_mid_turn_failure_drops_stream_and_falls_back_next_turn(self):
        peer_events: list[dict] = []
        clone_closed = {"n": 0}
        std_stream_calls = {"n": 0}

        class _TwoTurnSTT:
            def __init__(self, *_a, **_kw) -> None:
                self._ws = object()

            async def connect(self) -> None:
                return None

            async def send_audio(self, _pcm) -> None:
                return None

            async def finish(self) -> None:
                return None

            def flush_usage(self, **_kw) -> None:
                return None

            async def close(self, **_kw) -> None:
                return None

            async def events(self):
                yield {"event": "transcript.final", "text": "First cloned line."}
                await asyncio.sleep(0.05)
                yield {"event": "transcript.final", "text": "Second standard line."}
                await asyncio.sleep(0.05)
                yield {"event": "session.end"}

        class _BrokenMidTurnClone:
            def __init__(self, *_a, **_kw) -> None:
                self._ws = object()

            async def connect(self) -> None:
                return None

            async def stream_text(self, _text, _on_chunk, **_kw):
                raise RuntimeError("clone stream dropped")

            async def close(self) -> None:
                clone_closed["n"] += 1

        class _CountingStdTTS(_FakeTTS):
            async def stream_text(self, _text, on_chunk, **_kw):
                std_stream_calls["n"] += 1
                await on_chunk(b"\x01\x02" * 80, 5.0)
                return 160, 10.0

        llm = MagicMock()
        llm.warm_route = AsyncMock()

        async def fake_stream(src_text, _sl, _tl, *, on_clause, **_kw):
            out = f"TR({src_text})"
            await on_clause(out, 10.0)
            return out, 10.0, 15.0, []

        llm.stream_clauses = fake_stream

        async def run():
            callee_ws = MagicMock()
            callee_ws.closed = False
            callee_ws.send_json = AsyncMock(side_effect=peer_events.append)
            callee_ws.send_bytes = AsyncMock()
            caller_ws = _FakeCallerWS(hold_s=0.18)

            with tempfile.TemporaryDirectory() as td, \
                 patch("calls_translator.room.PersistentSTTStream", _TwoTurnSTT), \
                 patch("calls_translator.room.CloneTTSStream", _BrokenMidTurnClone), \
                 patch("calls_translator.room.PersistentTTSStream", _CountingStdTTS):
                room = CallRoom(
                    "r_m186b",
                    "en-IN",
                    "kn-IN",
                    _cfg(td),
                    MagicMock(),
                    llm_translator=llm,
                    clone_voice=True,
                )
                room.sockets["callee"] = callee_ws
                room.voice_consent.add("caller")
                room.voice_refs["caller"] = b"RIFFfakewav"
                await room.handle_participant("caller", caller_ws)
                return room, caller_ws.sent_json

        room, caller_msgs = asyncio.run(run())
        self.assertIn("caller", room.clone_failed)
        self.assertNotIn("kn-IN|clone:caller", room.tts_streams)
        self.assertEqual(clone_closed["n"], 1)
        self.assertEqual(std_stream_calls["n"], 1)
        expected_off = {"type": "own_voice", "role": "caller", "status": "off", "reason": "unavailable"}
        self.assertIn(expected_off, caller_msgs)
        self.assertIn(expected_off, peer_events)
        captions = [e.get("tgt_text") for e in peer_events if e.get("type") == "caption"]
        self.assertEqual(captions, ["TR(Second standard line.)"])

    def test_pending_fragment_flushes_on_close_if_peer_connected_else_drops(self):
        class _IncompleteThenEndSTT:
            def __init__(self, *_a, **_kw) -> None:
                self._ws = object()

            async def connect(self) -> None:
                return None

            async def send_audio(self, _pcm) -> None:
                return None

            async def finish(self) -> None:
                return None

            def flush_usage(self, **_kw) -> None:
                return None

            async def close(self, **_kw) -> None:
                return None

            async def events(self):
                # Incomplete fragment (<=2 words, no terminal punctuation) held past hold_s
                yield {"event": "transcript.final", "text": "And take"}
                await asyncio.sleep(0.02)
                yield {"event": "session.end"}

        llm = MagicMock()
        llm.warm_route = AsyncMock()
        translated: list[str] = []

        async def fake_stream(src_text, _sl, _tl, *, on_clause, **_kw):
            translated.append(src_text)
            out = f"TR({src_text})"
            await on_clause(out, 10.0)
            return out, 10.0, 15.0, []

        llm.stream_clauses = fake_stream

        # Peer still connected -> fragment must flush on hangup
        captions_open, _msgs, _room = asyncio.run(
            _run_room(_IncompleteThenEndSTT, llm, utterance_merge_ms=1000, hold_s=0.05)
        )
        self.assertEqual(translated, ["And take"])
        self.assertEqual([c.get("tgt_text") for c in captions_open], ["TR(And take)"])

        # Peer already disconnected -> fragment must be dropped (no translate call)
        translated.clear()

        async def run_peer_closed():
            peer_ws = MagicMock()
            peer_ws.closed = True
            peer_ws.send_json = AsyncMock()
            peer_ws.send_bytes = AsyncMock()
            caller_ws = _FakeCallerWS(hold_s=0.05)
            with tempfile.TemporaryDirectory() as td, \
                 patch("calls_translator.room.PersistentSTTStream", _IncompleteThenEndSTT), \
                 patch("calls_translator.room.PersistentTTSStream", _FakeTTS):
                room = CallRoom("r_m196_closed", "en-IN", "kn-IN", _cfg(td, utterance_merge_ms=1000), MagicMock(), llm_translator=llm)
                room.sockets["callee"] = peer_ws
                await room.handle_participant("caller", caller_ws)

        asyncio.run(run_peer_closed())
        self.assertEqual(translated, [])


if __name__ == "__main__":
    unittest.main()
