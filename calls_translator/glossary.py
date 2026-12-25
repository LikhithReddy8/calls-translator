"""Domain & kinship term protection middleware for mayura:v1 translation.

Reimplemented cleanly from pre-hackathon findings:
- en->Indic uses canonical native-script substitution (fixes truncations and stiffness
  with zero placeholder artifacts).
- Indic->en peels leading vocatives before translation (prevents vocative+subject
  merging) and guards remaining terms with opaque alphanumeric tokens (MX900, MX901).
"""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass, field
import re
from typing import Dict, List, Optional, Tuple

_INDIC_RANGE = r"\u0900-\u0DFF"

# Zero-digit Unicode code points for Indic scripts -> ASCII '0'..'9'.
_INDIC_DIGIT_ZEROS: Tuple[int, ...] = (
    0x0966,  # Devanagari (hi/mr)
    0x09E6,  # Bengali
    0x0A66,  # Gurmukhi (pa)
    0x0AE6,  # Gujarati
    0x0B66,  # Odia
    0x0BE6,  # Tamil
    0x0C66,  # Telugu
    0x0CE6,  # Kannada
    0x0D66,  # Malayalam
)
_INDIC_DIGIT_TRANS = str.maketrans(
    {zero + d: ord("0") + d for zero in _INDIC_DIGIT_ZEROS for d in range(10)}
)
_PLACEHOLDER_TOKEN_RX = re.compile(r"\b(?:CT|MX)9\d{2}\b", re.IGNORECASE)
_DIGIT_GROUP_RX = re.compile(r"\d+")


@dataclass(frozen=True)
class ProtectedTerm:
    key: str
    en_form: str
    en_variants: Tuple[str, ...]
    native_forms: Dict[str, str]
    native_variants: Dict[str, Tuple[str, ...]] = field(default_factory=dict)
    stiff_forms: Dict[str, Tuple[str, ...]] = field(default_factory=dict)
    truncated_forms: Dict[str, Tuple[str, ...]] = field(default_factory=dict)


DEFAULT_TERMS: Tuple[ProtectedTerm, ...] = (
    ProtectedTerm(
        key="grandfather_south",
        en_form="Thatha",
        en_variants=("thatha", "thaatha", "thaththa", "tata", "tha tha"),
        native_forms={"kn-IN": "ತಾತ", "te-IN": "తాత", "ta-IN": "தாத்தா"},
        native_variants={"kn-IN": ("ತಾತ", "ತಾತಾ", "ತಾತನವರೇ"), "te-IN": ("తాత", "తాతయ్య"), "ta-IN": ("தாத்தா",)},
        stiff_forms={"kn-IN": ("ತಾತನವರೇ", "ತಾತಯ್ಯನವರೇ")},
        truncated_forms={"kn-IN": ("ಥಾ",)},
    ),
    ProtectedTerm(
        key="grandmother_kn",
        en_form="Grandma",
        en_variants=(),
        native_forms={"kn-IN": "ಅಜ್ಜಿ"},
        native_variants={"kn-IN": ("ಅಜ್ಜಿ", "ಅಜ್ಜಿಯವರೇ", "ಅಜ್ಜಮ್ಮ")},
        stiff_forms={"kn-IN": ("ಅಜ್ಜಿಯವರೇ",)},
    ),
    ProtectedTerm(
        key="mother_south",
        en_form="Amma",
        en_variants=("amma", "ammi"),
        native_forms={"kn-IN": "ಅಮ್ಮ", "te-IN": "అమ్మ", "ta-IN": "அம்மா", "hi-IN": "अम्मा"},
        native_variants={"kn-IN": ("ಅಮ್ಮ", "ಅಮ್ಮನವರು"), "te-IN": ("అమ్మ",), "ta-IN": ("அம்மா",), "hi-IN": ("अम्मा",)},
        stiff_forms={"kn-IN": ("ಅಮ್ಮನವರು",)},
    ),
    ProtectedTerm(
        key="father_south",
        en_form="Appa",
        en_variants=("appa",),
        native_forms={"kn-IN": "ಅಪ್ಪ", "ta-IN": "அப்பா", "te-IN": "అప్ప"},
        native_variants={"kn-IN": ("ಅಪ್ಪ", "ಅಪ್ಪನವರು"), "ta-IN": ("அப்பா",), "te-IN": ("అప్ప",)},
        stiff_forms={"kn-IN": ("ಅಪ್ಪನವರು",)},
    ),
    ProtectedTerm(
        key="grandmother_hi",
        en_form="Dadi",
        en_variants=("dadi", "daadi"),
        native_forms={"hi-IN": "दादी"},
        native_variants={"hi-IN": ("दादी", "दादीजी")},
    ),
    ProtectedTerm(
        key="grandfather_hi",
        en_form="Dada",
        en_variants=("dada", "dadaji"),
        native_forms={"hi-IN": "दादा"},
        native_variants={"hi-IN": ("दादा", "दादाजी")},
    ),
    ProtectedTerm(
        key="maternal_grandmother_hi",
        en_form="Nani",
        en_variants=("nani", "naani"),
        native_forms={"hi-IN": "नानी"},
        native_variants={"hi-IN": ("नानी", "नानीजी")},
    ),
    ProtectedTerm(
        key="maternal_grandfather_hi",
        en_form="Nana",
        en_variants=("nana", "nanaji"),
        native_forms={"hi-IN": "नाना"},
        native_variants={"hi-IN": ("नाना", "नानाजी")},
    ),
    ProtectedTerm(
        key="grandmother_ta",
        en_form="Paati",
        en_variants=("paati", "pati"),
        native_forms={"ta-IN": "பாட்டி"},
        native_variants={"ta-IN": ("பாட்டி",)},
    ),
    ProtectedTerm(
        key="father_te",
        en_form="Nanna",
        en_variants=("nanna",),
        native_forms={"te-IN": "నాన్న"},
        native_variants={"te-IN": ("నాన్న", "నాన్నగారు")},
    ),
)

