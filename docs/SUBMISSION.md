# Submission Pack — Calls Translator

Draft answers for the Sarvam Year-End Hackathon submission form (Dec 25–29, 2026). All metrics are measured live from `app/` with reproducible scripts.

---

## Form Fields (Ready to Paste)

- **Project Title:** Calls Translator
- **Tagline (one line):** *Talk to anyone in their language: two-way voice translation (sub-second median on tested pairs) for 11 Indian languages, exact on clean numbers, with an elder-first 11-language UI.*
- **Track:** Resolution 06 — **Call Family More**
- **Public Repo:** `https://github.com/LikhithReddy8/calls-translator`
- **Live Link:** https://wyoming-skin-healthcare-trains.trycloudflare.com/test (no login; test calls are capped at 2 minutes and a daily limit). It runs on a US server, so it responds more slowly than the measured times below.
- **Demo Video (v4, 57 s, burnt-in English subtitles):** `docs/video/demo_v4.mp4` *(real Chrome-to-Chrome call; a real-phone cut is planned in `docs/VIDEO_SCRIPT.md`, not yet recorded)*
- **Interactive Pitch Deck:** `docs/deck/index.html` *(10 slides, open locally: `open docs/deck/index.html`)*
- **Name:** Likhith R (no team)

### First-Screen Judge Summary (Problem → Product → 1-Minute Try → Proof)
- **Problem:** Flagship call translators miss Kannada, Telugu, Tamil, and most Indian languages (`0` on Apple, `hi` only on Pixel, `hi`/`gu` on Samsung) and drop doses or kinship words on family calls.
- **What it does:** Zero-install PWA for real-time two-way calls across all **11** Sarvam languages + auto-detect (`~491 ms` `kn→en` / `~729 ms` `en→kn` p50, `evals/M35_LATENCY.md`), 11-language elder UI (`136` keys), number/unit guards, Auto-Talk, and bilingual Call Memory + care reminders.
- **Try in 1 minute:** Open the live link and choose **Start testing alone**, or locally `python3 -m calls_translator.server` → `/try`, click **Start call**, and click **▶ Play sample (English)** / **▶ Play sample (Kannada)** (no mic needed), or pick any language pair and press **🎙 Speak as Caller / Callee**.
- **Proof & known gaps:** **400 PASS** (`+1 xfail`), **94%** coverage (`docs/COVERAGE.md`), **0** `axe-core` violations (`9` URLs × `2` viewports, `evals/axe_audit.json`), **48/110** measured routing pairs (`62` via `default_order`), `₹1.69/min`, 4 CI jobs (pytest 3.11 + 3.13, browser, docker); honest off-by-default flags (`BARGEIN_DURING_PLAYBACK=0`, `FRAGMENT_HOLD_ON_RESUME=0`, `TTS_PRONUNCIATION_DICT=0`) listed under **Current Limitations**.

### Short Description (50 words)
Calls Translator is a zero-install PWA that translates live two-way calls **about 0.5–0.8 s after you stop speaking for English⇄Kannada** (`~491 ms` kn→en, `~729 ms` en→kn p50; **about 0.8–0.9 s** median for Hindi⇄Tamil, `evals/M35_LATENCY.md`) across all 11 Sarvam-supported Indian languages (all 11 measured live, plus `kn⇄hi` and auto-detect). It protects medicines, doses, and BP readings with a live number/unit guard, runs at ₹1.69/min, saves bilingual Call Memories with care reminders, and includes a mock-tested Twilio keypad-phone adapter.

### Full Description (150 words)
Families across India often don't share a comfortable spoken language with grandparents or elders — and flagship call translators miss Kannada, Telugu, and Tamil while locking out basic phones. **Calls Translator** is a real-time, two-way voice translation bridge built fresh on Sarvam AI. Two people talk over a browser link (zero app install; on speakerphone, one at a time — see Current Limitations): `saaras:v4` streams speech recognition (`mode=translate` skips `/translate` for `X→en`), `sarvam-105b-conversations` streams natural colloquial translations hedged by `mayura:v1`, and `bulbul:v4-flash` speaks back in ~100 ms TTFA (`evals/M35_LATENCY.md`).

