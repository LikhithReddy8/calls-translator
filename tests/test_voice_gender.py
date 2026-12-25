import pytest

from calls_translator.languages import LANGUAGES, VOICES, voice_for


def test_every_language_has_both_voices():
    assert set(VOICES) == set(LANGUAGES)
    for lang, v in VOICES.items():
        assert set(v) == {"female", "male"}, lang
        assert v["female"] != v["male"], lang


def test_grandma_speaking_kannada_is_heard_as_a_woman_in_english():
    # Before: English always used one voice regardless of who spoke.
    assert voice_for("en-IN", "female")[1] == "simran_en_conversation"
    assert voice_for("en-IN", "male")[1] == "shubh_en_narration_gentle"


def test_tamil_mother_in_law_gets_a_female_voice():
    model, speaker = voice_for("ta-IN", "female")
    assert model == "bulbul:v3" and speaker == "kavitha"


def test_unknown_gender_keeps_old_default():
    spec = LANGUAGES["kn-IN"]
    assert voice_for("kn-IN", None) == (spec.tts_model, spec.chat_speaker)
    assert voice_for("kn-IN", "robot") == (spec.tts_model, spec.chat_speaker)


@pytest.mark.asyncio
async def test_room_uses_speaker_gender_for_peer_voice(monkeypatch):
    from calls_translator import room as room_mod
    from calls_translator.config import Settings

    made = []

    class FakeTTS:
        def __init__(self, settings, lang, *, speaker=None, model=None):
            made.append((lang, model, speaker))

        async def connect(self):
            pass

    monkeypatch.setattr(room_mod, "PersistentTTSStream", FakeTTS)
    r = room_mod.CallRoom("r1", "en-IN", "kn-IN", Settings.from_env(), None,
                          caller_voice="male", callee_voice="female")
    a = await r.ensure_tts("en-IN", "callee")   # grandma speaks -> caller hears English
    b = await r.ensure_tts("kn-IN", "caller")   # grandson speaks -> grandma hears Kannada
    assert made == [("en-IN", "bulbul:v4-flash", "simran_en_conversation"),
                    ("kn-IN", "bulbul:v4-flash", "chetan_kn_conversation")]
    assert await r.ensure_tts("en-IN", "callee") is a and a is not b


def test_indic_pairs_route_to_token_factory_gemma(monkeypatch):
    from pathlib import Path
    from calls_translator import model_router
    from calls_translator.sarvam_client import llm_route, FAST_LLM_MODEL
    # Built-in defaults (no measured table).
    monkeypatch.setattr(model_router, "_ROUTER", model_router.ModelRouter(table_path=Path("/nonexistent")))
    assert llm_route("hi-IN", "ta-IN")[0] == "gemma4"
    assert llm_route("kn-IN", "te-IN")[1].endswith("/v2/chat/completions")
    assert llm_route("en-IN", "kn-IN")[0] == FAST_LLM_MODEL
    assert llm_route("kn-IN", "en-IN")[0] == FAST_LLM_MODEL
    assert llm_route("unknown", "hi-IN")[0] == FAST_LLM_MODEL