_EN_INDIRECT_RE = re.compile(
    r"\b(said|told(?:\s+me|\s+us)?)\s+(?:that\s+)?(she|he)\s+(will|'ll|would)\s+",
    re.IGNORECASE,
)

_KN_QUOTE_VERBS: Tuple[Tuple[str, str], ...] = (
    ("ತರ್ತೀನಿ", "ತರ್ತಾರೆ"),
    ("ಬರ್ತೀನಿ", "ಬರ್ತಾರೆ"),
    ("ಮಾಡ್ತೀನಿ", "ಮಾಡ್ತಾರೆ"),
    ("ಕೊಡ್ತೀನಿ", "ಕೊಡ್ತಾರೆ"),
    ("ಹೋಗ್ತೀನಿ", "ಹೋಗ್ತಾರೆ"),
    ("ಕಳಿಸ್ತೀನಿ", "ಕಳಿಸ್ತಾರೆ"),
    ("ತಗೊಳ್ತೀನಿ", "ತಗೊಳ್ತಾರೆ"),
)


def _ascii_rx(word: str) -> re.Pattern[str]:
    return re.compile(rf"(?<![A-Za-z]){re.escape(word)}(?![A-Za-z])", re.IGNORECASE)


def _indic_rx(word: str) -> re.Pattern[str]:
    return re.compile(rf"(?<![{_INDIC_RANGE}]){re.escape(word)}(?![{_INDIC_RANGE}])")


@dataclass
class PreparedTranslation:
    text: str
    tokens: Dict[str, str]
    matched: List[ProtectedTerm]
    vocative: Optional[str] = None
    vocative_punct: str = ","
    has_indirect_3p: bool = False


def _active_terms(src_lang: str, tgt_lang: str, custom_terms: Dict[str, str] | None = None) -> List[ProtectedTerm]:
    pair_langs = {src_lang, tgt_lang} - {"en-IN", "unknown"}
    items = [t for t in DEFAULT_TERMS if any(lang in t.native_forms for lang in pair_langs)]
    if custom_terms:
        for idx, (src_word, tgt_word) in enumerate(custom_terms.items()):
            items.append(
                ProtectedTerm(
                    key=f"custom_{idx}",
                    en_form=tgt_word,
                    en_variants=(src_word,) if src_word.isascii() else (),
                    native_forms={tgt_lang: tgt_word} if tgt_lang != "en-IN" else {},
                    native_variants={src_lang: (src_word,)} if not src_word.isascii() else {},
                )
            )
    return items


