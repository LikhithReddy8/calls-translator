"""M96 (zero API): Mocked tests for calls_translator/greetings.py."""

from __future__ import annotations

import asyncio
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import AsyncMock, MagicMock, patch

APP_DIR = Path(__file__).resolve().parent.parent
if str(APP_DIR) not in sys.path:
    sys.path.insert(0, str(APP_DIR))

from calls_translator import config  # noqa: E402
from calls_translator.greetings import GreetingService  # noqa: E402
from calls_translator.languages import get_language  # noqa: E402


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


class TestGreetingsBranches(unittest.TestCase):
    def test_cache_hit_skips_all_sarvam_calls(self):
        async def run():
            with tempfile.TemporaryDirectory() as td:
                cfg = _cfg(td)
                premium = MagicMock()
                premium.is_available_for.side_effect = AssertionError("should not check premium on cache hit")
                premium.synthesize_pcm = AsyncMock(side_effect=AssertionError("should not call premium"))

                svc = GreetingService(cfg, premium_tts=premium)
                cached_wav = b"RIFF" + (b"\x00" * 40) + (b"\x11\x22" * 16)
                svc._path("kn-IN").write_bytes(cached_wav)

                with patch("calls_translator.greetings.PersistentTTSStream", side_effect=AssertionError("no WS TTS")):
                    wav, hit, source = await svc.get_or_synthesize("kn-IN")

                self.assertEqual(wav, cached_wav)
                self.assertTrue(hit)
                self.assertEqual(source, "cache")

        asyncio.run(run())

    def test_cache_miss_uses_premium_tts_and_caches_to_disk(self):
        async def run():
            with tempfile.TemporaryDirectory() as td:
                cfg = _cfg(td)
                premium = MagicMock()
                premium.is_available_for.return_value = True
                premium.synthesize_pcm = AsyncMock(return_value=(b"\x22\x33" * 20, 16000))

                svc = GreetingService(cfg, premium_tts=premium)
                wav, hit, source = await svc.get_or_synthesize("en-IN")

                self.assertFalse(hit)
                self.assertEqual(source, "premium-tts")
                self.assertTrue(wav.startswith(b"RIFF"))
                self.assertTrue(svc._path("en-IN").is_file())
                self.assertEqual(premium.synthesize_pcm.await_args.kwargs["emotion_tag"], "<happy>")

                # Second call must hit disk cache with no extra synthesis
                wav2, hit2, source2 = await svc.get_or_synthesize("en-IN")
                self.assertEqual(wav2, wav)
                self.assertTrue(hit2)
                self.assertEqual(source2, "cache")
                premium.synthesize_pcm.assert_awaited_once()

        asyncio.run(run())

    def test_fallback_to_persistent_tts_when_premium_fails(self):
        async def run():
            with tempfile.TemporaryDirectory() as td:
                cfg = _cfg(td)
                premium = MagicMock()
                premium.is_available_for.return_value = True
                premium.synthesize_pcm = AsyncMock(return_value=None)

                fake_tts = MagicMock()
                fake_tts.connect = AsyncMock()
                fake_tts.close = AsyncMock()

                async def fake_stream_text(_text, on_chunk, clause_streaming=False):
                    await on_chunk(b"\x44\x55" * 16, 15.0)
                    return 32, 15.0

                fake_tts.stream_text = AsyncMock(side_effect=fake_stream_text)

                svc = GreetingService(cfg, premium_tts=premium)
                with patch("calls_translator.greetings.PersistentTTSStream", return_value=fake_tts):
                    wav, hit, source = await svc.get_or_synthesize("kn-IN")

                self.assertFalse(hit)
                self.assertEqual(source, get_language("kn-IN").tts_model)
                self.assertTrue(wav.startswith(b"RIFF"))
                fake_tts.connect.assert_awaited_once()
                fake_tts.close.assert_awaited_once()

        asyncio.run(run())

    def test_empty_pcm_from_tts_raises_runtime_error(self):
        async def run():
            with tempfile.TemporaryDirectory() as td:
                cfg = _cfg(td)
                fake_tts = MagicMock()
                fake_tts.connect = AsyncMock()
                fake_tts.close = AsyncMock()
                fake_tts.stream_text = AsyncMock(return_value=(0, None))

                svc = GreetingService(cfg, premium_tts=None)
                with patch("calls_translator.greetings.PersistentTTSStream", return_value=fake_tts):
                    with self.assertRaises(RuntimeError):
                        await svc.get_or_synthesize("hi-IN")

                fake_tts.close.assert_awaited_once()

        asyncio.run(run())


if __name__ == "__main__":
    unittest.main()
