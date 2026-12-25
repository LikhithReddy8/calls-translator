# Day 2 X posts (Dec 25). Each post is <= 270 characters.

## 1_soak

Simulated a 10-min live call (200 turns) + 20 back-to-back calls to hunt memory leaks. Fixed 3 cleanup bugs in CallRoom: asyncio tasks 1->6->1, open TTS streams 0->4->0, active rooms 0->1->0, RSS ~59 MB flat.
#SarvamYearEndHackathon @SarvamForDevs

Source: `evals/M47_SOAK.md`, `tests/test_soak.py`

---

## 2_a11y

Designing live voice calls for elders: 48px+ tap targets, high-contrast colors, aria-live captions, "Show in English letters" & a 0.90x slower-voice toggle. Axe-core accessibility audit: 0 violations on desktop & mobile.
#SarvamYearEndHackathon @SarvamForDevs

Source: `tests/test_a11y_static.py`, `tests/test_m23_callee_a11y_pw.py`

---

## 3_saaras_honest

Tested Saaras v4 `keyterms` & `prompt` on 10 medicine-dose clips: 16/22 clean across all modes; 14/22 noisy (none/keyterms) vs 12/22 (`prompt`). No gain, so we didn't wire it. Most "misses" were native-script drug names!
#SarvamYearEndHackathon @SarvamForDevs

Source: `evals/M46_STT_BIAS.md`

---

## 4_router

Built a per-language model router for live calls: routes Indic<->Indic to Gemma 4 and en<->Indic to Sarvam 105B, with live failover. 2 consecutive errors or slow EWMA (>900ms) automatically benches a model for 60s.
#SarvamYearEndHackathon @SarvamForDevs

Source: `tests/test_model_router.py`