def prepare_for_translate(
    text: str,
    src_lang: str,
    tgt_lang: str,
    *,
    custom_terms: Dict[str, str] | None = None,
) -> PreparedTranslation:
    """Protect terms before calling mayura:v1."""
    terms = _active_terms(src_lang, tgt_lang, custom_terms)
    out = text
    tokens: Dict[str, str] = {}
    matched: List[ProtectedTerm] = []
    vocative: Optional[str] = None
    vocative_punct = ","
    counter = 0

    def target_form(term: ProtectedTerm) -> str:
        if tgt_lang == "en-IN":
            return term.en_form
        return term.native_forms.get(tgt_lang, term.en_form)

    def make_token(surface: str) -> str:
        nonlocal counter
        tok = f"CT{900 + counter}"
        counter += 1
        tokens[tok] = surface
        return tok

    # Step 1: For Indic->en, peel leading vocative outside MT to prevent subject merging.
    if tgt_lang == "en-IN":
        candidates: List[Tuple[str, bool, ProtectedTerm]] = []
        for term in terms:
            for nv in term.native_variants.get(src_lang, ()):
                candidates.append((nv, True, term))
            for ev in term.en_variants:
                candidates.append((ev, False, term))
        candidates.sort(key=lambda item: len(item[0]), reverse=True)
        for alias, is_indic, term in candidates:
            flags = re.DOTALL if is_indic else (re.IGNORECASE | re.DOTALL)
            m = re.match(rf"^\s*{re.escape(alias)}\s*([,!—–\-])\s+(.+)$", out, flags)
            if m:
                vocative = target_form(term)
                vocative_punct = m.group(1)
                out = m.group(2)
                matched.append(term)
                break

    # Step 2: Canonical substitution for en->Indic; opaque tokens for Indic->en.
    use_canonical = tgt_lang != "en-IN"
    for term in terms:
        desired = target_form(term)
        hit = False
        for nv in sorted(term.native_variants.get(src_lang, ()), key=len, reverse=True):
            rx = _indic_rx(nv)
            if rx.search(out):
                out = rx.sub(desired if use_canonical else make_token(desired), out)
                hit = True
        for ev in sorted(term.en_variants, key=len, reverse=True):
            rx = _ascii_rx(ev)
            if rx.search(out):
                out = rx.sub(desired if use_canonical else make_token(desired), out)
                hit = True
        if hit and term not in matched:
            matched.append(term)

    has_indirect = bool(src_lang == "en-IN" and _EN_INDIRECT_RE.search(text))
    return PreparedTranslation(
        text=out,
        tokens=tokens,
        matched=matched,
        vocative=vocative,
        vocative_punct=vocative_punct,
        has_indirect_3p=has_indirect,
    )


def finalize_translation(
    translated: str,
    prepared: PreparedTranslation,
    tgt_lang: str,
    *,
    rewrite_indirect_3p: bool = False,
) -> Tuple[str, List[str]]:
    """Restore protected tokens, repair known artifacts, and re-attach vocative."""
    out = translated
    notes: List[str] = []

    for tok, surface in prepared.tokens.items():
        digits = tok[2:]
        rx = re.compile(rf"(?<![A-Za-z0-9])CT[\s\-]?{digits}(?![0-9])", re.IGNORECASE)
        if rx.search(out):
            out = rx.sub(surface, out)
        else:
            notes.append(f"token_dropped:{tok}->{surface}")

    for term in prepared.matched:
        desired = term.en_form if tgt_lang == "en-IN" else term.native_forms.get(tgt_lang, term.en_form)
        for bad in term.stiff_forms.get(tgt_lang, ()):
            rx = _indic_rx(bad)
            if rx.search(out):
                out = rx.sub(desired, out)
                notes.append(f"softened:{bad}->{desired}")
        for trunc in term.truncated_forms.get(tgt_lang, ()):
            rx = _indic_rx(trunc)
            if rx.search(out):
                out = rx.sub(desired, out)
                notes.append(f"repaired:{trunc}->{desired}")

    if tgt_lang == "kn-IN" and prepared.has_indirect_3p and "ಅಂತ ಹೇಳಿ" in out:
        for v1, v3 in _KN_QUOTE_VERBS:
            if v1 in out:
                if rewrite_indirect_3p:
                    out = out.replace(v1, v3)
                    notes.append(f"quote_3p:{v1}->{v3}")
                else:
                    notes.append(f"direct_quote_style:{v1}")
                break

    if prepared.vocative:
        body = out.lstrip()
        first = re.match(r"^[A-Za-z']+", body)
        keep_caps = {t.en_form.lower() for t in DEFAULT_TERMS} | {"i", "i'm", "i'll", "i've", "i'd"}
        if first:
            fw = first.group(0)
            if len(fw) > 1 and fw[0].isupper() and fw[1:].islower() and fw.lower() not in keep_caps:
                body = body[0].lower() + body[1:]
        out = f"{prepared.vocative}{prepared.vocative_punct} {body}"
        notes.append(f"vocative:{prepared.vocative}")

    return out, notes


