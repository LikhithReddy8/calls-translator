"""Zero-credit unit tests for M10 non-live REST TTS (Sarvam's latest TTS model).

All HTTP calls are mocked with httpx.MockTransport. Tests use a synthetic placeholder
env value and verify it is never written to usage.jsonl or log output.

Run from workspace root:
    python3 -m unittest app/tests/test_premium_tts.py -v
"""

from __future__ import annotations

import asyncio
import base64
import io
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch
import wave

import httpx

APP_DIR = Path(__file__).resolve().parent.parent
if str(APP_DIR) not in sys.path:
    sys.path.insert(0, str(APP_DIR))

from calls_translator import autotalk, config, demo, memory, sarvam_client, usage  # noqa: E402

MOCK_MODEL_SENTINEL = "mock-env-latest-tts-id-do-not-log"


def _make_wav_b64(pcm_bytes: bytes, sample_rate: int = 16000) -> str:
    buf = io.BytesIO()
    with wave.open(buf, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sample_rate)
        wf.writeframes(pcm_bytes)
    return base64.b64encode(buf.getvalue()).decode("ascii")


def _make_settings(td: str, *, premium_model: str = MOCK_MODEL_SENTINEL, api_key: str = "dummy_key") -> config.Settings:
    return config.Settings(
        sarvam_api_key=api_key,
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
        max_daily_calls=10,
        max_calls_per_ip_day=10,
        demo_disabled=False,
        usage_path=Path(td) / "usage.jsonl",
        cache_dir=Path(td) / "cache",
        premium_tts_model=premium_model,
    )


class TestPremiumTTSHelpers(unittest.TestCase):
    def test_speaker_map_matches_spec(self):
        self.assertEqual(
            sarvam_client.PREMIUM_TTS_SPEAKERS,
            {
                "en-IN": "aparna_en_companion",
                "kn-IN": "suchitra_kn_narration",
                "te-IN": "kavitha_te_narration",
                "ta-IN": "gokul_ta_narration",
                "hi-IN": "roopa_hi_companion",
                "mr-IN": "mrunal_mr_narration",
                "pa-IN": "harpreet_pa_narration",
            },
        )

    def test_split_text_sentence_boundaries(self):
        self.assertEqual(sarvam_client.split_text_for_premium_tts(""), [])
        short = "Warm family call completed."
        self.assertEqual(sarvam_client.split_text_for_premium_tts(short), [short])

        # Build text > 500 chars with sentence boundaries
        sentences = [f"Turn {i} went very well and everyone smiled warmly." for i in range(18)]
        long_text = " ".join(sentences)
        self.assertGreater(len(long_text), 500)
        chunks = sarvam_client.split_text_for_premium_tts(long_text, max_chars=500)
        self.assertGreaterEqual(len(chunks), 2)
        for ch in chunks:
            self.assertLessEqual(len(ch), 500)
            self.assertTrue(ch.endswith("."), f"Chunk did not break on sentence end: {ch[-30:]!r}")

    def test_split_text_indic_danda_and_oversized_sentence(self):
        hi_text = " ".join(["आज परिवार से बहुत अच्छी बात हुई और सब खुश हैं।"] * 20)
        chunks = sarvam_client.split_text_for_premium_tts(hi_text, max_chars=500)
        self.assertGreaterEqual(len(chunks), 2)
        self.assertTrue(all(len(c) <= 500 and c.endswith("।") for c in chunks))

        no_punct = "word " * 140
        chunks2 = sarvam_client.split_text_for_premium_tts(no_punct, max_chars=500)
        self.assertGreaterEqual(len(chunks2), 2)
        self.assertTrue(all(len(c) <= 500 for c in chunks2))

    def test_english_only_emotion_tags(self):
        self.assertEqual(
            sarvam_client.apply_english_emotion_tag("What a lovely call!", "en-IN", emotion_tag="<happy>"),
            "<happy> What a lovely call!",
        )
        # Do not double-tag
        self.assertEqual(
            sarvam_client.apply_english_emotion_tag("[LAUGH] That was funny!", "en-IN", emotion_tag="<happy>"),
            "[LAUGH] That was funny!",
        )
        # Never add to Indic text, and strip accidental tags
        self.assertEqual(
            sarvam_client.apply_english_emotion_tag("ಇಂದು ಒಳ್ಳೆಯ ಕರೆ ಆಯಿತು.", "kn-IN", emotion_tag="<happy>"),
            "ಇಂದು ಒಳ್ಳೆಯ ಕರೆ ಆಯಿತು.",
        )
        self.assertEqual(
            sarvam_client.apply_english_emotion_tag("<happy> नमस्ते!", "hi-IN", emotion_tag="<happy>"),
            "नमस्ते!",
        )
        # Code-mixed English containing Indic characters must not receive emotion tags
        self.assertEqual(
            sarvam_client.apply_english_emotion_tag("Grandpa said ಹೌದು.", "en-IN", emotion_tag="<happy>"),
            "Grandpa said ಹೌದು.",
        )

    def test_settings_reads_env_without_hardcoding(self):
        with tempfile.TemporaryDirectory() as td:
            env_path = Path(td) / "missing.env"
            with patch.dict(os.environ, {"PREMIUM_TTS_MODEL": MOCK_MODEL_SENTINEL}, clear=False):
                cfg = config.Settings.from_env(env_path)
            self.assertEqual(cfg.premium_tts_model, MOCK_MODEL_SENTINEL)

    def test_live_call_modules_do_not_use_premium_tts(self):
        for fname in ("room.py", "pipeline.py", "twilio_bridge.py"):
            src = (APP_DIR / "calls_translator" / fname).read_text(encoding="utf-8")
            self.assertNotIn("PremiumTTSClient", src, fname)
            self.assertNotIn("PREMIUM_TTS_MODEL", src, fname)


