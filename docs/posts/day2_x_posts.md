# Day 2 X posts (Dec 26). Each post is <= 280 characters. Do not post automatically.

## 1_soak (10:13)

Overnight hardening: simulated a 10-min call (200 turns) + 20 short calls to hunt leaks. Fixed 3 cleanup bugs; now everything returns to baseline after hang-up (tasks 1→6→1, TTS streams 0→4→0). 257 tests, 91% coverage, 0 API calls.
#SarvamYearEndHackathon @SarvamForDevs

Source: `evals/M47_SOAK.md`, `docs/COVERAGE.md`

[POSTED 10:15 IST: https://x.com/NoQuietCode/status/2136684706775388182, wall submitted]

---

## 2_a11y (13:17)

Designing live voice calls for elders: 48px+ tap targets, captions read out by screen readers, "Show in English letters" & a 0.90x slower-voice toggle. Axe-core audit: 0 violations on mobile (390px) & desktop (1280px).
#SarvamYearEndHackathon @SarvamForDevs

Source: `evals/axe_audit.json` (axe-core 4.10.2, WCAG A/AA, 8 URLs x 2 sizes), `tests/test_a11y_static.py`, `docs/RELEASE_CHECKLIST.md`

[POSTED 13:19 IST: https://x.com/NoQuietCode/status/2136730791682175101, wall submitted]

---

## 3_saaras_honest (16:23)

Tested Saaras v4 keyterms & prompt on 10 medicine clips: 21/22 on clean audio in every mode; in noise, keyterms 19/19 vs 18/19 baseline, prompt 15/16. No clear gain, so not wired in. It wrote डोलो 650 in the speaker's script.
#SarvamYearEndHackathon @SarvamForDevs

Source: `evals/M46_STT_BIAS.md`

[POSTED 16:15 IST: https://x.com/NoQuietCode/status/2136774771417444417, wall submitted]

---

## 4_router (20:47)

Live model router (all 110 language pairs have a tested route): Gemma 4 for 90 Indian↔Indian + en→od, Sarvam 105B for 19 en↔Indic pairs. A model with 2 errors in 60 s or EWMA >900 ms sits out 60 s; the turn fails over to the next.
#SarvamYearEndHackathon @SarvamForDevs

Source: `docs/ARCHITECTURE.md`, `tests/test_m203_routing_coverage.py`, `docs/RELEASE_CHECKLIST.md`, `docs/README_AUDIT.md`

[POSTED 20:48 IST: https://x.com/NoQuietCode/status/2136843993040478226, wall submitted]

---

## 5_ai_voice

Every live call now tells the listener in their own language that the voice they hear is AI — or an AI copy of the caller's voice when cloned (11 languages). Auto-Talk messages and saved recaps carry the AI voice label too.
#SarvamYearEndHackathon @SarvamForDevs

Source: `web/i18n.js`, `tests/test_ai_voice_badge_pw.py`, `docs/RELEASE_CHECKLIST.md`