_DIRECT_LEADING_VOCATIVES: Dict[str, Tuple[str, ...]] = {
    "kn-IN": ("ಮುದುಮಗು", "ಮಗು", "ಮಗೂ", "ಕಂದಾ", "ಕಂದ", "ಮಗನೇ", "ಮಗಳೇ", "ಬೇಟಾ"),
    "hi-IN": ("बेटा", "बेटी", "बच्चा", "बच्चे", "मुन्ना"),
    "te-IN": ("బిడ్డా", "బిడ్డ", "చిన్నారి", "చిన్నా", "కన్నా"),
    "ta-IN": ("கண்ணா", "குழந்தாய்", "குழந்தை", "மகனே", "மகளே"),
}
_EN_MISREAD_VOCATIVE_RX = re.compile(
    r"^(?:the|a)\s+(?:baby|child)\s+(?P<rest>.+)$",
    re.IGNORECASE,
)
_EN_1P_LEAD_VERB_RX = re.compile(
    r"^(?:ate|took|had|drank|slept|came|went|called|checked|finished|just\s+\w+|already\s+\w+)\b",
    re.IGNORECASE,
)


def _starts_with_vocative(src_text: str, src_lang: str) -> bool:
    tokens = _DIRECT_LEADING_VOCATIVES.get(src_lang, ())
    if not tokens:
        return False
    stripped = (src_text or "").lstrip()
    for tok in sorted(tokens, key=len, reverse=True):
        if re.match(rf"^{re.escape(tok)}(?![{_INDIC_RANGE}])", stripped):
            return True
    return False


def fix_stt_direct_kinship(src_text: str, en_text: str, src_lang: str) -> Tuple[str, List[str]]:
    """Repair known direct STT translate kinship mistranslations.

    - Telugu: parent affectionately calling "నాన్న" (nanna) is sometimes translated
      by saaras:v4 as "Brother" -> rewrite to "Dear".
    - Leading vocatives (kn/hi/te/ta: ಮಗು, ಕಂದ, ಮಗನೇ, ಬೇಟಾ, बेटा, బిడ్డా, கண்ணா, etc.):
      when STT drops a leading affirmation and emits "The baby/The child ...", rewrite
      it to "Child, ..." so it reads as addressing the listener rather than a 3rd person.
    """
    notes: List[str] = []
    out = en_text
    if src_lang == "te-IN" and "నాన్న" in src_text and re.search(r"\bBrother\b", out, re.IGNORECASE):
        out = re.sub(r"\bBrother\b", "Dear", out, count=1, flags=re.IGNORECASE)
        notes.append("te_nanna:Brother->Dear")

    if _starts_with_vocative(src_text, src_lang):
        m = _EN_MISREAD_VOCATIVE_RX.match(out.strip())
        if m:
            rest = m.group("rest").strip()
            # Only a first-person continuation ("ate now", "I took...") means the speaker is
            # addressing the child; "The baby is crying" is a real third-person subject.
            if _EN_1P_LEAD_VERB_RX.match(rest) or re.match(r"^i\b", rest, re.IGNORECASE):
                if not re.match(r"^i\b", rest, re.IGNORECASE):
                    rest = f"I {rest}"
                out = f"Child, {rest}"
                lang_short = src_lang.split("-")[0]
                notes.append(f"{lang_short}_vocative:Child")
    return out, notes


def normalize_source_kinship(text: str, src_lang: str) -> str:
    """Canonicalize romanized kinship words in an English-side transcript for display + translation.

    STT often hears "Thatha" as "Tha tha" / "tata". Rewrites known en_variants to the term's en_form
    (e.g. "Tha tha, Amma said..." -> "Thatha, Amma said...") so captions read naturally and the
    translator sees one stable surface form. Only applies to English-script sources.
    """
    if not text or not src_lang.startswith("en"):
        return text
    ambiguous = {"tata"}  # real brand/name ("Tata Motors"); never rewrite for display
    out = text
    for term in DEFAULT_TERMS:
        for variant in sorted(term.en_variants, key=len, reverse=True):
            if variant.lower() == term.en_form.lower() or variant.lower() in ambiguous:
                continue
            out = _ascii_rx(variant).sub(term.en_form, out)
    return out


@dataclass(frozen=True)
class NumberCheckResult:
    ok: bool
    src_digits: List[str]
    tgt_digits: List[str]
    missing: List[str]
    extra: List[str]

    @property
    def caption_suffix(self) -> str:
        """Compact bracketed digit hint for captions when source digits are missing."""
        if not self.missing:
            return ""
        return f" [{', '.join(self.src_digits)}]"


