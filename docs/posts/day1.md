# Day 1 Post & Leaderboard Update Draft (2026-12-25)

> Draft for Likhith to review and post manually (do NOT post from automation).

---

## X / LinkedIn Post (tag `@SarvamAI` `@SarvamForDevs`)

Building **Calls Translator** for the Sarvam Year-End Hackathon (demo story: **Resolution 06 — Call Family More**).

Fun gap we noticed: Samsung & Pixel call translation only covers Hindi (plus Gujarati on Samsung) on flagship phones. **No live Kannada/Telugu/Tamil call translation exists** — next: keypad-phone calls (PSTN adapter built & mock-tested).

Day 1 milestone is live as a mobile-first PWA using **all 4 Sarvam APIs** (`saaras:v4` · `sarvam-105b` · `mayura:v1` · `bulbul:v4-flash`):
- `kn→en` EOS → 1st audio: **502 ms p50** (`487 ms` best!) via direct `saaras:v4` `mode=translate`
- `en→kn` EOS → 1st audio: **730 ms p50 / 749 ms p95** (down from 1431 ms!) via streaming `sarvam-105b-conversations` + `350 ms` `mayura:v1` hedge
- Adaptive pause merging (turned 3 choppy elderly-pause fragments → 1 clean Kannada sentence!)
- Bilingual captions on both phones, async **Auto-Talk** voice messages, and **Call Memory** + Care Reminders with cached Bulbul voice recaps

Public repo: https://github.com/LikhithReddy8/calls-translator

`@SarvamAI` `@SarvamForDevs`

*(Attach `docs/screens/caller_mobile.png` + `docs/screens/callee_mobile.png` side-by-side!)*

---

## Hackathon Site Leaderboard Update Text (use Luma email)

**Day 1 Update — Calls Translator (Resolution 06: Call Family More)**
Built a fresh, mobile-first two-way voice translation PWA (`https://github.com/LikhithReddy8/calls-translator`) using all 4 Sarvam products (`saaras:v4`, `sarvam-105b-conversations`, `mayura:v1`, `bulbul:v4-flash`). Achieved **502 ms p50** `kn→en` and **730 ms p50 / 749 ms p95** `en→kn` EOS→1st audio (5-run serial benchmark), adaptive mid-sentence pause merging, prompt-injection hardening, async Auto-Talk voice messages, bilingual Call Memory + Care Reminders + call streak, and a passing real two-Chrome Playwright E2E with 30/30 unit tests. Total spend so far: ~₹5.70 of 1,100 credits.
