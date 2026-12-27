"""M270 (zero API): Mocked unit tests for credit_cap() budget guard across clients and fallbacks."""

from __future__ import annotations

import asyncio
import dataclasses
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import AsyncMock, MagicMock, patch

APP_DIR = Path(__file__).resolve().parent.parent
if str(APP_DIR) not in sys.path:
    sys.path.insert(0, str(APP_DIR))

from calls_translator import config  # noqa: E402
from calls_translator.budget import BudgetExceeded, credit_cap  # noqa: E402
from calls_translator.sarvam_client import (  # noqa: E402
    PersistentSTTStream,
    PersistentTTSStream,
    PremiumTTSClient,
    SarvamAPIError,
    StreamingLLMTranslator,
    TranslateClient,
)
from calls_translator.usage import record_usage  # noqa: E402


def _cfg(td: str) -> config.Settings:
    return config.Settings(
        sarvam_api_key="dummy",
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


def _fake_http_resp(text: str) -> MagicMock:
    resp = MagicMock()
    resp.status_code = 200
    resp.json.return_value = {"translated_text": text}
    return resp


class TestM270CreditCap(unittest.TestCase):
    def test_spend_across_two_calls_trips_cap_before_third(self) -> None:
        async def run() -> None:
            with tempfile.TemporaryDirectory() as td:
                cfg = _cfg(td)
                tr = TranslateClient(cfg)
                tr._http = MagicMock()
                tr._http.post = AsyncMock(return_value=_fake_http_resp("ok"))
                tr._http.aclose = AsyncMock()

                # 15 chars -> 15 * 0.002 = 0.03 credits per call; cap 0.07 allows 2 (0.06), blocks a 3rd (0.09)
                with credit_cap(0.07, "two_calls"):
                    await tr.translate("abcdefghijklmno", "en-IN", "kn-IN", use_glossary=False)
                    await tr.translate("abcdefghijklmno", "en-IN", "kn-IN", use_glossary=False)
                    with self.assertRaises(BudgetExceeded):
                        await tr.translate("abcdefghijklmno", "en-IN", "kn-IN", use_glossary=False)

                self.assertEqual(tr._http.post.await_count, 2)
                await tr.close()

        asyncio.run(run())

    def test_fallback_to_mayura_counts_toward_cap(self) -> None:
        async def run() -> None:
            with tempfile.TemporaryDirectory() as td:
                cfg = _cfg(td)
                fb = TranslateClient(cfg)
                fb._http = MagicMock()
                fb._http.post = AsyncMock(return_value=_fake_http_resp("fallback_ok"))
                fb._http.aclose = AsyncMock()
                llm = StreamingLLMTranslator(cfg, fb)

                class _FailStream:
                    async def __aenter__(self):
                        raise SarvamAPIError(500, "llm down")

                    async def __aexit__(self, *_args):
                        return False

                llm._http = MagicMock()
                llm._http.stream = MagicMock(return_value=_FailStream())

                async def noop(_c, _ms):
                    return None

                # 30 chars fallback mayura -> 0.06 credits; the next fallback (5 chars, 0.01) would pass 0.065 -> blocked
                with credit_cap(0.065, "fallback"):
                    out, _f, _t, notes = await llm.stream_clauses(
                        "x" * 30, "en-IN", "kn-IN", on_clause=noop, use_glossary=False
                    )
                    self.assertEqual(out, "fallback_ok")
                    self.assertIn("fallback:mayura:v1", notes)
                    with self.assertRaises(BudgetExceeded):
                        await llm.stream_clauses(
                            "hello", "en-IN", "kn-IN", on_clause=noop, use_glossary=False
                        )

                await fb.close()

        asyncio.run(run())

    def test_no_cap_leaves_behaviour_unchanged(self) -> None:
        async def run() -> None:
            with tempfile.TemporaryDirectory() as td:
                cfg = _cfg(td)
                tr = TranslateClient(cfg)
                tr._http = MagicMock()
                tr._http.post = AsyncMock(return_value=_fake_http_resp("ok"))
                tr._http.aclose = AsyncMock()

                for _ in range(4):
                    out, _ms, _n = await tr.translate("x" * 50, "en-IN", "kn-IN", use_glossary=False)
                    self.assertEqual(out, "ok")
                self.assertEqual(tr._http.post.await_count, 4)
                await tr.close()

        asyncio.run(run())

    def test_one_long_per_char_call_is_blocked_before_it_is_sent(self) -> None:
        # 571 chars of mayura costs more than a 0.35 cap on its own (the Dec 27 overshoot): block it up front.
        async def run() -> None:
            with tempfile.TemporaryDirectory() as td:
                cfg = _cfg(td)
                tr = TranslateClient(cfg)
                tr._http = MagicMock()
                tr._http.post = AsyncMock(return_value=_fake_http_resp("ok"))
                tr._http.aclose = AsyncMock()
                with credit_cap(0.35, "long_batch"):
                    with self.assertRaises(BudgetExceeded):
                        await tr.translate("x" * 571, "en-IN", "kn-IN", use_glossary=False)
                self.assertEqual(tr._http.post.await_count, 0)
                await tr.close()

        asyncio.run(run())

    def test_long_tts_is_blocked_before_it_is_sent(self) -> None:
        # TTS is billed per character too: 500 chars (~1 credit) under a 0.05 cap must not be sent.
        async def run() -> None:
            with tempfile.TemporaryDirectory() as td:
                cfg = dataclasses.replace(_cfg(td), premium_tts_model="test-tts-model")
                http = MagicMock()
                http.post = AsyncMock(return_value=_fake_http_resp("ok"))
                rest = PremiumTTSClient(cfg, http_client=http)
                with credit_cap(0.05, "long_tts_rest"):
                    with self.assertRaises(BudgetExceeded):
                        await rest.synthesize_pcm("ಇದು ಒಂದು ಉದ್ದ ವಾಕ್ಯ. " * 25, "kn-IN")
                self.assertEqual(http.post.await_count, 0)

                ws_tts = PersistentTTSStream(cfg, "kn-IN")
                ws_tts.connect = AsyncMock(side_effect=AssertionError("must not connect over the cap"))
                chunks: list[bytes] = []

                async def on_chunk(b: bytes) -> None:
                    chunks.append(b)

                with credit_cap(0.05, "long_tts_ws"):
                    with self.assertRaises(BudgetExceeded):
                        await ws_tts.stream_text("ಇದು ಒಂದು ಉದ್ದ ವಾಕ್ಯ. " * 25, on_chunk)
                self.assertEqual(chunks, [])

        asyncio.run(run())

    def test_stt_connect_and_send_audio_blocked_over_cap(self) -> None:
        async def run() -> None:
            with tempfile.TemporaryDirectory() as td:
                cfg = _cfg(td)
                stt = PersistentSTTStream(cfg, "kn-IN")
                ws_connect = AsyncMock(side_effect=AssertionError("must not open STT websocket over the cap"))
                with patch("calls_translator.sarvam_client.websockets.connect", ws_connect):
                    with credit_cap(0.01, "stt_cap"):
                        record_usage("stt", "saaras:v4", audio_sec=10.0, path=cfg.usage_path)
                        with self.assertRaises(BudgetExceeded):
                            await stt.connect()
                        with self.assertRaises(BudgetExceeded):
                            await stt.send_audio(b"\x00\x01" * 160)
                self.assertEqual(ws_connect.await_count, 0)

        asyncio.run(run())


if __name__ == "__main__":
    unittest.main()