def normalize_digits(text: str) -> str:
    """Convert Indic script digits (Devanagari/Kannada/Telugu/Tamil/etc.) to ASCII 0-9."""
    if not text:
        return ""
    return text.translate(_INDIC_DIGIT_TRANS)


def extract_digits(text: str) -> List[str]:
    """Extract ordered numeric digit groups from text, ignoring placeholder tokens like CT900."""
    norm = _PLACEHOLDER_TOKEN_RX.sub(" ", normalize_digits(text))
    return _DIGIT_GROUP_RX.findall(norm)


def check_number_preservation(src_text: str, tgt_text: str) -> NumberCheckResult:
    """Verify source and target contain the same multiset of numeric digit groups."""
    src_digits = extract_digits(src_text)
    tgt_digits = extract_digits(tgt_text)
    src_c = Counter(src_digits)
    tgt_c = Counter(tgt_digits)
    missing = list((src_c - tgt_c).elements())
    extra = list((tgt_c - src_c).elements())
    return NumberCheckResult(
        ok=(not missing and not extra),
        src_digits=src_digits,
        tgt_digits=tgt_digits,
        missing=missing,
        extra=extra,
    )


def format_caption_with_number_guard(src_text: str, tgt_text: str) -> Tuple[str, List[str], NumberCheckResult]:
    """Attach source digits to a caption if any source digits were dropped/altered."""
    check = check_number_preservation(src_text, tgt_text)
    notes: List[str] = []
    if check.ok:
        return tgt_text, notes, check
    if check.missing:
        notes.append(f"number_guard:missing={','.join(check.missing)}")
        return f"{tgt_text}{check.caption_suffix}", notes, check
    if check.extra:
        notes.append(f"number_guard:extra={','.join(check.extra)}")
    return tgt_text, notes, check


@dataclass(frozen=True)
class UnitDose:
    value: float
    raw_value: str
    unit: str        # canonical class: ml | l | mg | g | tablet | drop | times_day | bp
    raw_unit: str
    value2: Optional[float] = None
    raw_value2: str = ""

    def label(self) -> str:
        if self.unit == "bp" and self.raw_value2:
            return f"BP {self.raw_value}/{self.raw_value2}"
        return f"{self.raw_value} {self.raw_unit}".strip()

    def hint_label(self) -> str:
        """Script-neutral form for prompting: never hand the LLM a source-script unit word to copy."""
        if self.unit == "bp" and self.raw_value2:
            return f"BP {self.raw_value}/{self.raw_value2}"
        if self.raw_unit.isascii():
            return self.label()
        return f"{self.raw_value} {_UNIT_EN_NAMES.get(self.unit, self.unit)}"


@dataclass(frozen=True)
class UnitCheckResult:
    ok: bool
    src_doses: List[UnitDose]
    tgt_doses: List[UnitDose]
    reason: str = ""  # e.g. "unit_changed:ml->l", "magnitude:5->5000", "bp_changed"

    @property
    def warning_suffix(self) -> str:
        if self.ok or not self.src_doses:
            return ""
        # Script-neutral label: the listener may not read the source script.
        labels = ", ".join(d.hint_label() for d in self.src_doses)
        return f" ⚠ [{labels}]"


