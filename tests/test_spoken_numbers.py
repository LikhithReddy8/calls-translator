from calls_translator.spoken_numbers import kannada_number_words as w, verbalize_numbers_for_tts as v


def test_basic_numbers():
    assert w(8) == "ಎಂಟು"
    assert w(19) == "ಹತ್ತೊಂಬತ್ತು"
    assert w(21) == "ಇಪ್ಪತ್ತೊಂದು"
    assert w(23) == "ಇಪ್ಪತ್ತಮೂರು"
    assert w(90) == "ತೊಂಬತ್ತು"
    assert w(500) == "ಐನೂರು"


def test_650_keeps_the_fifty():
    # Live bug: the voice read "650" as "ಆರ್ ನು", dropping the fifty.
    assert w(650) == "ಆರುನೂರ ಐವತ್ತು"


def test_tablet_names_stay_english():
    # "Dolo 650" is a product name: say it the way people do, "Dolo six fifty".
    assert v("ಊಟ ಆದ್ಮೇಲೆ Dolo 650 ತಗೊಂಡ್ರಾ?", "kn-IN") == "ಊಟ ಆದ್ಮೇಲೆ Dolo six fifty ತಗೊಂಡ್ರಾ?"
    assert v("Telma 40 ಟ್ಯಾಬ್ಲೆಟ್", "kn-IN") == "Telma forty ಟ್ಯಾಬ್ಲೆಟ್"
    assert v("Crocin 500 tablet", "kn-IN") == "Crocin five hundred tablet"


def test_doses_and_vitals_become_kannada():
    assert v("Metformin 500 mg", "kn-IN") == "Metformin ಐನೂರು mg"
    assert v("BP 140 by 90", "kn-IN") == "BP ನೂರ ನಲವತ್ತು by ತೊಂಬತ್ತು"


def test_thousands_and_lakhs():
    assert w(1500) == "ಒಂದು ಸಾವಿರದ ಐನೂರು"
    assert w(25000) == "ಇಪ್ಪತ್ತೈದು ಸಾವಿರ"
    assert w(125000) == "ಒಂದು ಲಕ್ಷದ ಇಪ್ಪತ್ತೈದು ಸಾವಿರ"


def test_phone_numbers_and_decimals():
    assert v("9876543210", "kn-IN").split()[:2] == ["ಒಂಬತ್ತು", "ಎಂಟು"]
    assert v("98.6", "kn-IN") == "ತೊಂಬತ್ತೆಂಟು ಪಾಯಿಂಟ್ ಆರು"


def test_other_languages_untouched():
    assert v("Dolo 650", "en-IN") == "Dolo 650"  # English voice already says it right
    assert v("Dolo 650", "hi-IN") == "Dolo 650"
