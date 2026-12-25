"""M65: Exhaustive prefix-collision audit over _UNIT_ALIASES across all 11 languages."""

from __future__ import annotations

from pathlib import Path
import sys
import unittest

APP_DIR = Path(__file__).resolve().parent.parent
if str(APP_DIR) not in sys.path:
    sys.path.insert(0, str(APP_DIR))

from calls_translator.glossary import _UNIT_ALIASES, extract_unit_doses  # noqa: E402


class TestUnitAliasPrefixOrder(unittest.TestCase):
    def test_longer_alias_always_wins_across_all_different_unit_prefix_pairs(self):
        pairs = [
            (canon, alias)
            for canon, aliases in _UNIT_ALIASES.items()
            for alias in aliases
        ]
        checked = 0
        for c1, a1 in pairs:
            for c2, a2 in pairs:
                if c1 == c2:
                    continue
                if len(a2) > len(a1) and a2.lower().startswith(a1.lower()):
                    checked += 1
                    doses = extract_unit_doses(f"50 {a2}")
                    self.assertTrue(doses, f"No dose extracted for {a2!r}")
                    self.assertEqual(
                        doses[0].unit,
                        c2,
                        f"Prefix trap: {a2!r} ({c2}) matched shorter {a1!r} ({c1}) -> {doses[0]}",
                    )
        self.assertGreaterEqual(checked, 8)

    def test_mg_and_ml_extracted_correctly_in_all_11_languages(self):
        samples = [
            ("500 mg", "mg", "5 ml", "ml"),
            ("500 ಮಿಲಿಗ್ರಾಂ", "mg", "5 ಎಂಎಲ್", "ml"),
            ("500 मिलीग्राम", "mg", "5 मिली", "ml"),
            ("500 మిల్లీగ్రాము", "mg", "5 మిల్లీలీటర్", "ml"),
            ("75 மில்லிகிராம்", "mg", "5 மில்லி", "ml"),
            ("500 മില്ലിഗ്രാം", "mg", "5 മില്ലി", "ml"),
            ("500 मिलीग्रॅम", "mg", "5 मिलीलिटर", "ml"),
            ("500 মিলিগ্রাম", "mg", "5 মিলি", "ml"),
            ("500 મિલીગ્રામ", "mg", "5 મિલી", "ml"),
            ("500 ਮਿਲੀਗ੍ਰਾਮ", "mg", "5 ਮਿਲੀ", "ml"),
            ("500 ମିଲିଗ୍ରାମ", "mg", "5 ମିଲି", "ml"),
        ]
        for mg_txt, mg_exp, ml_txt, ml_exp in samples:
            d_mg = extract_unit_doses(mg_txt)
            d_ml = extract_unit_doses(ml_txt)
            self.assertEqual(len(d_mg), 1, mg_txt)
            self.assertEqual(d_mg[0].unit, mg_exp, mg_txt)
            self.assertEqual(len(d_ml), 1, ml_txt)
            self.assertEqual(d_ml[0].unit, ml_exp, ml_txt)


if __name__ == "__main__":
    unittest.main()