_UNIT_ALIASES: Dict[str, Tuple[str, ...]] = {
    "ml": (
        "milliliters", "millilitres", "milliliter", "millilitre", "ml",
        "ಎಂಎಲ್", "ಮಿಲಿಲೀಟರ್",
        "मिलीलीटर", "मिलीलिटर", "मिली",
        "ఎంఎల్", "మి.లీ", "మిల్లీలీటర్",
        "மி.லி", "மில்லிலிட்டர்", "மில்லி",
        "മില്ലിലിറ്റർ", "മില്ലി", "എംഎൽ",
        "মিলিলিটার", "মিলি", "এমএল",
        "મિલીલીટર", "મિલિલીટર", "મિલી", "એમએલ",
        "ਮਿਲੀਲੀਟਰ", "ਮਿਲੀ", "ਐਮਐਲ",
        "ମିଲିଲିଟର", "ମିଲି", "ଏମଏଲ",
    ),
    "l": (
        "liters", "litres", "liter", "litre",
        "ಲೀಟರ್", "लीटर", "लिटर", "లీటర్లు", "లీటర్", "லிட்டர்",
        "ലിറ്റർ", "লিটার", "લીટર", "લિટર", "ਲੀਟਰ", "ଲିଟର",
    ),
    "mg": (
        "milligrams", "milligram", "mg",
        "ಎಂಜಿ", "ಮಿಗ್ರಾಂ", "ಮಿಲಿಗ್ರಾಂ", "ಮಿಲ್ಲಿಗ್ರಾಂ",
        "मिलीग्राम", "मिलिग्राम", "मिलीग्रॅम", "मिलिग्रॅम", "एमजी",
        "ఎంజి", "మి.గ్రా", "మిల్లీగ్రాములు", "మిల్లీగ్రాము",
        "மிகி", "மில்லிகிராம்",
        "മില്ലിഗ്രാം", "എംജി",
        "মিলিগ্রাম", "এমজি",
        "મિલીગ્રામ", "મિલિગ્રામ", "એમજી",
        "ਮਿਲੀਗ੍ਰਾਮ", "ਐਮਜੀ",
        "ମିଲିଗ୍ରାମ", "ଏମଜି",
    ),
    "g": (
        "grams", "gram", "gm", "g",
        "ಗ್ರಾಂ", "ग्राम", "ग्रॅम", "గ్రాములు", "గ్రాము", "கிராம்",
        "ഗ്രാം", "গ্রাম", "ગ્રામ", "ਗ੍ਰਾਮ", "ଗ୍ରାମ",
    ),
    "tablet": ("tablets", "tablet", "tabs", "tab", "pills", "pill", "ಮಾತ್ರೆಗಳು", "ಮಾತ್ರೆ", "गोलियां", "गोलियाँ", "गोली", "टैबलेट", "మాత్రలు", "మాత్ర", "மாத்திரை"),
    "drop": ("drops", "drop", "ಹನಿಗಳು", "ಹನಿ", "बूंदें", "बूंद", "చుక్కలు", "చుక్క", "சொட்டு"),
    "times_day": ("times a day", "times/day", "times per day", "times", "time", "ಬಾರಿ", "ಸಲ", "बार", "సార్లు", "முறை"),
}

_UNIT_EN_NAMES: Dict[str, str] = {
    "ml": "ml", "l": "litres", "mg": "mg", "g": "g", "tablet": "tablet(s)", "drop": "drop(s)",
    "times_day": "times a day",
}
# English frequency words that carry a number ("twice a day" == "2 times a day").
_EN_FREQ_RX = re.compile(r"\b(once|twice|thrice)\b", re.IGNORECASE)
_EN_FREQ_VALUES = {"once": 1.0, "twice": 2.0, "thrice": 3.0}

_UNIT_CANON_MAP: Dict[str, str] = {
    alias.lower(): canon
    for canon, aliases in _UNIT_ALIASES.items()
    for alias in aliases
}
_ALL_UNIT_PATTERN = "|".join(
    re.escape(alias)
    for alias in sorted(_UNIT_CANON_MAP.keys(), key=len, reverse=True)
)
_UNIT_DOSE_RX = re.compile(
    rf"(?<![A-Za-z0-9])(\d+(?:\.\d+)?)\s*({_ALL_UNIT_PATTERN})(?![A-Za-z])",
    re.IGNORECASE,
)
_BP_PAIR_RX = re.compile(
    r"\b(?:bp|blood\s*pressure|ಬಿಪಿ|बीपी|బీపీ)\s*(?:is|was|:|=)?\s*(\d{2,3})\s*(?:/|by|बाय|ಬೈ)\s*(\d{2,3})\b",
    re.IGNORECASE,
)
_ABSURD_LIQUID_L_RX = re.compile(r"(?<![A-Za-z0-9])(\d{3,}(?:\.\d+)?)\s*(liters?|litres?)\b", re.IGNORECASE)
_WORD_NUMBER_MAP = {"one": 1.0, "two": 2.0, "three": 3.0, "half": 0.5}


def extract_unit_doses(text: str) -> List[UnitDose]:
    """Extract normalized (number, unit) dose pairs and BP x/y readings."""
    norm = _PLACEHOLDER_TOKEN_RX.sub(" ", normalize_digits(text or ""))
    doses: List[UnitDose] = []
    for m in _BP_PAIR_RX.finditer(norm):
        s1, s2 = m.group(1), m.group(2)
        doses.append(UnitDose(float(s1), s1, "bp", "BP", float(s2), s2))
    for m in _UNIT_DOSE_RX.finditer(norm):
        raw_val, raw_u = m.group(1), m.group(2)
        canon = _UNIT_CANON_MAP.get(raw_u.lower(), raw_u.lower())
        doses.append(UnitDose(float(raw_val), raw_val, canon, raw_u))
    for m in _EN_FREQ_RX.finditer(norm):
        v = _EN_FREQ_VALUES[m.group(1).lower()]
        doses.append(UnitDose(v, str(int(v)), "times_day", m.group(1)))
    return doses


