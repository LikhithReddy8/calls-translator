"""M93 (zero API): Mocked tests for uncovered live-call branches in calls_translator/sarvam_client.py."""

from __future__ import annotations

import asyncio
import base64
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import AsyncMock, MagicMock, patch

import websockets

APP_DIR = Path(__file__).resolve().parent.parent
if str(APP_DIR) not in sys.path:
    sys.path.insert(0, str(APP_DIR))

from calls_translator import config  # noqa: E402
from calls_translator.sarvam_client import (  # noqa: E402
    PersistentSTTStream,
    PersistentTTSStream,
    SarvamAPIError,
    StreamingLLMTranslator,
)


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


class _FakeStreamResp:
    def __init__(self, status_code: int, lines: list[str] | None = None, body: bytes = b"err") -> None:
        self.status_code = status_code
        self._lines = lines or []
        self._body = body

    async def __aenter__(self):
        return self

    async def __aexit__(self, exc_type, exc, tb):
        return False

    async def aread(self) -> bytes:
        return self._body

    async def aiter_lines(self):
        for line in self._lines:
            yield line


class _FakeWSState:
    def __init__(self, name: str = "OPEN") -> None:
        self.name = name


class _FakeTTSWS:
    def __init__(self, frames: list[object]) -> None:
        self.state = _FakeWSState("OPEN")
        self._frames = list(frames)
        self.sent: list[str] = []
        self.closed = False

    async def send(self, msg: str) -> None:
        self.sent.append(msg)

    async def recv(self) -> str:
        item = self._frames.pop(0)
        if isinstance(item, BaseException):
            self.state = _FakeWSState("CLOSED")
            raise item
        return json.dumps(item)

    async def close(self) -> None:
        self.closed = True
        self.state = _FakeWSState("CLOSED")


class _FakeSTTWS:
    def __init__(self, frames: list[dict]) -> None:
        self.state = _FakeWSState("OPEN")
        self._frames = list(frames)
        self.sent: list[str] = []
        self.closed = False

    async def send(self, msg: str) -> None:
        self.sent.append(msg)

    def __aiter__(self):
        return self

    async def __anext__(self) -> str:
        if not self._frames:
            raise StopAsyncIteration
        return json.dumps(self._frames.pop(0))

    async def close(self) -> None:
        self.closed = True
        self.state = _FakeWSState("CLOSED")


