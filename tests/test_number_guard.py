"""Zero-credit unit tests for the M11 number guard and digit-hint retry.

Run from workspace root:
    python3 -m unittest app/tests/test_number_guard.py -v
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

from calls_translator import config, glossary  # noqa: E402
from calls_translator.sarvam_client import StreamingLLMTranslator  # noqa: E402


class TestNumberGuard(unittest.TestCase):
    def test_indic_digit_normalization_and_extraction(self):
        self.assertEqual(glossary.normalize_digits("BP ೧೪೦/೯೦ ಮತ್ತು Dolo ೬೫೦"), "BP 140/90 ಮತ್ತು Dolo 650")
        self.assertEqual(glossary.normalize_digits("४:३० PM, १२०"), "4:30 PM, 120")
        self.assertEqual(glossary.normalize_digits("బీపీ ౧౪౦/౯౦"), "బీపీ 140/90")
        self.assertEqual(glossary.extract_digits("CT900 BP 140 by 90 and Dolo 650"), ["140", "90", "650"])

    def test_exact_match_across_formats_and_scripts(self):
        res = glossary.check_number_preservation("BP is 140 by 90", "BP 140/90 ಆಗಿದೆ")
        self.assertTrue(res.ok)
        self.assertEqual(res.missing, [])
        self.assertEqual(res.extra, [])

        res_indic = glossary.check_number_preservation("Take Dolo 650 at 8:30", "Dolo ೬೫೦ ಅನ್ನು ೮:೩೦ ಕ್ಕೆ ತೆಗೆದುಕೊಳ್ಳಿ")
        self.assertTrue(res_indic.ok)

        res_no_num = glossary.check_number_preservation("Good morning, Amma.", "ಶುಭೋದಯ, ಅಮ್ಮ.")
        self.assertTrue(res_no_num.ok)

    def test_mismatch_detection_and_caption_suffix(self):
        cap, notes, chk = glossary.format_caption_with_number_guard(
            "BP 140 by 90 and take Dolo 650.",
            "BP 140/80 ಮತ್ತು Dolo ತೆಗೆದುಕೊಳ್ಳಿ.",
        )
        self.assertFalse(chk.ok)
        self.assertEqual(chk.missing, ["90", "650"])
        self.assertEqual(chk.extra, ["80"])
        self.assertTrue(cap.endswith(" [140, 90, 650]"))
        self.assertTrue(any("number_guard:missing=" in n for n in notes))

        cap_ok, notes_ok, chk_ok = glossary.format_caption_with_number_guard(
            "Take Dolo 650 at 4:30 PM.",
            "4:30 PM ಕ್ಕೆ Dolo 650 ತೆಗೆದುಕೊಳ್ಳಿ.",
        )
        self.assertTrue(chk_ok.ok)
        self.assertEqual(cap_ok, "4:30 PM ಕ್ಕೆ Dolo 650 ತೆಗೆದುಕೊಳ್ಳಿ.")
        self.assertEqual(notes_ok, [])

    def test_extra_hallucinated_digit_flagged(self):
        cap, notes, chk = glossary.format_caption_with_number_guard(
            "Take your tablet after lunch.",
            "ಊಟ ಆದ್ಮೇಲೆ 2 tablet ತೆಗೆದುಕೊಳ್ಳಿ.",
        )
        self.assertFalse(chk.ok)
        self.assertEqual(chk.extra, ["2"])
        self.assertEqual(cap, "ಊಟ ಆದ್ಮೇಲೆ 2 tablet ತೆಗೆದುಕೊಳ್ಳಿ.")
        self.assertIn("number_guard:extra=2", notes)

    def test_llm_number_guard_retries_with_digit_hint_and_fixes(self):
        async def run():
            class DummyFallback:
                async def translate(self, *_a, **_kw):
                    return "", 1.0, []

                async def close(self):
                    pass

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
                llm = StreamingLLMTranslator(cfg, DummyFallback())
                calls = []

                async def fake_stream(text, src_lang, tgt_lang, *, on_clause, use_glossary=True, digit_hint=None, unit_hint=None, note=""):
                    calls.append(digit_hint)
                    if digit_hint is None:
                        bad = "BP ತಪಾಸಣೆ ಮಾಡಿ."  # dropped 140 and 90
                        await on_clause(bad, 10.0)
                        return bad, 10.0, 12.0, []
                    fixed = "BP 140/90 ಆಗಿದೆ."
                    await on_clause(fixed, 15.0)
                    return fixed, 15.0, 18.0, []

                llm.stream_clauses = fake_stream
                try:
                    out, _ms, notes = await llm.translate("My BP is 140 by 90.", "en-IN", "kn-IN", hedge_ms=500)
                    self.assertEqual(calls, [None, ["140", "90"]])
                    self.assertEqual(out, "BP 140/90 ಆಗಿದೆ.")
                    self.assertIn("number_guard:fixed_retry", notes)
                finally:
                    await llm.close()

        asyncio.run(run())


if __name__ == "__main__":
    unittest.main()
