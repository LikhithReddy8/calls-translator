# Day 2 X posts (Dec 26). Each post is <= 270 characters.

## 1_soak

Simulated a 10-min call (200 turns) + 20 back-to-back calls to hunt leaks. Fixed 3 cleanup bugs in CallRoom: asyncio tasks 1->6->1, open TTS streams 0->4->0, active rooms 0->1->0. Memory back to baseline after every call.
#SarvamYearEndHackathon @SarvamForDevs

Source: `evals/M47_SOAK.md`, `tests/test_soak.py`

---

## 2_a11y

Designing live voice calls for elders: 48px+ tap targets, captions read out by screen readers, "Show in English letters" & a 0.90x slower-voice toggle. Axe-core accessibility audit: 0 violations on desktop & mobile.
#SarvamYearEndHackathon @SarvamForDevs

Source: `tests/test_a11y_static.py`, `tests/test_m23_callee_a11y_pw.py`

---

## 3_saaras_honest

Tested Saaras v4 keyterms & prompt on 10 medicine clips: 16/22 clean either way; in noise 14/22 vs 12/22 with prompt. No gain, so it's not wired in. Most "misses" were our scorer: Saaras wrote डोलो 650 in the speaker's script.
#SarvamYearEndHackathon @SarvamForDevs

Source: `evals/M46_STT_BIAS.md`

---

## 4_router

Live model router: each language direction goes to the model our harness measured best (mostly Gemma 4 between Indian languages, Sarvam 105B with English). A model that errors twice in 60 s or turns slow sits out a minute.
#SarvamYearEndHackathon @SarvamForDevs

Source: `tests/test_model_router.py`
