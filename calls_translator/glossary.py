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