Unlike generic translators, we protect what matters on family calls: a **number + unit/magnitude guard** catches dropped digits or unit swaps (like `5 ml → 5000 liters` in loud rooms), a **<0.14 ms/frame noise filter** suppresses fan rumble and cooker whistles, a **600 ms hangover pre-roll** prevents first-word clipping, and **Call Memory** turns each call into a bilingual summary, voice recap, and care reminders.

---

## Sarvam AI Products Used

| Product | Role | Code (`file:line`) |
|---|---|---|
| **`saaras:v4`** (realtime WS STT) | `mode=translate` fast path for `X→en` (skips HTTP `/translate`; **`490.6 ms` end-to-end `clip_EOS→Audio` p50** in `evals/M35_LATENCY.md`); `mode=transcribe` for `lang_a→lang_b`; auto-detect supported (`stream_type=fast`, `vad_silence_ms=200`, **`79.5 ms` per-hop `vad_end→stt_final` p50**) | `calls_translator/sarvam_client.py:1181` |
| **`sarvam-105b`** (`sarvam-105b-conversations`) | Streaming translation (**`210.5 ms` per-hop first-clause p50** across 22 turns in `evals/M35_LATENCY.md`, `263 ms` in M1; **3.1%** of room credits) + bilingual Call Memory summarization & care-item extraction | `calls_translator/model_router.py:30`, `sarvam_client.py:40, 363`, `memory.py:330` |
| **`mayura:v1`** | Parallel **350 ms hedge** for tail-latency spikes & fallback translator (`modern-colloquial`) | `calls_translator/sarvam_client.py:164, 185, 575` |
| **`bulbul:v4-flash`** (warm WS TTS) | Live call translated voice (**`104.5 ms` per-hop TTFA p50** in `evals/M35_LATENCY.md`, `95–101 ms` in M1; `bulbul:v3` auto-fallback for `ml-IN` / `od-IN` and female `ta`/`pa` voices) | `calls_translator/sarvam_client.py:720`, `languages.py:136-146` |
| **Token Factory (Gemma 4)** | Translation for `Indian↔Indian` + `en→od`, picked by `ModelRouter` (`48/110` measured pairs in `evals/routing_table.json`, `62` via `default_order`) | `calls_translator/model_router.py:31, 36, 127`, `sarvam_client.py:45` |
| **Voice cloning (WS)** | Opt-in per person (~4 s speech, in memory only, deleted at hang-up) | `calls_translator/sarvam_client.py:943, 964` |
| **`/transliterate`** | Optional async Roman-script captions under Indic captions (*"Show in English letters"*) | `calls_translator/transliterate.py:18, 52`, `room.py:328` |
| **Sarvam's latest TTS model** | Optional env-configured REST upgrade (`PREMIUM_TTS_MODEL`) for non-live audio (Call Memory voice recaps, Auto-Talk messages, greetings), with automatic fallback to `bulbul:v4-flash` | `calls_translator/sarvam_client.py:985`, `config.py:104` |

*(Zero third-party LLM APIs at runtime — 100% Sarvam AI. End-to-end `clip_EOS→first_audio` p50 across 22 mixed turns is **`688.2 ms`**, with **`490.6 ms` `kn→en` / `728.9 ms` `en→kn`** in `evals/M35_LATENCY.md`.)*

---

## The Problem (with real numbers)