def _is_magnitude_jump(v1: float, v2: float) -> bool:
    if v1 <= 0 or v2 <= 0:
        return v1 != v2
    ratio = max(v1 / v2, v2 / v1)
    return ratio >= 10.0


def check_unit_dose_preservation(src_text: str, tgt_text: str) -> UnitCheckResult:
    """Detect unit-class swaps (ml->litre, mg->g), x1000 magnitude jumps, or BP swaps."""
    src_doses = extract_unit_doses(src_text)
    tgt_doses = extract_unit_doses(tgt_text)

    if not src_doses:
        # Even without source units (e.g. noisy STT edge case), catch absurd >=100 L medicine doses.
        if _ABSURD_LIQUID_L_RX.search(normalize_digits(tgt_text or "")) and re.search(
            r"\b(syrup|medicine|dose|tablet|pill)\b", tgt_text or "", re.IGNORECASE
        ):
            return UnitCheckResult(False, src_doses, tgt_doses, reason="absurd_liquid_magnitude")
        return UnitCheckResult(True, src_doses, tgt_doses)

    # Check BP readings strictly
    src_bps = [d for d in src_doses if d.unit == "bp"]
    tgt_bps = [d for d in tgt_doses if d.unit == "bp"]
    for sb in src_bps:
        if not any(tb.value == sb.value and tb.value2 == sb.value2 for tb in tgt_bps):
            return UnitCheckResult(False, src_doses, tgt_doses, reason=f"bp_changed:{sb.label()}")

    src_units = [d for d in src_doses if d.unit != "bp"]
    tgt_units = [d for d in tgt_doses if d.unit != "bp"]

    # If source has a dose unit and target has none, only allow harmless word numbers (e.g. "one tablet")
    if src_units and not tgt_units:
        low_t = (tgt_text or "").lower()
        all_verbal = True
        for sd in src_units:
            if not any(w in low_t and val == sd.value for w, val in _WORD_NUMBER_MAP.items()):
                all_verbal = False
                break
        if all_verbal:
            return UnitCheckResult(True, src_doses, tgt_doses)
        return UnitCheckResult(False, src_doses, tgt_doses, reason=f"unit_dropped:{src_units[0].label()}")

    matched_tgt: set[int] = set()
    for sd in src_units:
        # Prefer exact (unit, value) match
        exact_idx = next(
            (i for i, td in enumerate(tgt_units) if i not in matched_tgt and td.unit == sd.unit and td.value == sd.value),
            None,
        )
        if exact_idx is not None:
            matched_tgt.add(exact_idx)
            continue
        # Same unit, magnitude jump (e.g. 5 ml -> 5000 ml)
        same_unit_idx = next(
            (i for i, td in enumerate(tgt_units) if i not in matched_tgt and td.unit == sd.unit),
            None,
        )
        if same_unit_idx is not None:
            td = tgt_units[same_unit_idx]
            if _is_magnitude_jump(sd.value, td.value):
                return UnitCheckResult(False, src_doses, tgt_doses, reason=f"magnitude:{sd.raw_value}->{td.raw_value}")
            return UnitCheckResult(False, src_doses, tgt_doses, reason=f"value_changed:{sd.raw_value}->{td.raw_value}")
        # Unit class changed (e.g. ml -> l, mg -> g)
        if tgt_units:
            td = next((t for i, t in enumerate(tgt_units) if i not in matched_tgt), tgt_units[0])
            return UnitCheckResult(False, src_doses, tgt_doses, reason=f"unit_changed:{sd.unit}->{td.unit}")
        return UnitCheckResult(False, src_doses, tgt_doses, reason=f"unit_missing:{sd.label()}")

    return UnitCheckResult(True, src_doses, tgt_doses)


