# Day 2 Post & Leaderboard Update Draft (2026-12-25)

> Draft for Likhith to review and post manually (do NOT post from automation).

---

## X / LinkedIn Post (tag `@SarvamAI` `@SarvamForDevs`)

Day 2 update on **Calls Translator** (Sarvam Year-End Hackathon — **Resolution 06: Call Family More**).

Today we stopped trusting "looks good" and measured **accuracy, cost, and real-world barge-in**:
- **100% exact-number preservation** on our 40-utterance family/medical eval (`96.3%` baseline → **`100.0%`**, 27/27 digit items!) — our number guard even rescued `"200 mg ... 2 times"` live after the model spelled `"2"` as `"twice"`. Meaning score: **4.83/5.00**; first-clause **263 ms p50**.
- **₹2.05 / minute** measured straight from real 2-leg call logs (~**₹10.25** for a 5-min translated family call!). Streaming `sarvam-105b-conversations` cut translation to just **1.8% of total call cost**.
- **Hardened barge-in** so coughs/speakerphone echo never cut off a translation (requires `≥2` words or `≥400 ms` sustained speech past a `300 ms` grace window).
- **One-laptop judge mode (`/try`)**: Caller left, Callee right, one shared mic toggle + sample-line buttons + ⚡ ms badges on both sides.
- **All 11 Sarvam languages live-verified** (`docs/LANG_MATRIX.md`, incl. `kn⇄hi` and `bulbul:v3` fallback on `ml`/`od`), **3-room load test** (`0` `1003`/`429` errors, `7.00 MB` RSS/room), and **elder-first incoming-call screen** (10-lang i18n + cached greetings, AA contrast).
- Updated **demo video v3 (`59 s`, `800×968`)** with burnt-in English subtitles: incoming call → Answer + greeting → 4-turn call → Call Memory & voice recap. (**92/92** automated tests pass.)

Public repo: https://github.com/LikhithReddy8/calls-translator

`@SarvamAI` `@SarvamForDevs`

*(Attach `docs/video/demo_draft.mp4`!)*

---

## Hackathon Site Leaderboard Update Text (use Luma email)

**Day 2 Update — Calls Translator (Resolution 06: Call Family More)**
Shipped **all 11 Sarvam languages measured live** (`docs/LANG_MATRIX.md`, `kn⇄hi`, `bulbul:v3` fallback on `ml`/`od`, M21 short-final + 10-script purity guards), **40-utterance live fidelity eval** (`96.3% → 100.0%` exact-number preservation, `4.83/5.00` meaning, `263 ms p50` first clause), **noisy-home eval** (`5.00/4.65/4.58` at `15/10/5 dB` + `0.112 ms/frame` DSP + dose/unit guard), **real unit economics** (`₹2.05/min`, LLM translate `1.8%`), **3-room load test** (`0` `1003`/`429`, `7.00 MB` RSS/room, `MAX_CONCURRENT_ROOMS=4`), **elder-first incoming-call screen** (10-lang i18n, cached greetings, AA contrast), **one-laptop judge mode (`/try`)**, **92/92** tests, **10-slide pitch deck**, and **59 s demo video v3** with burnt-in subtitles. Total spend so far: ~₹24.15 of 1,100 credits.