- **Missing South Indian call languages:** Among Indian languages, Apple Live Translation supports **0**, Pixel Voice Translate supports **Hindi only**, and Samsung Live Translate supports **Hindi + Gujarati** (flagship Galaxy only). None translate **Kannada, Telugu, or Tamil** live calls. Sources: [Apple support](https://support.apple.com/guide/iphone/translate-messages-calls-and-conversations-iph22b72984d/26/ios/26), [Pixel help](https://support.google.com/pixelphone/answer/16477051?hl=en), [Samsung newsroom](https://news.samsung.com/global/samsung-expands-language-support-across-ai-experiences-on-galaxy).
- **Device lock-in:** Many elderly relatives in India use budget Androids or **basic keypad phones** with no app store or reliable internet.
- **High-stakes accuracy:** Family calls carry BP readings (`140/90`), doses (`Dolo 650`, `5 ml`), appointment times (`4:30 PM`), and kinship terms (`Thatha`, `Amma`, `Paati`, `Nanna`). One clipped word or unit error changes care.

## How It Works

1. **Live Call (mobile-first PWA):** Asymmetric dual-leg raw WebSocket bridge (`aiohttp`). Turn-taking on speakerphone (headphone callers can toggle talk-over, or test `BARGEIN_DURING_PLAYBACK=1`); a **600 ms hangover-only pre-roll buffer** stops first-word clipping; a hardened **`BargeInGuard`** ignores coughs/echo (requires ≥2 words or ≥400 ms speech past 300 ms grace); a pure-stdlib **`LiveNoiseFilter`** runs a 120 Hz HPF + Goertzel-gated 2.55 kHz cooker-whistle notch (`0.114 ms/frame`, `evals/NOISE_FILTER_BENCH.json`).
2. **Safety Guards:** XML `<source_text>` prompt-injection delimiters, kinship/vocative guard (`kn/hi/te/ta`, verified so third-person `"The baby is crying"` stays untouched), **exact-number guard**, and **unit/magnitude dose guard** (`ml↔l`, `mg↔g`, `×1000`, BP pairs).
3. **Auto-Talk (async):** Record or type a voice message → recipient hears it translated → replies in their language → sender gets voice + text back.
4. **Call Memory & Care Nudges:** Post-call bilingual card, cached voice recap, extracted health/follow-up reminders, and daily "Call More" streak.

---

## Key Measured Numbers

| Dimension | Metric | Value | Source |
|---|---|---|---|
| **Latency** | `kn→en` EOS → 1st audio (p50 / p95) | **490.6 / 506.6 ms** | `evals/M35_LATENCY.md:14` |
| **Latency** | `en→kn` EOS → 1st audio (p50 / p95) | **728.9 / 827.4 ms** | `evals/M35_LATENCY.md:13` |
| **6-way core matrix** | `ta/hi/te→en` & `en→te/hi/ta` | **375–698 ms** (all `<700 ms`) | `docs/LANG_MATRIX.md` (M8) |
| **Extended 6 langs + `kn⇄hi`** | `ml/mr/bn/gu/pa/od` + `kn⇄hi` | **184–505 ms `vad_end`** (`13/14` legs `4–5/5`; `ml`/`od` `bulbul:v3` OK; M21 fixed `mr→en` → `'Me took Dolo 650 in the afternoon.'` & `en→pa` → `foreign=[]`) | `docs/LANG_MATRIX.md` (M20–M21) |
| **Fidelity (40 utt.)** | Exact-number preservation | **96.3% → 100.0%** (27/27; `N08` rescued live) | `docs/FIDELITY_EVAL.md` |
| **Fidelity (40 utt.)** | Meaning score (1–5, AI-assisted manual) | **4.83 / 5.00** (35×5, 3×4, 2×3) | `docs/FIDELITY_EVAL.md` |
| **First-word retention** | `"ಹೌದು ಮಗು"` / `"Yes child"` (3× live E2E) | **1/3 → 3/3** *(from a 3-clip live check, not stored)* | M16 / `HANDOFF.md` |
| **Noise — 15 dB SNR** | Fan / traffic / whistle / TV babble | **5.00 / 5** meaning · **100%** digits (`97.5 ms`) | `docs/NOISE_EVAL.md` |
| **Noise — 10 dB SNR** | Fan / traffic / whistle / TV babble | **4.65 / 5** meaning · **84.6%** digits (`95 ms`) | `evals/noise_report.json:16` |
| **Noise — 5 dB SNR** | Fan / traffic / whistle / TV babble | **4.58 / 5** meaning · **76.9%** digits (`88 ms`) | `evals/noise_report.json:23` |
| **Live DSP filter** | CPU cost / 50 Hz rumble / 2.55 kHz whistle cut | **0.114 ms/frame** · **−15.3 dB** / whistle removed to the numeric floor (>100 dB cut, synthetic tone) | `evals/NOISE_FILTER_BENCH.json` |
| **Cost per minute** | Real 2-leg calls (≥30 s, `n=6`) | **₹1.69 / min** (~₹8.45 / 5-min call; `₹2.34/min` across 130 rooms) | `evals/cost_per_min_dec26.json`, `docs/COST_PER_MIN.md` |
| **Translation cost** | LLM share of room credits (`₹1.12/₹36.35`) | **3.1%** (TTS `51%`, STT `43%`) | `evals/cost_per_min_dec26.json`, `docs/COST_PER_MIN.md` |
| **Load test (3 rooms / 6 legs)** | `1003`/`429` errors · p50/p95 `vad_end` · footprint | **`0` errors** · `en→kn` `393/473 ms` · `kn→en` `173/189 ms` · **`7.00 MB` RSS/room** · `MAX_CONCURRENT_ROOMS=4` | `docs/LOAD_TEST.md` (M22) |
| **Elder-first callee UX** | Incoming-call screen + 11-lang i18n (`136` keys) + greetings + a11y | Answer/Decline `≥112 px`, 10 cached Indic greetings, `0` `axe-core` violations (`9` URLs × `2` viewports, `evals/axe_audit.json`), localized `/memories?lang=` & `/privacy?lang=` summary | `web/i18n.js`, `evals/axe_audit.json` |
| **MT harness (70 utt. × 2 runs)** | Meaning / perfect / added / in-law family words | **4.94 / 5** · **63 / 70** perfect · **2.5 / 70** added · **27 / 30** family words | `evals/mt_harness_rule2b_r2_oracle.json` |
| **Automated tests** | Zero-credit unit + mock + Playwright mobile | **400 PASS** (+1 `xfail`), **94%** coverage (`4,498` stmts), CI (`3.11`/`3.13` + headless Chromium + Docker), AI-voice label | `tests/`, `docs/COVERAGE.md`, `.github/workflows/tests.yml` |

---

## What's New vs Existing Products

- **vs Apple / Samsung / Pixel:** Zero flagship hardware needed, covers **all 11 Sarvam languages** (not just Hindi/Gujarati), adds number/unit safety guards + Call Memory + care reminders.
- **vs TrueSay / TaiTalk / generic apps:** **11-language Indic↔Indic calls (incl. `kn⇄hi`)**, open-source, measured sub-second median latency on tested pairs, **100% exact-number fidelity on clean audio (`27/27`, `evals/fidelity_report.json`; `84.6%` / `76.9%` under `10` / `5 dB` noise, `evals/noise_report.json`)**, **`5 ml → 5000 liters` dose/unit safety guard**, **noisy-home DSP (<0.14 ms/frame)**, **auto-extracted care reminders + cached voice recaps**, **keypad-phone PSTN-ready (mock-tested) adapter**, and **₹1.69/min** unit economics (`evals/cost_per_min_dec26.json`).

## Built Fresh During the Hackathon (Git Log: `2026-12-25`)

Every file in `app/` was written fresh starting **Dec 25, 2026** (an external pre-hackathon `spikes/` folder was used solely for API research and baseline benchmarks, not shipped):
- **M1–M7 (`2026-12-25`):** dual-leg WS bridge, streaming `sarvam-105b-conversations` + `350 ms` `mayura:v1` hedge, adaptive pause merging, Auto-Talk, Call Memory + reminders + streak, Demo Mode, consumer PWA UI, auto-detect, reconnect, Playwright E2E.
- **M8–M9.1 (`2026-12-25`):** Twilio PSTN mock adapter (`twilio_bridge.py`), localized big-font callee UI (`web/i18n.js`), 6-way matrix (`<700 ms`), Docker + `DEPLOY.md`, automated demo video, per-device `HttpOnly` privacy + credit caps (`9d8ddc3`).
- **M10–M12.1 (`2026-12-25`):** Sarvam's latest TTS model REST client w/ fallback (`51feb71`, `b1b2e70`), 40-utterance fidelity eval + number guard (`6354057`), ₹1.69/min meter (`evals/cost_per_min_dec26.json`, originally M12) + barge-in + sanity-guard fix (`68f1f2b`), hardened `BargeInGuard` + pitch outline (`8045fa0`).
- **M25–M129 (`2026-12-25` → `2026-12-26`):** see `CHANGELOG.md` (`v1.0.0`) for the full release log, including `demo_v4.mp4`, CI, AI-voice disclosure, and overnight hardening.

## How Judges Can Test

1. **One laptop (fastest, ~30 s):** Open the live link and choose **Start testing alone**, or locally `http://127.0.0.1:8000/try`, click **Start call**, then click **▶ Play sample (English)** on Caller and **▶ Play sample (Kannada)** on Callee (no microphone needed) — watch bilingual captions, translated audio, and **⚡ ms** badges on both sides.
2. **Two real phones:** Follow `docs/REAL_PHONE_TEST.md` — open `/`, pick languages, click **Start call**, open the invite link (`&key=` included) on phone #2 over HTTPS/tunnel, talk naturally.
3. **Locally with zero API credits:** Run the **400** unit/mock/Playwright tests (`94%` coverage, CI on Python `3.11`/`3.13`, localized AI-voice label) or inspect `docs/video/demo_v4.mp4` (`57 s`, burnt-in subtitles).

## Security & Privacy

- **API keys never leave the server:** `SARVAM_API_KEY` stays strictly server-side; error messages never return stack traces or keys. An optional `ACCESS_KEY` locks remote access behind a 30-day `HttpOnly` cookie.
- **Per-device isolation & own-device delete:** Each browser gets an anonymous `HttpOnly`, `SameSite=Lax` cookie (`Secure` over HTTPS/tunnel). Lists only show your own device's memories and messages, and only your device can delete them (`404` for anyone else).
- **Unguessable links & private audio:** Call rooms, saved memories, and Auto-Talk links use random 96-bit IDs (`secrets.token_urlsafe(12)`, test `tests/test_share_ids.py`), recap audio is marked `Cache-Control: private`, and file routes block `..` path traversal.
- **Voice cloning stays temporary:** If a person chooses to use their own voice, the short sample stays in memory only for that call and is deleted at hang-up. Full details live on `/privacy`, backed by `docs/SECURITY_REVIEW.md` and `tests/test_security_audit.py`.

## Current Limitations (Honest)

- **Twilio PSTN keypad-phone leg** is **built and mock-tested** (`twilio_bridge.py`, `/twilio/twiml`, `/twilio/ws/{room}`), NOT yet connected to a live paid +91 Twilio number.
- **Noisy 5 dB overlapping TV babble** can still drop brand names (e.g., `Metformin` → `medicine` after filtering); our caption unit/number guard flags uncertain doses with `⚠`.
- **Hosted judge demo caps:** public `/test` calls: 2-min max, 40 calls/day, 10 per person, kill switch (`DEMO_DISABLED=1`).
- **Manual fidelity scores** (`4.83/5`) were AI-assisted; native-speaker audit across `kn/hi/te/ta` is planned.
- **Speakerphone overlap during playback:** by design, `EchoGate` drops mic audio while your phone plays translated TTS (`103/130` frames at `2 s` overlap in `evals/M223_BARGEIN_REPRO.md`, caught in `evals/SMOKE_DEC26_EVENING.md`); a fix is behind `BARGEIN_DURING_PLAYBACK=0` (off until real-phone testing, `docs/REAL_PHONE_TEST.md`), and headphone callers can uncheck `#gateToggle`.
- **Mid-sentence pauses `> 200 ms`:** unpunctuated pauses can split slow speech; `FRAGMENT_HOLD_ON_RESUME=0` (`evals/M75_FRAGMENT_HOLD_AB.md`) remains off by default pending real-phone sign-off.
- **TTS pronunciation dictionary (`TTS_PRONUNCIATION_DICT=0`):** wired for `bulbul:v4-flash`/`bulbul:v3` (`docs/proposals/PRONUNCIATION_DICT.md`), kept off after live A/B showed no measured gain (`e45b533`).

## Roadmap

1. Wire a live **+91 Twilio PSTN number** so grandparents on **basic keypad phones** answer a normal ring with zero internet.
2. Deploy on an **India-region host** for lowest RTT to Sarvam APIs (`docs/DEPLOY.md`).
3. Add **WhatsApp / SMS care reminders** (meds, doctor visits, Sunday call streak nudges).
4. Expand native-speaker fidelity benchmarks to all 11 Sarvam languages (`ml`, `mr`, `bn`, `gu`, `pa`, `od`).

## AI Tool Disclosure

Antigravity and Claude Code assisted with architecture, coding, automated tests, and documentation. Runtime uses **exclusively Sarvam AI APIs**.
