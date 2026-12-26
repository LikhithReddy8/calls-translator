"""Registry of all Sarvam-supported languages (+ auto-detect) and verified TTS speakers.

In sarvamai 0.1.50, `bulbul:v4-flash` ships persona speakers for 9 languages:
en, kn, hi, te, ta, bn, gu, mr, pa. For ml-IN and od-IN, we automatically fall back
to `bulbul:v3` so no call ever fails with a speaker/model 422 mismatch.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Dict, List


@dataclass(frozen=True)
class LanguageSpec:
    code: str
    name: str
    native_name: str
    tts_model: str
    chat_speaker: str
    recap_speaker: str
    stt_supported: bool = True
    translate_supported: bool = True


AUTO_CODE = "unknown"

LANGUAGES: Dict[str, LanguageSpec] = {
    "en-IN": LanguageSpec(
        "en-IN", "English", "English",
        "bulbul:v4-flash", "dev_en_conversational", "shubh_en_narration_gentle",
    ),
    "kn-IN": LanguageSpec(
        "kn-IN", "Kannada", "ಕನ್ನಡ",
        "bulbul:v4-flash", "chaitra_kn_conversation", "chaitra_kn_narration",
    ),
    "hi-IN": LanguageSpec(
        "hi-IN", "Hindi", "हिन्दी",
        "bulbul:v4-flash", "ritu_hi_conversation", "roopa_hi_narration",
    ),
    "te-IN": LanguageSpec(
        "te-IN", "Telugu", "తెలుగు",
        "bulbul:v4-flash", "kavitha_te_conversation", "kavitha_te_narration",
    ),
    "ta-IN": LanguageSpec(
        "ta-IN", "Tamil", "தமிழ்",
        "bulbul:v4-flash", "vijay_ta_narration", "gokul_ta_narration",
    ),
    "ml-IN": LanguageSpec(
        "ml-IN", "Malayalam", "മലയാളം",
        "bulbul:v3", "kavitha", "shubh",
    ),
    "mr-IN": LanguageSpec(
        "mr-IN", "Marathi", "मराठी",
        "bulbul:v4-flash", "nilesh_mr_conversation", "mrunal_mr_narration",
    ),
    "bn-IN": LanguageSpec(
        "bn-IN", "Bengali", "বাংলা",
        "bulbul:v4-flash", "roopa_bn_conversational", "arnab_bn_conversation",
    ),
    "gu-IN": LanguageSpec(
        "gu-IN", "Gujarati", "ગુજરાતી",
        "bulbul:v4-flash", "pooja_gu_conversational", "bhavik_gu_conversation",
    ),
    "pa-IN": LanguageSpec(
        "pa-IN", "Punjabi", "ਪੰਜਾਬੀ",
        "bulbul:v4-flash", "anand_pa_conversation", "harpreet_pa_narration",
    ),
    "od-IN": LanguageSpec(
        "od-IN", "Odia", "ଓଡ଼ିଆ",
        "bulbul:v3", "priya", "shubh",
    ),
}

# Normalize convenient short codes ("kn" -> "kn-IN", "auto" -> "unknown")
_ALIAS_MAP: Dict[str, str] = {
    "auto": AUTO_CODE,
    "detect": AUTO_CODE,
    "unknown": AUTO_CODE,
    **{code.split("-")[0].lower(): code for code in LANGUAGES},
    **{code.lower(): code for code in LANGUAGES},
}


def normalize_lang(code: str, *, allow_auto: bool = False) -> str:
    if code is None or code == "":
        return AUTO_CODE if allow_auto else "en-IN"
    if not isinstance(code, str):
        raise ValueError("Language code must be a string.")
    key = code.strip().lower()
    if key in _ALIAS_MAP:
        norm = _ALIAS_MAP[key]
        if norm == AUTO_CODE and not allow_auto:
            raise ValueError("Auto-detect is not valid as a target TTS/translate language.")
        return norm
    raise ValueError(f"Unsupported language code: {code!r}")


def get_language(code: str) -> LanguageSpec:
    norm = normalize_lang(code, allow_auto=False)
    return LANGUAGES[norm]


def uses_direct_stt_translate(src_lang: str, tgt_lang: str) -> bool:
    """True when we can skip /translate and let saaras:v4 emit English directly."""
    return tgt_lang == "en-IN" and src_lang != "en-IN"


def public_language_list() -> List[dict]:
    items = [
        {
            "code": AUTO_CODE,
            "name": "Auto-detect",
            "native_name": "Auto",
            "tts_model": "",
            "auto": True,
        }
    ]
    for spec in LANGUAGES.values():
        items.append(
            {
                "code": spec.code,
                "name": spec.name,
                "native_name": spec.native_name,
                "tts_model": spec.tts_model,
                "auto": False,
            }
        )
    return items


# Speaker voice by gender, so each person is heard in a voice that matches them.
# Every entry was checked by measuring pitch (F0) of a live sample on Dec 25:
# female voices 195-271 Hz, male voices 102-152 Hz. Tamil and Punjabi have no
# female flash persona, so they use bulbul:v3 female voices (same WS API).
VOICE_GENDERS = ("female", "male")
VOICES: Dict[str, Dict[str, tuple[str, str]]] = {
    "en-IN": {"female": ("bulbul:v4-flash", "simran_en_conversation"), "male": ("bulbul:v4-flash", "shubh_en_narration_gentle")},
    "kn-IN": {"female": ("bulbul:v4-flash", "chaitra_kn_conversation"), "male": ("bulbul:v4-flash", "chetan_kn_conversation")},
    "hi-IN": {"female": ("bulbul:v4-flash", "ritu_hi_conversation"), "male": ("bulbul:v4-flash", "rahul_hi_conversational")},
    "te-IN": {"female": ("bulbul:v4-flash", "kavitha_te_conversation"), "male": ("bulbul:v4-flash", "tarun_te_narration")},
    "ta-IN": {"female": ("bulbul:v3", "kavitha"), "male": ("bulbul:v4-flash", "vijay_ta_narration")},
    "bn-IN": {"female": ("bulbul:v4-flash", "roopa_bn_conversational"), "male": ("bulbul:v4-flash", "arnab_bn_conversation")},
    "gu-IN": {"female": ("bulbul:v4-flash", "pooja_gu_conversational"), "male": ("bulbul:v4-flash", "bhavik_gu_conversation")},
    "pa-IN": {"female": ("bulbul:v3", "priya"), "male": ("bulbul:v4-flash", "anand_pa_conversation")},
    "mr-IN": {"female": ("bulbul:v4-flash", "ishita_mr_conversational"), "male": ("bulbul:v4-flash", "nilesh_mr_conversation")},
    "ml-IN": {"female": ("bulbul:v3", "kavitha"), "male": ("bulbul:v3", "shubh")},
    "od-IN": {"female": ("bulbul:v3", "priya"), "male": ("bulbul:v3", "shubh")},
}


def normalize_gender(value: str | None) -> str | None:
    v = (value or "").strip().lower()
    return v if v in VOICE_GENDERS else None


def voice_for(lang_code: str, gender: str | None) -> tuple[str, str]:
    """(tts_model, speaker) for a listener language and the *speaker's* gender."""
    spec = get_language(lang_code)
    g = normalize_gender(gender)
    if g is None:
        return spec.tts_model, spec.chat_speaker
    return VOICES[spec.code][g]
