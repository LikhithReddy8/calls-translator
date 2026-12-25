import io
import struct
import wave

import pytest

from calls_translator import room as room_mod
from calls_translator.config import Settings


def _room(clone=True):
    return room_mod.CallRoom("r", "en-IN", "kn-IN", Settings.from_env(), None,
                             caller_voice="male", callee_voice="female", clone_voice=clone)


def _frame(amp, n=320):
    return struct.pack(f"<{n}h", *([amp, -amp] * (n // 2)))


def test_sample_needs_six_seconds_of_clear_speech():
    r = _room()
    rate = r.settings.sample_rate
    loud, quiet = _frame(3000), _frame(50)
    frames_needed = int(6.0 * rate * 2 / len(loud))
    for _ in range(frames_needed * 2):
        assert r.collect_voice_sample("caller", quiet) is None  # silence never counts
    out = None
    for _ in range(frames_needed + 1):
        out = r.collect_voice_sample("caller", loud) or out
    assert out is not None and out[:4] == b"RIFF"
    with wave.open(io.BytesIO(out)) as w:
        assert w.getframerate() == rate and w.getnframes() / rate >= 6.0
    assert r.collect_voice_sample("caller", loud) is None  # only once per person


def test_off_by_default():
    r = _room(clone=False)
    for _ in range(2000):
        assert r.collect_voice_sample("caller", _frame(3000)) is None


@pytest.mark.asyncio
async def test_falls_back_to_gender_voice_when_cloning_fails(monkeypatch):
    class BoomClone:
        def __init__(self, *a, **k):
            pass

        async def connect(self):
            raise RuntimeError("beta access off")

    made = []

    class FakeTTS:
        def __init__(self, settings, lang, *, speaker=None, model=None):
            made.append(speaker)

        async def connect(self):
            pass

    monkeypatch.setattr(room_mod, "CloneTTSStream", BoomClone)
    monkeypatch.setattr(room_mod, "PersistentTTSStream", FakeTTS)
    r = _room()
    r.voice_refs["callee"] = b"RIFF...."
    await r.ensure_tts("en-IN", "callee")
    assert made == ["simran_en_conversation"] and "callee" in r.clone_failed


@pytest.mark.asyncio
async def test_voice_samples_deleted_when_call_ends():
    r = _room()
    r.voice_refs["caller"] = b"RIFF"
    r.voice_samples["callee"].extend(b"\x01\x02")
    await r.close()
    assert r.voice_refs == {} and not r.voice_samples["callee"]
