# Video Script v3 — Calls Translator (90–120 s)

Final demo video shot list for recording with **two real phones** + crisp laptop screen captures. Target runtime: **~105 seconds** (strictly within 90–120 s).

> Keep narration natural and conversational. Show real live captions and **⚡ ms** badges — no sped-up cuts on the translation wait!

---

## Pre-Recording Checklist (2 minutes)
- Two phones side by side on a clean table (Caller = English, Callee = Kannada, volume ~70% or headphones split).
- Open `/` via HTTPS link, pre-create a room (`Rohan` en-IN ⇄ `Amma` kn-IN), keep `/try` and `/memories` open in laptop tabs.
- Do a quick 1-line check so both phones show `Listening` and the iPhone silent switch is off.
- Optional: have a ceiling fan running lightly for authenticity!

---

## Shot List & Narration

| Time | Visual / Shot | On-Screen Action | Narration (Voiceover) |
|---|---|---|---|
| **0:00–0:10** (10 s) | **Hook** — Slide 1 or quick close-up of a basic keypad phone next to a smartphone | Hold up both phones; cut to `docs/deck/index.html` Slide 3 (gap table) | *"Samsung and Pixel translate calls — but only Hindi, and only on flagship phones. No major phone translates Kannada, Telugu, or Tamil calls. Meet **Calls Translator**."* |
| **0:10–0:22** (12 s) | **Zero-install start** — screen capture of `/` home page on phone | Pick `English` ⇄ `ಕನ್ನಡ`, tap **Start call**, show invite link | *"Zero app install. Open a link on any phone, pick any two of Sarvam's 11 Indian languages plus auto-detect, and you're in a live call."* |
| **0:22–0:46** (24 s) | **Live two-phone call (REAL TIME, unedited wait!)** — overhead shot of Caller + Callee phones side by side | Caller speaks: *"Did you take your Dolo 650 after lunch?"* → Callee hears Kannada + big-font caption + ⚡ ms. Callee replies: *"ಹೌದು ಮಗೂ, ಈಗ ತಿಂದೆ. BP ಚೆನ್ನಾಗಿದೆ."* → Caller hears English (*"Yes child, I ate now, BP is good."*) + ⚡ ms. | *"Both sides hear their own language in under a second — **502 ms p50** Kannada to English, **730 ms** English to Kannada. Notice our localized big-font screen for elders, bilingual captions, and zero clipped first words thanks to a 600 ms hangover pre-roll."* |
| **0:46–1:00** (14 s) | **Safety guards** — laptop split screen showing `docs/FIDELITY_EVAL.md` & `docs/NOISE_EVAL.md` highlight | Flash `N08` (`200 mg … 2 times`) and `te_med` 5 dB rescue (`5000 liters` → `5 ml`) | *"Family calls carry real medical details. On our 40-utterance live eval, our number and unit guard pushed exact digits from **96.3% to 100%** — and our **0.11 ms/frame** live noise filter rescued `'5 ml'` from turning into `'5000 liters'` under loud TV noise."* |
| **1:00–1:18** (18 s) | **Call Memory + Care Reminders + Voice Recap** — phone/screen capture of `/memories` | Tap **Save memory**, show bilingual card, extracted reminders (`Dolo 650`, `BP`, `Metformin`, `Sunday`), streak counter, play 4 s of voice recap audio | *"When you hang up, **Call Memory** turns the call into a bilingual summary, auto-extracted care reminders, a daily call streak, and a cached voice recap — powered by Sarvam's latest TTS model."* |
| **1:18–1:30** (12 s) | **One-laptop judge mode (`/try`)** — screen capture of `/try` | Click **Start session** → click **▶ Play sample line** on both sides | *"Want to test on one laptop with no mic? Open `/try` — two live WebSockets side by side with sample-line buttons and live latency badges."* |
| **1:30–1:48** (18 s) | **Unit economics + Keypad-phone roadmap + Close** — `docs/deck/index.html` Slide 8 (`₹2.05/min`) → Slide 9 (Twilio PSTN) → Slide 10 | Quick pan across cost bar (`1.8%` LLM translate) and close on GitHub URL | *"Real calls cost **₹2.05 a minute** — about ₹10 for a 5-minute family call, measured straight from `usage.jsonl`. Next up: connecting our mock-tested Twilio adapter to a +91 number so a grandparent on a ₹1,500 keypad phone just picks up a normal ring. **Calls Translator** — built on Sarvam AI."* |

---

## Export Notes
- Resolution: `1920×1080` landscape (`30 fps`, H.264 + AAC 128k).
- Add crisp burned-in captions on the overhead phone shot (so muted judge previews still land!).
- If you want an automated backup before filming on phones, re-run `python3 scripts/record_demo_video.py` (currently `52.8 s` at `docs/video/demo_draft.mp4`).
- Never show `ACCESS_KEY`, `.env`, or private tunnel URLs in screen captures.
