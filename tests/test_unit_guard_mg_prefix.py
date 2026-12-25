"""Regression (M64): Tamil/Kannada 'milligram' must not be read as 'milli(litre)'."""
import unittest

from calls_translator.glossary import check_unit_dose_preservation


class TestMgNotMl(unittest.TestCase):
    def test_tamil_mg_to_hindi_mg_is_ok(self):
        r = check_unit_dose_preservation("ஈகோஸ்ப்ரின் 75 மில்லிகிராம் சாப்பிட்டீங்களா?", "ईगोस्प्रिन 75 मिलीग्राम खा लिया?")
        self.assertTrue(r.ok, r.reason)

    def test_kannada_mg_to_english_mg_is_ok(self):
        r = check_unit_dose_preservation("ಮೆಟ್ಫಾರ್ಮಿನ್ 500 ಮಿಲಿಗ್ರಾಂ ತಗೊಂಡ್ರಾ?", "Did you take Metformin 500 mg?")
        self.assertTrue(r.ok, r.reason)

    def test_real_unit_change_still_flagged_in_neutral_script(self):
        r = check_unit_dose_preservation("5 மில்லி மருந்து", "5 लीटर दवा")
        self.assertFalse(r.ok)
        self.assertEqual(r.warning_suffix, " ⚠ [5 ml]")  # no Tamil script shown to a Hindi reader


if __name__ == "__main__":
    unittest.main()
