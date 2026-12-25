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
- Updated demo video v2 (≤60 s) now ends with the **Call Memory card + voice recap**.

Public repo: https://github.com/LikhithReddy8/calls-translator

`@SarvamAI` `@SarvamForDevs`

*(Attach `docs/video/demo_draft.mp4`!)*

---

## Hackathon Site Leaderboard Update Text (use Luma email)

**Day 2 Update — Calls Translator (Resolution 06: Call Family More)**
Shipped **40-utterance live fidelity eval** (`96.3% → 100.0%` exact-number preservation with live digit-hint rescue, `4.83/5.00` meaning, `263 ms p50` first clause), **real unit economics** (`₹2.05/min` on 2-leg calls, LLM translate only `1.8%` of cost), **hardened barge-in** (`BargeInGuard`: no false cutoffs on raw speech_start/echo/coughs), **one-laptop judge mode (`/try`)** with shared mic + sample-line playback, **10-slide pitch outline (`docs/PITCH.md`)**, and **demo video v2** ending with the Call Memory card + voice recap. Total spend so far: ~₹11 of 1,100 credits.
