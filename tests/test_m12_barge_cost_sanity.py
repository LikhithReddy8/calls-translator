"""Zero-credit unit tests for M12: sanity boundary fix, barge-in, and cost/min meter.

Run from workspace root:
    python3 -m unittest app/tests/test_m12_barge_cost_sanity.py -v
"""

from __future__ import annotations

import asyncio
from pathlib import Path
import sys
import tempfile
import unittest

APP_DIR = Path(__file__).resolve().parent.parent
if str(APP_DIR) not in sys.path:
    sys.path.insert(0, str(APP_DIR))

from calls_translator import config, pipeline, room, usage  # noqa: E402
from calls_translator.sarvam_client import check_translation_sanity  # noqa: E402


class _FakeWS:
    def __init__(self) -> None:
        self.closed = False
        self.messages: list[dict] = []

    async def send_json(self, payload: dict) -> None:
        self.messages.append(payload)

    async def send_bytes(self, _data: bytes) -> None:
        pass


class TestSanityWordBoundaries(unittest.TestCase):
    def test_heres_does_not_false_match_theres(self):
        self.assertIsNone(check_translation_sanity("నాన్న, ఇప్పుడే తిన్నాను, భయం లేదు.", "Nanna, I just ate, there's no fear.", "en-IN"))
        self.assertIsNotNone(check_translation_sanity("hello world", "Here's your translation!", "en-IN"))
        self.assertIsNotNone(check_translation_sanity("hello world", "Here is the joke.", "en-IN"))
        self.assertIsNotNone(check_translation_sanity("hello world", "Sure, I can help.", "en-IN"))


class TestBargeIn(unittest.TestCase):
    def test_echo_gate_clear_playback_preserves_mute(self):
        gate = pipeline.EchoGate(hangover_ms=250)
        gate.trigger_playback(2.0, now=10.0)
        self.assertTrue(gate.is_gated(now=10.5))
        gate.clear_playback_gate()
        self.assertFalse(gate.is_gated(now=10.5))

        gate.muted = True
        gate.trigger_playback(2.0, now=10.0)
        gate.clear_playback_gate()
        self.assertTrue(gate.is_gated(now=10.5))  # still muted!

    def test_barge_in_guard_rules(self):
        guard = pipeline.BargeInGuard(grace_ms=300, min_speech_ms=400, min_partial_words=2)
        guard.on_tts_start(now=10.0)

        # Raw speech_start alone NEVER interrupts peer TTS
        self.assertFalse(guard.on_speech_start(now=10.05))
        # Within first 300ms grace -> blocked even for 3-word partial or long speech
        self.assertFalse(guard.should_barge_in_on_partial("wait one second", now=10.25))
        self.assertFalse(guard.should_barge_in_on_audio(now=10.29))

        # Past 300ms grace: empty or 1-word partial (cough/echo) does NOT interrupt
        self.assertFalse(guard.should_barge_in_on_partial("...", now=10.4))
        self.assertFalse(guard.should_barge_in_on_partial("uh", now=10.4))
        self.assertFalse(guard.should_barge_in_on_audio(now=10.4))  # only 350ms since speech_start (10.05)

        # >=2 meaningful words (including Indic script) past grace -> triggers!
        self.assertTrue(guard.should_barge_in_on_partial("wait please", now=10.4))
        self.assertTrue(guard.should_barge_in_on_partial("ಹೌದು ಮಗೂ", now=10.4))

        # Sustained speech >=400ms past grace -> triggers on audio even without partial
        self.assertTrue(guard.should_barge_in_on_audio(now=10.46))

        # Speech end resets speech timer
        guard.on_speech_end()
        self.assertFalse(guard.should_barge_in_on_audio(now=10.8))
        guard.on_tts_end()
        self.assertFalse(guard.should_barge_in_on_partial("wait please", now=11.0))

    def test_room_barge_in_cancels_peer_tts_and_sends_cancel_audio(self):
        async def run():
            with tempfile.TemporaryDirectory() as td:
                cfg = config.Settings(
                    sarvam_api_key="dummy",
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
                    max_daily_calls=5,
                    max_calls_per_ip_day=5,
                    demo_disabled=False,
                    usage_path=Path(td) / "u.jsonl",
                    cache_dir=Path(td),
                )
                r = room.CallRoom("r_barge", "en-IN", "kn-IN", cfg, None)  # type: ignore[arg-type]
                caller_ws = _FakeWS()
                callee_ws = _FakeWS()
                r.sockets["caller"] = caller_ws  # type: ignore[assignment]
                r.sockets["callee"] = callee_ws  # type: ignore[assignment]

                # No active TTS -> no-op
                self.assertFalse(await r.barge_in("callee"))
                self.assertEqual(r.barge_in_count, 0)

                started = asyncio.Event()
                cancelled = asyncio.Event()

                async def long_peer_tts():
                    started.set()
                    try:
                        await asyncio.sleep(10.0)
                    except asyncio.CancelledError:
                        cancelled.set()
                        raise

                t = asyncio.create_task(long_peer_tts())
                await started.wait()
                r.active_tts_tasks["callee"] = t
                r.barge_in_guards["callee"].on_tts_start(now=10.0)
                r.echo_gates["callee"].trigger_playback(5.0)

                # Inside 300ms grace -> blocked!
                self.assertFalse(await r.barge_in("callee", now=10.15))
                self.assertEqual(r.barge_in_count, 0)
                self.assertFalse(cancelled.is_set())

                # Past 300ms grace -> cancels peer TTS and sends cancel_audio
                self.assertTrue(await r.barge_in("callee", now=10.35))
                try:
                    await t
                except asyncio.CancelledError:
                    pass
                self.assertTrue(cancelled.is_set())
                self.assertEqual(r.barge_in_count, 1)
                self.assertFalse(r.echo_gates["callee"].is_gated())
                self.assertTrue(any(m.get("type") == "cancel_audio" and m.get("reason") == "barge_in" for m in callee_ws.messages))
                self.assertTrue(any(m.get("type") == "barge_in" and m.get("by") == "callee" for m in caller_ws.messages))
                self.assertEqual(r.resolved_info()["barge_in_count"], 1)

        asyncio.run(run())