class TestClientBranches(unittest.TestCase):
    def test_stream_clauses_429_failover_to_next_model(self):
        async def run():
            with tempfile.TemporaryDirectory() as td:
                tr = StreamingLLMTranslator(_cfg(td), MagicMock())
                sse_lines = [
                    'data: {"choices": [{"delta": {"content": "Hello."}}]}',
                    "data: [DONE]",
                ]
                tr._http = MagicMock()
                tr._http.stream = MagicMock(
                    side_effect=[
                        _FakeStreamResp(429),
                        _FakeStreamResp(200, lines=sse_lines),
                    ]
                )
                router = MagicMock()
                router.pick = MagicMock(return_value=("sarvam-105b-conversations", "https://example.invalid/v1"))
                router.record_error = MagicMock()
                router.next_after = MagicMock(return_value=("gemma4", "https://example.invalid/v2"))

                clauses: list[str] = []

                async def on_clause(c: str, _ms: float) -> None:
                    clauses.append(c)

                with patch("calls_translator.sarvam_client.get_router", return_value=router), \
                     patch("calls_translator.sarvam_client.check_translation_sanity", return_value=None):
                    out, _fms, _tms, _notes = await tr.stream_clauses(
                        "ನಮಸ್ಕಾರ", "kn-IN", "en-IN", on_clause=on_clause
                    )

                self.assertEqual(out, "Hello.")
                self.assertEqual(clauses, ["Hello."])
                router.record_error.assert_called_once()
                router.next_after.assert_called_once()
                self.assertEqual(tr._http.stream.call_count, 2)

        asyncio.run(run())

    def test_stream_clauses_persistent_error_falls_back_to_mayura(self):
        async def run():
            with tempfile.TemporaryDirectory() as td:
                tr = StreamingLLMTranslator(_cfg(td), MagicMock())
                tr._http = MagicMock()
                tr._http.stream = MagicMock(return_value=_FakeStreamResp(500, body=b"upstream down"))
                tr.fallback = MagicMock()
                tr.fallback.translate = AsyncMock(return_value=("Fallback text", 14.0, ["fb"]))

                router = MagicMock()
                router.pick = MagicMock(return_value=("sarvam-105b-conversations", "https://example.invalid/v1"))
                router.record_error = MagicMock()
                router.next_after = MagicMock(return_value=None)

                clauses: list[str] = []

                async def on_clause(c: str, _ms: float) -> None:
                    clauses.append(c)

                with patch("calls_translator.sarvam_client.get_router", return_value=router):
                    out, _fms, _tms, notes = await tr.stream_clauses(
                        "ನಮಸ್ಕಾರ", "kn-IN", "en-IN", on_clause=on_clause
                    )

                self.assertEqual(out, "Fallback text")
                self.assertEqual(clauses, ["Fallback text"])
                self.assertIn("fallback:mayura:v1", notes)
                tr.fallback.translate.assert_awaited_once()

        asyncio.run(run())

    def test_stream_clauses_sanity_guard_triggers_mayura_fallback(self):
        async def run():
            with tempfile.TemporaryDirectory() as td:
                tr = StreamingLLMTranslator(_cfg(td), MagicMock())
                sse_lines = [
                    'data: {"choices": [{"delta": {"content": "bad"}}]}',
                    "data: [DONE]",
                ]
                tr._http = MagicMock()
                tr._http.stream = MagicMock(return_value=_FakeStreamResp(200, lines=sse_lines))
                tr.fallback = MagicMock()
                tr.fallback.translate = AsyncMock(return_value=("Clean text", 18.0, []))
                router = MagicMock()
                router.pick = MagicMock(return_value=("sarvam-105b-conversations", "https://example.invalid/v1"))

                async def on_clause(_c: str, _ms: float) -> None:
                    return None

                with patch("calls_translator.sarvam_client.get_router", return_value=router), \
                     patch("calls_translator.sarvam_client.check_translation_sanity", return_value="script_mismatch"):
                    out, _fms, _tms, notes = await tr.stream_clauses(
                        "Hello", "en-IN", "kn-IN", on_clause=on_clause
                    )

                self.assertEqual(out, "Clean text")
                self.assertIn("sanity_fallback:script_mismatch", notes)
                tr.fallback.translate.assert_awaited_once()

        asyncio.run(run())

    def test_tts_stream_retries_on_ws_drop_and_strips_riff_header(self):
        async def run():
            with tempfile.TemporaryDirectory() as td:
                stream = PersistentTTSStream(_cfg(td), "kn-IN", pace=0.9)
                wav_payload = b"RIFF" + (b"\x00" * 40) + b"\x11\x22\x33\x44"
                ws_drop = _FakeTTSWS([websockets.exceptions.ConnectionClosed(None, None)])
                ws_ok = _FakeTTSWS([
                    {"type": "audio", "data": {"audio": base64.b64encode(wav_payload).decode("ascii")}},
                    {"type": "event", "data": {"event_type": "final"}},
                ])

                chunks: list[bytes] = []

                async def on_chunk(b: bytes, _ms: float | None) -> None:
                    chunks.append(b)

                with patch("calls_translator.sarvam_client.acquire_ws_open_slot", AsyncMock()), \
                     patch("calls_translator.sarvam_client.websockets.connect", AsyncMock(side_effect=[ws_drop, ws_ok])) as conn:
                    total_bytes, ttfa = await stream.stream_text("ನಮಸ್ಕಾರ", on_chunk)
                    await stream.close()

                self.assertEqual(conn.await_count, 2)
                self.assertEqual(chunks, [b"\x11\x22\x33\x44"])
                self.assertEqual(total_bytes, 4)
                self.assertIsNotNone(ttfa)
                cfg_msg = json.loads(ws_ok.sent[0])
                self.assertEqual(cfg_msg["data"]["pace"], 0.9)

        asyncio.run(run())

    def test_tts_stream_error_frame_raises_422(self):
        async def run():
            with tempfile.TemporaryDirectory() as td:
                stream = PersistentTTSStream(_cfg(td), "hi-IN")
                ws_err = _FakeTTSWS([{"type": "error", "data": {"message": "bad speaker"}}])

                async def on_chunk(_b: bytes, _ms: float | None) -> None:
                    return None

                with patch("calls_translator.sarvam_client.acquire_ws_open_slot", AsyncMock()), \
                     patch("calls_translator.sarvam_client.websockets.connect", AsyncMock(return_value=ws_err)):
                    with self.assertRaises(SarvamAPIError) as ctx:
                        await stream._synthesize_segment("नमस्ते", on_chunk, is_first_segment=True)
                    await stream.close()

                self.assertEqual(ctx.exception.status, 422)

        asyncio.run(run())

    def test_stt_stream_url_mapping_send_events_and_close_usage(self):
        async def run():
            with tempfile.TemporaryDirectory() as td:
                cfg = _cfg(td)
                stt_auto = PersistentSTTStream(cfg, "unknown")
                self.assertIn("language_code=auto", stt_auto.build_url())
                self.assertIn("model=saaras:v4", stt_auto.build_url())

                stt_od = PersistentSTTStream(cfg, "od-IN")
                self.assertIn("language_code=or-IN", stt_od.build_url())

                fake_ws = _FakeSTTWS([
                    {"type": "transcript.partial", "text": "hello"},
                    {"type": "transcript.final", "text": "hello world"},
                ])
                with patch("calls_translator.sarvam_client.acquire_ws_open_slot", AsyncMock()), \
                     patch("calls_translator.sarvam_client.websockets.connect", AsyncMock(return_value=fake_ws)):
                    await stt_od.send_audio(b"\x01\x02" * 1600)
                    await stt_od.finish()
                    evts = [e async for e in stt_od.events()]
                    await stt_od.close(note="test-stt")

                self.assertEqual(len(evts), 2)
                self.assertEqual(evts[1]["text"], "hello world")
                self.assertEqual(json.loads(fake_ws.sent[0])["event"], "audio_input")
                self.assertEqual(json.loads(fake_ws.sent[1])["event"], "end")
                self.assertTrue(fake_ws.closed)
                self.assertTrue(cfg.usage_path.exists())

        asyncio.run(run())


if __name__ == "__main__":
    unittest.main()
