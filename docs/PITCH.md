# Calls Translator — 10-Slide Pitch Deck Outline

**Track:** Sarvam Year-End Hackathon — Resolution 06 ("Call Family More")  
**Repo:** `LikhithReddy8/calls-translator`  
**Tagline:** *Talk to anyone in their language — sub-second, accurate on numbers and medicines, and built to reach even a basic keypad phone.*

---

### Slide 1 — Title & Hook
- **Calls Translator**: live two-way voice translation across **11 Sarvam-supported languages + auto-detect**.
- Story: a grandchild speaking English calls a grandparent speaking Kannada — each hears their own language **about 0.5–0.8 s after you stop speaking for English⇄Kannada** (`~491 ms` kn→en, `~729 ms` en→kn p50; **about 0.8–0.9 s** median for Hindi⇄Tamil, `evals/M35_LATENCY.md`), gets bilingual captions, and keeps a memory card + care reminders afterward.
- Generic platform: works for **any two people, any language pair**, not limited to one family or one language.

### Slide 2 — The Problem (with real numbers)
- **Flagship lock-in:** Samsung Live Translate and Pixel Voice Translate require high-end smartphones — many elderly relatives in India use budget Androids or **basic keypad phones** with no app and no internet.
- **Indic gap:** Even flagship OS call translators miss South Indian languages (**Kannada, Telugu, Tamil**).
- **High-stakes calls:** Family calls carry BP readings (`140/90`), medicine doses (`Dolo 650`, `Metformin 500 mg`), appointment times (`4:30 PM Friday`), and kinship terms (`Thatha`, `Amma`, `Paati`, `Nanna`) — one dropped digit changes care.

### Slide 3 — Competitive Gap Table
| Product | Indic call languages | Flagship / app needed? | Basic keypad phone (PSTN) | Exact-number guard | Family memory + care reminders |
|---|---|---|---|---|---|
| **Apple Live Translation** | None (0 Indian langs) | Yes (iPhone) | No | No | No |
| **Samsung Live Translate** | Hindi, Gujarati | Yes (flagship Galaxy) | No | No | No |
| **Pixel Voice Translate** | Hindi only | Yes (Pixel) | No | No | No |
| **TrueSay** | Lists `ta`, `te`, `kn` (browser link) | Browser link | No | Not documented | Summary + transcript (no care reminders) |
| **TaiTalk** | 70 langs incl. `kn`, `ta`, `te` | Yes (app-to-app) | No | Not documented | No |
| **Calls Translator** | **All 11 Sarvam langs + auto-detect** | **Zero-install PWA** | **Twilio adapter ready** | **Yes (27/27 clean)** | **Yes (bilingual + voice recap)** |

