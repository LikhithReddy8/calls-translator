import io
import logging
import struct
import wave

import pytest

from calls_translator import room as room_mod
from calls_translator import server as server_mod
from calls_translator.config import Settings


def _room(clone=True, consent=("caller", "callee")):
    r = room_mod.CallRoom("r", "en-IN", "kn-IN", Settings.from_env(), None,
                          caller_voice="male", callee_voice="female", clone_voice=clone)
    if clone:
        r.voice_consent.update(consent)
    return r


def _frame(amp, n=320):
    return struct.pack(f"<{n}h", *([amp, -amp] * (n // 2)))


def test_sample_needs_four_seconds_of_clear_speech():
    r = _room()
    rate = r.settings.sample_rate
    loud, quiet = _frame(3000), _frame(50)
    frames_needed = int(4.0 * rate * 2 / len(loud))
    for _ in range(frames_needed * 2):
        assert r.collect_voice_sample("caller", quiet) is None  # silence never counts
    out = None
    for _ in range(frames_needed + 1):
        out = r.collect_voice_sample("caller", loud) or out
    assert out is not None and out[:4] == b"RIFF"
    with wave.open(io.BytesIO(out)) as w:
        assert w.getframerate() == rate and w.getnframes() / rate >= 4.0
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


def test_no_clone_until_that_person_says_yes():
    r = _room(consent=("caller",))
    for _ in range(2000):
        assert r.collect_voice_sample("callee", _frame(3000)) is None  # offered, but callee never agreed
    assert any(r.collect_voice_sample("caller", _frame(3000)) for _ in range(2000))


@pytest.mark.asyncio
async def test_consent_and_withdrawal(monkeypatch):
    r = _room(consent=())
    sent = []

    async def fake_broadcast(msg):
        sent.append(msg)

    monkeypatch.setattr(r, "broadcast_json", fake_broadcast)
    await r.set_own_voice("callee", True)
    assert "callee" in r.voice_consent
    r.voice_refs["callee"] = b"RIFF"
    await r.set_own_voice("callee", False)
    assert "callee" not in r.voice_consent and "callee" not in r.voice_refs
    assert [m["status"] for m in sent] == ["consented", "off"]


@pytest.mark.asyncio
async def test_consent_ignored_when_room_did_not_offer_it(monkeypatch):
    r = _room(clone=False)

    async def fake_broadcast(msg):
        pass

    monkeypatch.setattr(r, "broadcast_json", fake_broadcast)
    await r.set_own_voice("caller", True)
    assert r.voice_consent == set()


def test_soft_speech_counts_towards_the_sample():
    r = _room()
    soft = _frame(400)  # a quiet laptop mic: below the old 600 cut-off, well above silence
    assert any(r.collect_voice_sample("caller", soft) for _ in range(400))


@pytest.mark.asyncio
async def test_progress_is_sent_in_half_seconds_then_learnt(monkeypatch):
    r = _room()
    sent = []

    async def fake_broadcast(msg):
        sent.append(msg)

    async def fake_prewarm(role):
        pass

    monkeypatch.setattr(r, "broadcast_json", fake_broadcast)
    monkeypatch.setattr(r, "_prewarm_clone", fake_prewarm)
    for _ in range(400):
        await r.track_voice_sample("caller", _frame(3000))
    steps = [m["have"] for m in sent if m["status"] == "learning"]
    assert steps == [0.5, 1.0, 1.5, 2.0, 2.5, 3.0, 3.5]
    assert all(m["need"] == 4.0 and m["role"] == "caller" for m in sent)
    assert [m["status"] for m in sent][-1] == "learnt" and len(sent) == 8


@pytest.mark.asyncio
async def test_progress_restarts_after_withdrawal(monkeypatch):
    r = _room()
    sent = []

    async def fake_broadcast(msg):
        sent.append(msg)

    monkeypatch.setattr(r, "broadcast_json", fake_broadcast)
    for _ in range(100):
        await r.track_voice_sample("caller", _frame(3000))
    await r.set_own_voice("caller", False)
    await r.set_own_voice("caller", True)
    sent.clear()
    for _ in range(30):
        await r.track_voice_sample("caller", _frame(3000))
    assert [m["have"] for m in sent] == [0.5]


@pytest.mark.asyncio
async def test_unfinished_sample_is_logged_at_call_end(caplog):
    r = _room(consent=("caller",))
    for _ in range(100):
        r.collect_voice_sample("caller", _frame(3000))
    with caplog.at_level("INFO", logger="calls_translator"):
        await r.close()
    assert "own voice for caller not learnt: 2.0 of 4.0 s" in caplog.text


def test_app_logs_are_on_without_access_logs():
    log = logging.getLogger("calls_translator")
    saved = (list(log.handlers), log.level, log.propagate)
    try:
        log.handlers.clear()
        server_mod._enable_app_logs()
        server_mod._enable_app_logs()
        assert len(log.handlers) == 1 and log.isEnabledFor(logging.INFO)
        assert not logging.getLogger("aiohttp.access").isEnabledFor(logging.INFO)  # would record ?key=
    finally:
        log.handlers[:] = saved[0]
        log.setLevel(saved[1])
        log.propagate = saved[2]
