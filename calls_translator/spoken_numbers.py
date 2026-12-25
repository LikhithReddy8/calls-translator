"""Turn ASCII digits into spoken Kannada words before TTS.

Why: the live voice misreads some digit strings in Kannada text (live test:
"Dolo 650" was spoken as "ಡೋಲೋ ಆರ್ ನು", dropping the fifty). Captions keep
the digits; only the text sent to the voice is verbalized.
"""
from __future__ import annotations

import re

_UNITS = ["", "ಒಂದು", "ಎರಡು", "ಮೂರು", "ನಾಲ್ಕು", "ಐದು", "ಆರು", "ಏಳು", "ಎಂಟು", "ಒಂಬತ್ತು"]
_TEENS = ["ಹತ್ತು", "ಹನ್ನೊಂದು", "ಹನ್ನೆರಡು", "ಹದಿಮೂರು", "ಹದಿನಾಲ್ಕು", "ಹದಿನೈದು",
          "ಹದಿನಾರು", "ಹದಿನೇಳು", "ಹದಿನೆಂಟು", "ಹತ್ತೊಂಬತ್ತು"]
_TENS = ["", "", "ಇಪ್ಪತ್ತು", "ಮೂವತ್ತು", "ನಲವತ್ತು", "ಐವತ್ತು", "ಅರವತ್ತು", "ಎಪ್ಪತ್ತು", "ಎಂಬತ್ತು", "ತೊಂಬತ್ತು"]
_HUNDREDS = ["", "ನೂರು", "ಇನ್ನೂರು", "ಮುನ್ನೂರು", "ನಾನೂರು", "ಐನೂರು", "ಆರುನೂರು", "ಏಳುನೂರು", "ಎಂಟುನೂರು", "ಒಂಬೈನೂರು"]
_VOWEL_SIGN = {"ಒ": "ೊ", "ಎ": "ೆ", "ಐ": "ೈ", "ಆ": "ಾ", "ಏ": "ೇ"}
_DIGIT_WORD = ["ಸೊನ್ನೆ"] + _UNITS[1:]


def _stem(word: str) -> str:
    """'ಇಪ್ಪತ್ತು' -> 'ಇಪ್ಪತ್ತ' (drop the final u-sign so a unit can join)."""
    return word[:-1] if word.endswith("ು") else word


def _below_100(n: int) -> str:
    if n < 10:
        return _UNITS[n]
    if n < 20:
        return _TEENS[n - 10]
    tens, unit = divmod(n, 10)
    if unit == 0:
        return _TENS[tens]
    stem, uw = _stem(_TENS[tens]), _UNITS[unit]
    if uw[0] in _VOWEL_SIGN:  # ಇಪ್ಪತ್ತ + ಒಂದು -> ಇಪ್ಪತ್ತೊಂದು
        return stem + _VOWEL_SIGN[uw[0]] + uw[1:]
    return stem + uw          # ಇಪ್ಪತ್ತ + ಮೂರು -> ಇಪ್ಪತ್ತಮೂರು


def _below_1000(n: int) -> str:
    h, rest = divmod(n, 100)
    if h == 0:
        return _below_100(rest)
    if rest == 0:
        return _HUNDREDS[h]
    return f"{_stem(_HUNDREDS[h])} {_below_100(rest)}"  # ಆರುನೂರ ಐವತ್ತು


def kannada_number_words(n: int) -> str:
    """Integer 0..99,99,999 to Kannada words (Indian grouping)."""
    if n == 0:
        return "ಸೊನ್ನೆ"
    if n >= 10_000_000:
        raise ValueError("too large")
    parts = []
    lakh, n = divmod(n, 100_000)
    thousand, n = divmod(n, 1000)
    for count, word, joined in ((lakh, "ಲಕ್ಷ", "ಲಕ್ಷದ"), (thousand, "ಸಾವಿರ", "ಸಾವಿರದ")):
        if count:
            parts.append(f"{_below_100(count)} {joined if n or (word == 'ಲಕ್ಷ' and thousand) else word}")
    if n:
        parts.append(_below_1000(n))
    return " ".join(parts)


def _digits_one_by_one(s: str) -> str:
    return " ".join(_DIGIT_WORD[int(d)] for d in s)


_NUM_RX = re.compile(r"\d[\d,]*(?:\.\d+)?")


def _verbalize_match(m: "re.Match[str]") -> str:
    tok = m.group(0)
    whole, _, frac = tok.partition(".")
    raw = whole.replace(",", "")
    if not raw:
        return tok
    # Phone numbers, OTPs, IDs, and leading-zero codes: read digit by digit.
    if len(raw) > 7 or (len(raw) > 1 and raw.startswith("0")):
        words = _digits_one_by_one(raw)
    else:
        words = kannada_number_words(int(raw))
    if frac:
        words += " ಪಾಯಿಂಟ್ " + _digits_one_by_one(frac)
    return f" {words} "


_EN_ONES = ["zero", "one", "two", "three", "four", "five", "six", "seven", "eight", "nine",
            "ten", "eleven", "twelve", "thirteen", "fourteen", "fifteen", "sixteen",
            "seventeen", "eighteen", "nineteen"]
_EN_TENS = ["", "", "twenty", "thirty", "forty", "fifty", "sixty", "seventy", "eighty", "ninety"]


def _en_below_100(n: int) -> str:
    if n < 20:
        return _EN_ONES[n]
    t, u = divmod(n, 10)
    return _EN_TENS[t] + ("" if u == 0 else f" {_EN_ONES[u]}")


def english_brand_number(raw: str) -> str:
    """How Indians say a number in a brand name: 650 -> 'six fifty', 500 -> 'five hundred'."""
    n = int(raw)
    if len(raw) == 3 and not raw.startswith("0"):
        h, rest = divmod(n, 100)
        if rest == 0:
            return f"{_EN_ONES[h]} hundred"
        if rest < 10:
            return f"{_EN_ONES[h]} oh {_EN_ONES[rest]}"
        return f"{_EN_ONES[h]} {_en_below_100(rest)}"
    if n < 100 and not (len(raw) > 1 and raw.startswith("0")):
        return _en_below_100(n)
    return " ".join(_EN_ONES[int(d)] for d in raw)


# A number glued to a Latin-script name and NOT followed by a dose unit is part of
# the product name ("Dolo 650", "Crocin 500" alone) -> keep it English.
_UNIT_AFTER = r"(?:mg|ml|mcg|g|kg|l|iu|units?|times|ಎಂಜಿ|ಮಿ)\b"
_BRAND_NUM_RX = re.compile(r"\b([A-Za-z][A-Za-z\-]+)\s?(\d{1,4})\b(?!\s*(?:" + _UNIT_AFTER + r"|[.:/]\d))", re.I)
_NOT_BRAND = {"by", "at", "on", "in", "to", "of", "and", "or", "bp", "sugar", "is", "was", "am", "pm"}


def _brand_sub(m: "re.Match[str]") -> str:
    word, num = m.group(1), m.group(2)
    if word.lower() in _NOT_BRAND:
        return m.group(0)
    return f"{word} {english_brand_number(num)}"


def verbalize_numbers_for_tts(text: str, lang_code: str) -> str:
    """Replace digit runs with spoken words for languages we have tables for."""
    if lang_code != "kn-IN" or not text or not any(c.isdigit() for c in text):
        return text
    out = _BRAND_NUM_RX.sub(_brand_sub, text)
    out = _NUM_RX.sub(_verbalize_match, out)
    out = re.sub(r"[ \t]{2,}", " ", out)
    out = re.sub(r" ([?.!,।])", r"\1", out)
    return out.strip()
