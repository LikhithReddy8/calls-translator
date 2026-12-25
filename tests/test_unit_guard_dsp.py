"""Zero-credit unit tests for M18 unit/magnitude guard and LiveNoiseFilter DSP.

Run from workspace root:
    python3 -m unittest app/tests/test_unit_guard_dsp.py -v
"""

from __future__ import annotations

from array import array
import asyncio
import math
from pathlib import Path
import sys
import tempfile
import time
import unittest

APP_DIR = Path(__file__).resolve().parent.parent
if str(APP_DIR) not in sys.path:
    sys.path.insert(0, str(APP_DIR))

from calls_translator import config, glossary, pipeline  # noqa: E402
from calls_translator.sarvam_client import StreamingLLMTranslator  # noqa: E402


def _tone(freq: float, amp: int = 6000, samples: int = 320, rate: int = 16000) -> bytes:
    return array("h", (int(amp * math.sin(2 * math.pi * freq * i / rate)) for i in range(samples))).tobytes()


class TestUnitAndMagnitudeGuard(unittest.TestCase):
    def test_extracts_multilingual_units_and_bp_pairs(self):
        d_te = glossary.extract_unit_doses("ఉదయం 5 ml సిరప్ తీసుకోండి.")
        self.assertEqual([(d.value, d.unit) for d in d_te], [(5.0, "ml")])

        d_kn = glossary.extract_unit_doses("BP 140 by 90, 2 ಮಾತ್ರೆ ಮತ್ತು 5 ಎಂಎಲ್")
        self.assertIn((140.0, "bp"), [(d.value, d.unit) for d in d_kn])
        self.assertIn((2.0, "tablet"), [(d.value, d.unit) for d in d_kn])
        self.assertIn((5.0, "ml"), [(d.value, d.unit) for d in d_kn])

        d_hi = glossary.extract_unit_doses("250 मिली और 1 गोली दिन में 2 बार")
        self.assertEqual({d.unit for d in d_hi}, {"ml", "tablet", "times_day"})

    def test_catches_5ml_to_5000_liters_and_unit_swaps_with_warning(self):
        cap, notes, _nchk, uchk = glossary.format_caption_with_guards(
            "ఉదయం 5 ml సిరప్ తీసుకోండి.",
            "Take 5000 liters of syrup in the morning.",
        )
        self.assertFalse(uchk.ok)
        self.assertIn("unit_changed:ml->l", uchk.reason)
        self.assertTrue(cap.endswith(" ⚠ [5 ml]"))
        self.assertTrue(any(n.startswith("unit_guard:") for n in notes))

        # mg -> g swap
        cap2, _n2, _nc2, uchk2 = glossary.format_caption_with_guards(
            "Take 500 mg tablet.",
            "Take 500 g tablet.",
        )
        self.assertFalse(uchk2.ok)
        self.assertIn("unit_changed:mg->g", uchk2.reason)
        self.assertIn("⚠ [500 mg]", cap2)

        # Same unit, x1000 magnitude jump
        _cap3, _n3, _nc3, uchk3 = glossary.format_caption_with_guards(
            "Give 5 ml syrup.",
            "Give 5000 ml syrup.",
        )
        self.assertFalse(uchk3.ok)
        self.assertIn("magnitude:5->5000", uchk3.reason)

        # BP swap
        cap4, _n4, _nc4, uchk4 = glossary.format_caption_with_guards(
            "BP is 140 by 90.",
            "BP is 140/80.",
        )
        self.assertFalse(uchk4.ok)
        self.assertIn("bp_changed", uchk4.reason)
        self.assertIn("⚠ [BP 140/90]", cap4)

    def test_exact_match_and_harmless_word_number_allowed(self):
        cap, notes, nchk, uchk = glossary.format_caption_with_guards(
            "Give 5 ml syrup and 500 mg Metformin.",
            "5 ml syrup మరియు 500 mg Metformin ఇవ్వండి.",
        )
        self.assertTrue(nchk.ok)
        self.assertTrue(uchk.ok)
        self.assertEqual(notes, [])
        self.assertNotIn("⚠", cap)

        # Absurd liquid magnitude caught even when source has no units
        uchk_abs = glossary.check_unit_dose_preservation("", "Take 5000 liters of syrup in the morning.")
        self.assertFalse(uchk_abs.ok)
        self.assertEqual(uchk_abs.reason, "absurd_liquid_magnitude")

    def test_llm_retries_once_with_unit_hint(self):
        async def run():
            class DummyFB:
                async def translate(self, *_a, **_kw):
                    return "", 1.0, []

                async def close(self):
                    pass

            with tempfile.TemporaryDirectory() as td:
                cfg = config.Settings(
                    sarvam_api_key="dummy", host="127.0.0.1", port=0,
                    vad_silence_ms=200, echo_hangover_ms=250, speculative_min_stable=2,
                    enable_speculative=True, enable_clause_tts=True,
                    translator_engine="llm_stream", utterance_merge_ms=600,
                    max_call_seconds=180, max_daily_calls=5, max_calls_per_ip_day=5,
                    demo_disabled=False, usage_path=Path(td) / "u.jsonl", cache_dir=Path(td),
                )
                llm = StreamingLLMTranslator(cfg, DummyFB())
                seen_hints = []

                async def fake_stream(text, s, t, *, on_clause, use_glossary=True, digit_hint=None, unit_hint=None, note=""):
                    seen_hints.append((digit_hint, unit_hint))
                    out = "Give 5000 liters of syrup." if unit_hint is None else "Give 5 ml syrup."
                    await on_clause(out, 10.0)
                    return out, 10.0, 12.0, []

                llm.stream_clauses = fake_stream
                try:
                    out, _ms, notes = await llm.translate("Give 5 ml syrup.", "en-IN", "hi-IN", hedge_ms=500)
                    self.assertEqual(seen_hints, [(None, None), (["5"], ["5 ml"])])
                    self.assertEqual(out, "Give 5 ml syrup.")
                    self.assertIn("unit_guard:fixed_retry", notes)
                finally:
                    await llm.close()

        asyncio.run(run())


class TestLiveNoiseFilter(unittest.TestCase):
    def test_cpu_under_1ms_and_attenuates_rumble_and_whistle(self):
        speech = _tone(450)
        whistle = _tone(2550)
        rumble = _tone(60)

        f = pipeline.LiveNoiseFilter(16000)
        t0 = time.perf_counter()
        for _ in range(500):
            f.process(speech)
        ms_per_frame = ((time.perf_counter() - t0) * 1000.0) / 500.0
        self.assertLess(ms_per_frame, 1.0)
        self.assertEqual(f.whistle_frames, 0)  # never falsely triggers on 450 Hz speech

        f_r = pipeline.LiveNoiseFilter(16000)
        for _ in range(10):
            out_r = f_r.process(rumble)
        self.assertLess(pipeline.frame_rms(out_r) / pipeline.frame_rms(rumble), 0.35)  # >9 dB HPF cut

        f_w = pipeline.LiveNoiseFilter(16000)
        for _ in range(10):
            out_w = f_w.process(whistle)
        self.assertGreater(f_w.whistle_frames, 0)
        self.assertLess(pipeline.frame_rms(out_w) / pipeline.frame_rms(whistle), 0.35)  # >9 dB notch cut


if __name__ == "__main__":
    unittest.main()