Sources (checked Dec 27): [TrueSay](https://truesayai.com/), [TaiTalk on Google Play](https://play.google.com/store/apps/details?id=com.taitalk.app); Apple/Pixel/Samsung sources are in `docs/SUBMISSION.md`.

### Slide 4 — Live Demo Flow
- Two real phones (or two browser tabs): Caller (`en-IN`) ⇄ Callee (`kn-IN` with localized big-font accessible UI).
- **4-turn family demo:** Dolo 650 check-in → BP status → Metformin tomorrow → Sunday call promise.
- Live **⚡ ms latency chip** + bilingual captions on both screens.
- After hangup: **Call Memory** card + voice recap + auto-extracted care reminders + "Call More" streak.
- Async fallback: **Auto-Talk** voice messages when someone is busy.
- Backup asset: **57 s** demo v4 (`docs/video/demo_v4.mp4`, real app, burnt-in English subtitles).

### Slide 5 — Architecture & Sarvam Stack
- Asymmetric dual-leg raw WebSocket bridge (`aiohttp`, zero third-party LLM spend):
  - **`saaras:v4` WS:** direct `mode=translate` for `X→en` (skips `/translate`), `mode=transcribe` for `lang_a→lang_b` (`stream_type=fast`, `200 ms` VAD).
  - **`sarvam-105b-conversations`:** streaming translation (**263 ms p50** first clause) + Call Memory summarization.
  - **`mayura:v1`:** `350 ms` parallel hedge for tail spikes + fallback.
  - **`bulbul:v4-flash` WS:** live call voice (**95–101 ms TTFA** on warm sockets; `bulbul:v3` fallback for `ml`/`od`).
  - **Sarvam's latest TTS model (env-configured REST):** optional upgrade for non-live Call Memory recaps, Auto-Talk messages, and demo narration, with automatic fallback to `bulbul:v4-flash`.
  - **Also wired:** **Token Factory (Gemma 4)** for `Indian↔Indian` + `en→od`, opt-in **Voice cloning (WS)** (in memory only, deleted at hang-up), and **`/transliterate`** Roman-script captions.

### Slide 6 — Measured Sub-Second Latency
- Live 16 kHz PCM16 measurements (warm persistent WebSockets):
  - **`kn-IN → en-IN`:** `490.6 / 506.6 ms` p50/p95 (`clip_EOS → 1st audio`; `vad_end` **185.0 ms**; TTS TTFA **99.0 ms**, `evals/M35_LATENCY.md`).
  - **`en-IN → kn-IN`:** `728.9 / 827.4 ms` p50/p95 (`clip_EOS → 1st audio`; `vad_end` **417.0 ms**; TTS TTFA **108.0 ms**, `evals/M35_LATENCY.md`).
  - **All 11 Sarvam languages measured live (`docs/LANG_MATRIX.md`):** core 6-way all `<700 ms` (`ta→en` **375 ms**, `hi→en` **403 ms**, `te→en` **442 ms**, `en→te` **686 ms**, `en→hi` **687 ms**, `en→ta` **698 ms**); extended `ml/mr/bn/gu/pa/od` + `kn⇄hi` `184–505 ms` `vad_end` (`bulbul:v3` verified on `ml`/`od`; M21 fixed `mr→en` early cut & `en→pa` script mixing).
  - **Natural speech:** `AdaptivePauseModel` merges slow mid-sentence pauses; hardened `BargeInGuard` (no interrupt on raw `speech_start` or first `300 ms` of peer TTS; requires `≥2` words or `≥400 ms` speech).

### Slide 7 — Fidelity & Safety (40-Utterance Live Eval)
- Evaluated on 40 family/medical/kinship/code-mix utterances (`docs/FIDELITY_EVAL.md`, `41/60` live calls):
  - **Exact-number preservation (27 digit items):** `96.3%` baseline → **`100.0%` after number guard** (`N08`: `"200 mg ... 2"` rescued live from `"twice"`!).
  - **Must-keep terms:** `95.0%` strict ASCII match (**100% semantic** — only `BP→बीपी` and `Crocin→ಕ್ರೋಸಿನ್` transliterated naturally).
  - **Meaning quality (1–5 rubric, AI-assisted manual review):** **`4.83 / 5.00`** (`35×5`, `3×4`, `2×3`).
  - **Safety & noise guards:** XML `<source_text>` delimiters, word-boundary sanity check (`K07`: `754 ms` → **`364 ms`**), **unit/magnitude dose guard** (`ml↔l`, `mg↔g`, `×1000`, BP), **10-script purity guard**, **600 ms hangover pre-roll** (`1/3→3/3`, 3-clip live check), **`LiveNoiseFilter`** (`0.114 ms/frame`, `evals/NOISE_FILTER_BENCH.json`; **5.00 / 4.65 / 4.58** meaning at 15 / 10 / 5 dB SNR).

### Slide 8 — Unit Economics (Real `usage.jsonl` Data)
- Measured directly via `python3 -m calls_translator.usage --cost` (frozen: `evals/cost_per_min_dec26.json`):
  - **Full 2-leg real browser calls (≥30s, n=6):** **`₹1.69 / min`** (**~₹8.45 per 5-minute call**).
  - **All 130 call rooms (short test clips inflate it):** `₹2.34 / min` (`₹1.17 / STT-leg-min`).
  - **Cost breakdown (`₹36.35` across 130 rooms):** TTS `51%` · STT `43%` · **LLM translate `3.1%`** (`₹1.12/₹36.35`) · `mayura:v1` fallback `2.8%`.
  - Switching translation to `sarvam-105b-conversations` keeps translation cost negligible while halving latency.

### Slide 9 — Privacy, Safeguards & Keypad-Phone Leg
- **Privacy by default:** anonymous per-device `HttpOnly` cookie scopes Call Memory and Auto-Talk lists to each phone; share links remain explicit; API keys stay strictly server-side.
- **Hosted-demo credit protection:** 3-min max call, 20 calls/day, per-IP limit, kill switch env var (`DEMO_DISABLED=1`), 500-char / 60-s Auto-Talk caps, one memory per call, one reply per message.
- **Keypad-phone PSTN adapter (`twilio_bridge.py`):** 8 kHz μ-law ↔ 16 kHz PCM16 bridge, `/twilio/twiml`, `/twilio/ws/{room}` already built and mock-tested — flipping on Twilio credentials turns it live with no architecture changes.

### Slide 10 — Roadmap & Builder
- **Today (shipped & verified):** PWA live calls (all 11 langs live + auto-detect), elder-first incoming-call screen (10-lang i18n, cached greetings, AA contrast), `/try` judge mode, Auto-Talk, Call Memory + reminders + streak, hardened barge-in, number/unit/script guards, `<0.14 ms/frame` noise filter, 3-room load test (`0` `1003`/`429` errors, `7.00 MB` RSS/room, `MAX_CONCURRENT_ROOMS=4`), **369** tests pass, **57 s** demo v4, Docker-ready (`docs/DEPLOY.md`), Twilio adapter.
- **Overnight verification:** `94%` coverage, GitHub Actions CI (`3.11`/`3.13`, headless Chromium, Docker), localized AI-voice label (11 languages), `27/30` family words, and `63/70` perfect (`4.94/5`).
- **Next:** India-region hosted judge demo, live Twilio PSTN number for feature-phone demos, native speaker review of fidelity scores, WhatsApp/SMS reminder delivery.
- **Builder:** Solo build by Likhith R (`LikhithReddy8/calls-translator`) for Sarvam Year-End Hackathon 2026. AI coding assistants disclosed in README; runtime uses **only Sarvam AI APIs**.
