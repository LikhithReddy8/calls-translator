"""Zero-credit unit tests for M21: short-final hold (mr->en 'Me.') + script-purity guard.

Run from workspace root:
    python3 -m unittest app/tests/test_m21_script_and_short_final.py -v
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

from calls_translator import config, glossary, pipeline  # noqa: E402
from calls_translator.sarvam_client import StreamingLLMTranslator  # noqa: E402


class TestShortFinalHold(unittest.TestCase):
    def test_holds_early_pronouns_and_short_unpunctuated_fragments(self):
        self.assertTrue(pipeline.is_likely_incomplete("Me."))
        self.assertTrue(pipeline.is_likely_incomplete("I."))
        self.assertTrue(pipeline.is_likely_incomplete("I ate"))
        self.assertTrue(pipeline.is_likely_incomplete("ಮಗು ಈಗ"))
        self.assertTrue(pipeline.is_likely_incomplete("Take two"))

    def test_does_not_delay_complete_short_replies(self):
        for complete in ("Yes.", "Yes", "No.", "Okay.", "ಹೌದು.", "ಹೌದು", "हाँ।", "అవును", "சரி", "I ate now."):
            self.assertFalse(pipeline.is_likely_incomplete(complete), f"Should not hold {complete!r}")


class TestScriptPurityGuard(unittest.TestCase):
    def test_detects_and_transliterates_devanagari_inside_gurmukhi(self):
        mixed = "ਕੀ ਤੁਸੀਂ ਲंच ਤੋਂ ਬਾਅਦ ਆਪਣੀ Dolo 650 ਲਈ ਸੀ?"
        foreign = glossary.find_foreign_indic_chars(mixed, "pa-IN")
        self.assertEqual(foreign, ["ं", "च"])
        fixed, notes = glossary.transliterate_foreign_indic(mixed, "pa-IN")
        self.assertEqual(fixed, "ਕੀ ਤੁਸੀਂ ਲਂਚ ਤੋਂ ਬਾਅਦ ਆਪਣੀ Dolo 650 ਲਈ ਸੀ?")
        self.assertEqual(glossary.find_foreign_indic_chars(fixed, "pa-IN"), [])
        self.assertIn("Dolo 650", fixed)
        self.assertTrue(any(n.startswith("script_translit:") for n in notes))

    def test_checks_all_target_indic_scripts_and_allows_ascii_and_danda(self):
        self.assertEqual(glossary.find_foreign_indic_chars("BP 140/90 ಇದೆ।", "kn-IN"), [])
        self.assertEqual(glossary.find_foreign_indic_chars("BP 140/90 ఉంది.", "te-IN"), [])
        self.assertEqual(glossary.find_foreign_indic_chars("Dolo 650 சாப்பிட்டேன்.", "ta-IN"), [])
        self.assertEqual(glossary.find_foreign_indic_chars("Dolo 650 കഴിച്ചു.", "ml-IN"), [])
        self.assertEqual(glossary.find_foreign_indic_chars("Dolo 650 খেয়েছি।", "bn-IN"), [])
        self.assertEqual(glossary.find_foreign_indic_chars("Dolo 650 લીધી.", "gu-IN"), [])
        self.assertEqual(glossary.find_foreign_indic_chars("Dolo 650 ଖାଇଲି।", "od-IN"), [])
        # Foreign Devanagari char flagged across scripts
        self.assertEqual(glossary.find_foreign_indic_chars("Dolo 650 च ಇದೆ", "kn-IN"), ["च"])
        self.assertEqual(glossary.find_foreign_indic_chars("Dolo 650 च ఉంది", "te-IN"), ["च"])

    def test_llm_retries_with_script_hint_and_transliterates_fallback(self):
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
                seen_script_hints = []

                # Case 1: retry fixes script cleanly
                async def fake_fix(text, s, t, *, on_clause, use_glossary=True, digit_hint=None, unit_hint=None, script_hint=None, note=""):
                    seen_script_hints.append(script_hint)
                    out = "ਕੀ ਤੁਸੀਂ ਲंच ਲਈ ਸੀ?" if script_hint is None else "ਕੀ ਤੁਸੀਂ ਲੰਚ ਲਈ ਸੀ?"
                    await on_clause(out, 10.0)
                    return out, 10.0, 12.0, []

                llm.stream_clauses = fake_fix
                try:
                    out, _ms, notes = await llm.translate("Did you have lunch?", "en-IN", "pa-IN", hedge_ms=500)
                    self.assertEqual(seen_script_hints, [None, "Gurmukhi"])
                    self.assertEqual(glossary.find_foreign_indic_chars(out, "pa-IN"), [])
                    self.assertIn("script_guard:fixed_retry", notes)

                    # Case 2: retry still leaks -> Brahmi offset transliteration cleans it
                    async def fake_still_mixed(text, s, t, *, on_clause, use_glossary=True, digit_hint=None, unit_hint=None, script_hint=None, note=""):
                        out2 = "ਕੀ ਤੁਸੀਂ ਲंच ਲਈ ਸੀ?"
                        await on_clause(out2, 10.0)
                        return out2, 10.0, 12.0, []

                    llm.stream_clauses = fake_still_mixed
                    out2, _ms2, notes2 = await llm.translate("Did you have lunch?", "en-IN", "pa-IN", hedge_ms=500)
                    self.assertEqual(out2, "ਕੀ ਤੁਸੀਂ ਲਂਚ ਲਈ ਸੀ?")
                    self.assertEqual(glossary.find_foreign_indic_chars(out2, "pa-IN"), [])
                    self.assertTrue(any(n.startswith("script_translit:") for n in notes2))
                finally:
                    await llm.close()

        asyncio.run(run())


if __name__ == "__main__":
    unittest.main()
