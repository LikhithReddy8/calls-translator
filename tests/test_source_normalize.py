import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from calls_translator.glossary import normalize_source_kinship as norm  # noqa: E402


class SourceKinshipNormalizeTest(unittest.TestCase):
    def test_split_thatha_is_joined(self):
        self.assertEqual(norm("Tha tha, Amma said she will bring metformin", "en-IN"),
                         "Thatha, Amma said she will bring metformin")

    def test_variant_spelling_canonicalized(self):
        self.assertEqual(norm("thaatha is fine", "en-IN"), "Thatha is fine")

    def test_brand_tata_untouched(self):
        self.assertEqual(norm("Tata Motors called", "en-IN"), "Tata Motors called")

    def test_no_false_positive_inside_words(self):
        self.assertEqual(norm("The data is fine", "en-IN"), "The data is fine")

    def test_non_english_source_untouched(self):
        self.assertEqual(norm("ತಾತ ಹೇಗಿದ್ದೀರಾ", "kn-IN"), "ತಾತ ಹೇಗಿದ್ದೀರಾ")


if __name__ == "__main__":
    unittest.main()


class TestVocativeThirdPersonUntouched(unittest.TestCase):
    def test_real_third_person_baby_is_not_rewritten(self):
        from calls_translator import glossary
        out, notes = glossary.fix_stt_direct_kinship("ಮಗು ಅಳ್ತಿದೆ", "The baby is crying.", "kn-IN")
        self.assertEqual(out, "The baby is crying.")
        self.assertEqual(notes, [])
        out2, _ = glossary.fix_stt_direct_kinship("ಮಗು ಈಗ ತಿಂದೆ", "The baby ate now.", "kn-IN")
        self.assertEqual(out2, "Child, I ate now.")
