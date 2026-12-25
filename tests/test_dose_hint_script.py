"""N08 bug: '2 बार' leaked into English because the dose hint copied the source-script unit word."""
from calls_translator.glossary import (
    check_unit_dose_preservation, extract_unit_doses, find_foreign_indic_chars, target_script_name,
)

SRC = "डॉक्टर ने 200 mg की गोली दिन में 2 बार लेने को कहा है।"


def test_twice_a_day_counts_as_two_times():
    assert check_unit_dose_preservation(SRC, "The doctor said to take the 200 mg tablet twice a day.").ok


def test_hint_never_hands_the_model_a_source_script_word():
    labels = [d.hint_label() for d in extract_unit_doses(SRC)]
    assert labels == ["200 mg", "2 times a day"]
    assert all(label.isascii() for label in labels)


def test_indian_script_inside_english_output_is_caught():
    assert find_foreign_indic_chars("take the pill 2 बार a day", "en-IN")
    assert not find_foreign_indic_chars("take the pill 2 times a day", "en-IN")
    assert target_script_name("en-IN").startswith("Latin")


def test_kannada_output_still_allows_kannada():
    assert not find_foreign_indic_chars("ದಿನಕ್ಕೆ 2 ಬಾರಿ", "kn-IN")
    assert find_foreign_indic_chars("ದಿನಕ್ಕೆ 2 बार", "kn-IN")