class TestCostPerMinute(unittest.TestCase):
    def test_summarize_cost_per_minute_two_leg_room(self):
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "usage.jsonl"
            # One 60s two-way call (60s caller STT + 60s callee STT = 120s leg-audio = 1.0 two-way min)
            usage.record_usage("stt", "saaras:v4", audio_sec=60.0, note="room:rm1:caller", path=p)
            usage.record_usage("stt", "saaras:v4", audio_sec=60.0, note="room:rm1:callee", path=p)
            usage.record_usage("tts", "bulbul:v4-flash", chars=500, note="room:rm1:caller", path=p)
            usage.record_usage("llm", "sarvam-105b-conversations", input_tokens=1000, output_tokens=500, note="room:rm1:caller", path=p)
            # Non-room call must not pollute call-minute economics
            usage.record_usage("tts", "bulbul:v4-flash", chars=2000, note="memory:m1:recap", path=p)

            res = usage.summarize_cost_per_minute(p)
            self.assertEqual(res["rooms_analyzed"], 1)
            self.assertAlmostEqual(res["total_stt_leg_min"], 2.0, places=2)
            self.assertAlmostEqual(res["est_twoway_call_min"], 1.0, places=2)
            self.assertEqual(res["full_calls_ge_30s"], 1)
            # 0.50 + 0.50 + 1.00 + 0.0225 = 2.0225 INR for 1 two-way call-min
            self.assertAlmostEqual(res["inr_per_twoway_call_min"], 2.02, places=2)
            self.assertAlmostEqual(res["full_calls_inr_per_min"], 2.02, places=2)


if __name__ == "__main__":
    unittest.main()