def format_caption_with_guards(
    src_text: str,
    tgt_text: str,
) -> Tuple[str, List[str], NumberCheckResult, UnitCheckResult]:
    """Apply both unit/magnitude guard (⚠ [source unit]) and digit guard to a caption."""
    num_chk = check_number_preservation(src_text, tgt_text)
    unit_chk = check_unit_dose_preservation(src_text, tgt_text)
    notes: List[str] = []
    if not unit_chk.ok:
        notes.append(f"unit_guard:{unit_chk.reason}")
        return f"{tgt_text}{unit_chk.warning_suffix}", notes, num_chk, unit_chk
    if num_chk.missing:
        notes.append(f"number_guard:missing={','.join(num_chk.missing)}")
        return f"{tgt_text}{num_chk.caption_suffix}", notes, num_chk, unit_chk
    if num_chk.extra:
        notes.append(f"number_guard:extra={','.join(num_chk.extra)}")
    return tgt_text, notes, num_chk, unit_chk


# Target Unicode script blocks for Indic script-purity checks (ASCII/digits/danda always allowed).
_TARGET_SCRIPT_BLOCKS: Dict[str, Tuple[int, int, str]] = {
    "hi-IN": (0x0900, 0x097F, "Devanagari"),
    "mr-IN": (0x0900, 0x097F, "Devanagari"),
    "bn-IN": (0x0980, 0x09FF, "Bengali"),
    "pa-IN": (0x0A00, 0x0A7F, "Gurmukhi"),
    "gu-IN": (0x0A80, 0x0AFF, "Gujarati"),
    "od-IN": (0x0B00, 0x0B7F, "Odia"),
    "ta-IN": (0x0B80, 0x0BFF, "Tamil"),
    "te-IN": (0x0C00, 0x0C7F, "Telugu"),
    "kn-IN": (0x0C80, 0x0CFF, "Kannada"),
    "ml-IN": (0x0D00, 0x0D7F, "Malayalam"),
}
_SHARED_INDIC_PUNCT = frozenset({0x0964, 0x0965})  # । and ॥


def _script_base_for(cp: int) -> Optional[int]:
    if 0x0900 <= cp <= 0x0D7F and cp not in _SHARED_INDIC_PUNCT:
        return (cp // 0x80) * 0x80
    return None


_DEVANAGARI_RARE_TRANS = str.maketrans({"ऩ": "न", "ऱ": "र", "ऴ": "ळ"})


def normalize_devanagari_rare(text: str, tgt_lang: str) -> str:
    """Map Tamil/Dravidian-only Devanagari transliteration letters to everyday hi/mr chars."""
    if not text or tgt_lang not in ("hi-IN", "mr-IN"):
        return text
    return text.translate(_DEVANAGARI_RARE_TRANS)


def find_foreign_indic_chars(text: str, tgt_lang: str) -> List[str]:
    """Return unique Indic-script chars outside `tgt_lang`'s own Unicode block."""
    if tgt_lang == "en-IN" and text:
        # English output should contain no Indian-script letters at all.
        lo, hi = 1, 0
    else:
        block = _TARGET_SCRIPT_BLOCKS.get(tgt_lang)
        if block is None or not text:
            return []
        lo, hi, _name = block
    seen: List[str] = []
    for ch in text:
        cp = ord(ch)
        if 0x0900 <= cp <= 0x0D7F and cp not in _SHARED_INDIC_PUNCT and not (lo <= cp <= hi):
            if ch not in seen:
                seen.append(ch)
    return seen


def target_script_name(tgt_lang: str) -> str:
    if tgt_lang == "en-IN":
        return "Latin (English letters)"
    block = _TARGET_SCRIPT_BLOCKS.get(tgt_lang)
    return block[2] if block else ""


def transliterate_foreign_indic(text: str, tgt_lang: str) -> Tuple[str, List[str]]:
    """Map stray foreign Indic chars (e.g. Devanagari inside Gurmukhi) via Brahmi offset."""
    block = _TARGET_SCRIPT_BLOCKS.get(tgt_lang)
    if block is None or not text:
        return text, []
    lo, hi, _name = block
    import unicodedata

    out_chars: List[str] = []
    mapped: List[str] = []
    for ch in text:
        cp = ord(ch)
        if 0x0900 <= cp <= 0x0D7F and cp not in _SHARED_INDIC_PUNCT and not (lo <= cp <= hi):
            src_base = _script_base_for(cp)
            if src_base is not None:
                offset = cp - src_base
                cand_cp = lo + offset
                if lo <= cand_cp <= hi:
                    cand = chr(cand_cp)
                    if unicodedata.category(cand) != "Cn":
                        out_chars.append(cand)
                        mapped.append(f"{ch}->{cand}")
                        continue
        out_chars.append(ch)
    notes = [f"script_translit:{','.join(mapped)}"] if mapped else []
    return "".join(out_chars), notes