class TestPremiumTTSCircuitBreaker(unittest.TestCase):
    def test_access_error_disables_further_attempts(self):
        async def run():
            with tempfile.TemporaryDirectory() as td:
                cfg = _make_settings(td)
                calls = {"n": 0}

                def handler(request: httpx.Request) -> httpx.Response:
                    calls["n"] += 1
                    return httpx.Response(422, json={"error": "beta not enabled"})

                http = httpx.AsyncClient(transport=httpx.MockTransport(handler))
                client = sarvam_client.PremiumTTSClient(cfg, http_client=http)
                try:
                    self.assertIsNone(await client.synthesize_wav("Hello there.", "en-IN"))
                    self.assertTrue(client.disabled_reason)
                    self.assertFalse(client.is_available_for("en-IN"))
                    self.assertIsNone(await client.synthesize_wav("Hello again.", "en-IN"))
                    self.assertEqual(calls["n"], 1)
                finally:
                    await http.aclose()

        asyncio.run(run())


class TestPremiumTTSClientMocked(unittest.TestCase):
    def test_happy_path_single_and_chunked_plus_usage_sanitized(self):
        async def run():
            with tempfile.TemporaryDirectory() as td:
                cfg = _make_settings(td)
                seen_requests: list[dict] = []
                pcm_a = b"\x01\x00" * 400
                pcm_b = b"\x02\x00" * 400

                def handler(request: httpx.Request) -> httpx.Response:
                    self.assertEqual(str(request.url), sarvam_client.TTS_REST_URL)
                    self.assertEqual(request.headers.get("api-subscription-key"), "dummy_key")
                    body = json.loads(request.content.decode("utf-8"))
                    seen_requests.append(body)
                    seg = pcm_a if len(seen_requests) == 1 else pcm_b
                    return httpx.Response(200, json={"audios": [_make_wav_b64(seg, 16000)]})

                http = httpx.AsyncClient(transport=httpx.MockTransport(handler))
                client = sarvam_client.PremiumTTSClient(cfg, http_client=http)
                try:
                    # Single English request with <happy>
                    wav = await client.synthesize_wav("Warm call today.", "en-IN", note="recap:1", emotion_tag="<happy>")
                    self.assertIsNotNone(wav)
                    self.assertEqual(seen_requests[0]["model"], MOCK_MODEL_SENTINEL)
                    self.assertEqual(seen_requests[0]["speaker"], "aparna_en_companion")
                    self.assertEqual(seen_requests[0]["language_code"], "en-IN")
                    self.assertEqual(seen_requests[0]["speech_sample_rate"], 16000)
                    self.assertTrue(seen_requests[0]["text"].startswith("<happy> "))

                    # Multi-chunk Kannada request (>500 chars), never tagged
                    long_kn = " ".join(["ಇಂದು ಮನೆಯಲ್ಲಿ ಎಲ್ಲರೂ ಚೆನ್ನಾಗಿದ್ದಾರೆ, ಊಟ ಆಯಿತು."] * 16)
                    self.assertGreater(len(long_kn), 500)
                    seen_requests.clear()
                    wav_kn = await client.synthesize_wav(long_kn, "kn-IN", note="recap:2", emotion_tag="<happy>")
                    self.assertIsNotNone(wav_kn)
                    self.assertGreaterEqual(len(seen_requests), 2)
                    for req in seen_requests:
                        self.assertEqual(req["speaker"], "suchitra_kn_narration")
                        self.assertLessEqual(len(req["text"]), 500)
                        self.assertNotIn("<happy>", req["text"])
                    with wave.open(io.BytesIO(wav_kn), "rb") as wf:
                        self.assertEqual(wf.getframerate(), 16000)
                        self.assertEqual(wf.getnframes(), 800)

                    # Verify usage.jsonl records cost without ever writing the secret model id
                    raw_usage = cfg.usage_path.read_text(encoding="utf-8")
                    self.assertNotIn(MOCK_MODEL_SENTINEL, raw_usage)
                    self.assertIn(sarvam_client.PREMIUM_TTS_USAGE_MODEL, raw_usage)
                    summary = usage.summarize_usage(cfg.usage_path)
                    self.assertEqual(summary.total_calls, 1 + len(seen_requests))
                finally:
                    await http.aclose()

        asyncio.run(run())

    def test_fallback_on_missing_env_unsupported_lang_errors_and_timeout(self):
        async def run():
            with tempfile.TemporaryDirectory() as td:
                calls = 0

                def handler_error(request: httpx.Request) -> httpx.Response:
                    nonlocal calls
                    calls += 1
                    return httpx.Response(503, text=f"unavailable {MOCK_MODEL_SENTINEL}")

                def handler_timeout(request: httpx.Request) -> httpx.Response:
                    raise httpx.ReadTimeout("timed out")

                def handler_bad_json(request: httpx.Request) -> httpx.Response:
                    return httpx.Response(200, json={"audios": []})

                # Missing env -> 0 HTTP calls
                cfg_no_model = _make_settings(td, premium_model="")
                http_err = httpx.AsyncClient(transport=httpx.MockTransport(handler_error))
                c_no = sarvam_client.PremiumTTSClient(cfg_no_model, http_client=http_err)
                self.assertIsNone(await c_no.synthesize_wav("Hello", "en-IN"))
                self.assertEqual(calls, 0)

                # Unsupported language (bn-IN, ml-IN) -> 0 HTTP calls
                cfg = _make_settings(td)
                c_err = sarvam_client.PremiumTTSClient(cfg, http_client=http_err)
                self.assertIsNone(await c_err.synthesize_wav("হ্যালো", "bn-IN"))
                self.assertIsNone(await c_err.synthesize_wav("നമസ്കാരം", "ml-IN"))
                self.assertEqual(calls, 0)

                # HTTP 503 -> None, model id never logged
                with self.assertLogs("calls_translator.sarvam_client", level="WARNING") as cm:
                    self.assertIsNone(await c_err.synthesize_wav("Hello", "en-IN"))
                self.assertEqual(calls, 1)
                self.assertFalse(any(MOCK_MODEL_SENTINEL in line for line in cm.output))

                # Timeout -> None
                http_to = httpx.AsyncClient(transport=httpx.MockTransport(handler_timeout))
                c_to = sarvam_client.PremiumTTSClient(cfg, http_client=http_to)
                self.assertIsNone(await c_to.synthesize_wav("Hello", "en-IN"))

                # Empty audios -> None
                http_bad = httpx.AsyncClient(transport=httpx.MockTransport(handler_bad_json))
                c_bad = sarvam_client.PremiumTTSClient(cfg, http_client=http_bad)
                self.assertIsNone(await c_bad.synthesize_wav("Hello", "en-IN"))

                await http_err.aclose()
                await http_to.aclose()
                await http_bad.aclose()
                self.assertFalse(cfg.usage_path.exists())

        asyncio.run(run())

    def test_memory_autotalk_and_demo_use_premium_with_flash_fallback(self):
        async def run():
            with tempfile.TemporaryDirectory() as td:
                cfg = _make_settings(td)
                prem_pcm = b"\x05\x00" * 320
                flash_pcm = b"\x09\x00" * 320
                prem_wav = autotalk.wrap_pcm16_wav(prem_pcm, 16000)

                class FakePremium:
                    def __init__(self, should_succeed: bool):
                        self.should_succeed = should_succeed
                        self.calls = []

                    async def synthesize_wav(self, text, lang_code, *, note="", emotion_tag="", sample_rate=None):
                        self.calls.append((text, lang_code, emotion_tag))
                        return prem_wav if self.should_succeed else None

                    async def synthesize_pcm(self, text, lang_code, *, note="", emotion_tag="", sample_rate=None):
                        self.calls.append((text, lang_code, emotion_tag))
                        return (prem_pcm, 16000) if self.should_succeed else None

                    async def close(self):
                        pass

                class FakeFlashTTS:
                    called = 0

                    def __init__(self, *_a, **_kw):
                        pass

                    async def connect(self):
                        pass

                    async def stream_text(self, text, on_chunk, **_kw):
                        FakeFlashTTS.called += 1
                        await on_chunk(flash_pcm, 10.0)
                        return len(flash_pcm), 10.0

                    async def close(self):
                        pass

                # 1. MemoryService: English gets <happy>, Kannada gets no tag; fallback works.
                store_m = memory.MemoryStore(Path(td) / "mem")
                fp_ok = FakePremium(True)
                svc_m = memory.MemoryService(cfg, store_m, premium_tts=fp_ok)
                try:
                    w_en = await svc_m._synthesize_recap_wav("Lovely call.", "en-IN", "m1")
                    w_kn = await svc_m._synthesize_recap_wav("ಒಳ್ಳೆಯ ಕರೆ.", "kn-IN", "m2")
                    self.assertEqual(w_en, prem_wav)
                    self.assertEqual(w_kn, prem_wav)
                    self.assertEqual(fp_ok.calls[0][2], "<happy>")
                    self.assertEqual(fp_ok.calls[1][2], "")
                finally:
                    await svc_m.close()

                FakeFlashTTS.called = 0
                fp_fail = FakePremium(False)
                svc_m2 = memory.MemoryService(cfg, store_m, premium_tts=fp_fail)
                with patch.object(memory, "PersistentTTSStream", FakeFlashTTS):
                    try:
                        w_fb = await svc_m2._synthesize_recap_wav("Fallback.", "en-IN", "m3")
                    finally:
                        await svc_m2.close()
                self.assertEqual(w_fb, autotalk.wrap_pcm16_wav(flash_pcm, 16000))
                self.assertEqual(FakeFlashTTS.called, 1)

                # 2. AutoTalkService: premium happy path + flash fallback
                store_a = autotalk.AutoTalkStore(Path(td) / "at")
                svc_a = autotalk.AutoTalkService(cfg, store_a, None, premium_tts=fp_ok)  # type: ignore[arg-type]
                self.assertEqual(await svc_a._synthesize_wav("Hi", "hi-IN", note="a1"), prem_wav)
                FakeFlashTTS.called = 0
                svc_a2 = autotalk.AutoTalkService(cfg, store_a, None, premium_tts=fp_fail)  # type: ignore[arg-type]
                with patch.object(autotalk, "PersistentTTSStream", FakeFlashTTS):
                    fb_a = await svc_a2._synthesize_wav("Hi", "hi-IN", note="a2")
                self.assertEqual(fb_a, autotalk.wrap_pcm16_wav(flash_pcm, 16000))
                self.assertEqual(FakeFlashTTS.called, 1)

                # 3. Demo narration: uncached clip prefers premium, falls back to flash
                custom_script = (demo.DemoTurn("test_custom_clip_m10", "caller", "en-IN", "Demo narration line."),)
                clips = await demo.ensure_demo_clips(cfg, custom_script, premium_tts=fp_ok)
                self.assertEqual(clips["test_custom_clip_m10"], (prem_pcm, False))

                custom_script2 = (demo.DemoTurn("test_custom_clip_m10_fb", "callee", "kn-IN", "ನಮಸ್ಕಾರ."),)
                FakeFlashTTS.called = 0
                with patch.object(demo, "PersistentTTSStream", FakeFlashTTS):
                    clips2 = await demo.ensure_demo_clips(cfg, custom_script2, premium_tts=fp_fail)
                self.assertEqual(clips2["test_custom_clip_m10_fb"], (flash_pcm, False))
                self.assertEqual(FakeFlashTTS.called, 1)

        asyncio.run(run())


if __name__ == "__main__":
    unittest.main()
