# Changelog

## v1.0.0 — 2026-12-26

### Features
- **Live two-way voice translation across 11 Indian languages + auto-detect:** asymmetric dual-leg WebSocket bridge (`saaras:v4`, `sarvam-105b-conversations`, Gemma 4, `mayura:v1`, `bulbul:v4-flash` / `bulbul:v3`).
- **Own-voice translation (opt-in per person):** each caller chooses on their own screen whether to speak in their own cloned voice, toggleable mid-call, with samples kept in RAM only and deleted at hang-up.
- **Slower, clearer voice (`0.90×`) & Roman-script captions:** listener-side toggles for slower speech with larger captions (`dee8cc0`) and optional English-letter transliteration under Indic captions (`e8dfa7d`).
- **Call Memory, Care Reminders & Auto-Talk:** bilingual post-call summary cards, care reminders, daily call streaks, optional cached voice recaps (using Sarvam latest TTS model with `bulbul:v4-flash` fallback), and async voice messages.
- **One-laptop judge mode (`/try`) & Twilio PSTN adapter:** test live calls with sample-line buttons without a mic, plus a mock-tested Twilio keypad-phone bridge (`audio_codec.py`, Python 3.13+ safe, `7d0b5c8`).
- **Network-drop resilience & 11-language UI:** automatic reconnect on `online` events, localized `connectionLost` rejoin prompts across all 11 languages (`5ddd2a5`, `13c88b2`), and an experimental `FRAGMENT_HOLD_ON_RESUME=0` hold flag (`f0a77ce`).
- **AI-voice disclosure label (all 11 languages):** localized `"AI voice"` / `"AI copy of their voice"` badge on live calls, plus labels on Auto-Talk audio and saved voice recaps (`c811848`, `5cb70f2`).

### Quality + evals
- **70-sentence MT harness & family-relation oracle:** `4.94/5` mean meaning, `63/70` perfect, `2.5/70` added words, and `27/30` exact family-relation matches (`24/30` before the non-transliteration rule; `1f03662`, `9457ff4`).
- **40-utterance fidelity & 11-language live matrix:** `100.0%` (`27/27`) exact digit preservation after number-guard retry (`docs/FIDELITY_EVAL.md`) and live dose/unit guards across all 11 languages (`1300097`, `f9f3833`, `207157d`).
- **VAD, STT bias & clone benchmarks:** kept `200 ms` VAD (`0/6` false cut-offs vs `2/6` at `160/120 ms`, `evals/M64_VAD.md`), measured clone vs flash TTFA (`379.3/501.2 ms` vs `98.5/110.1 ms`, `evals/M68_CLONE_TTFA.md`), and documented unshipped experiments in `docs/WHAT_WE_TRIED.md`.
- **Automated test suite & release smokes:** `284` unit/mock/Playwright/doc-number checks (`92%` code coverage, `docs/COVERAGE.md`, `0cdcdac`, `5d3dcb6`), a simulated 10-minute-call soak with no leaked tasks or rooms (200 turns, time-compressed, zero API calls; `f28b5ff`, `evals/M47_SOAK.md`), 5-call live regression (`10/10` turns ok, `2a63364`), and evening `/try` smoke (`0.28 cr`, `0` errors, `bfad95a`, `evals/SMOKE_DEC26_EVENING.md`).
- **110-pair model-routing coverage (`d72b100`):** verified every ordered pair of the 11 languages (`36` measured in `evals/routing_table.json`, `74` `Indic↔Indic` via `ModelRouter.default_order`) has a primary model + fallback chain that falls through when benched (`docs/ARCHITECTURE.md`, `tests/test_m203_routing_coverage.py`).
- **TTS pronunciation dictionary (`f8fe599`, `e08b676`, `e45b533`):** researched (`docs/proposals/PRONUNCIATION_DICT.md`) and wired behind `TTS_PRONUNCIATION_DICT=0` (`pronunciation_dict.py`, `PersistentTTSStream`, `PremiumTTSClient`) for `bulbul:v4-flash`/`bulbul:v3` only; live check showed no gain (voices already read BP and Dolo right), so it stays off by default.
- **Fresh-install Playwright skip fix:** `tests/conftest.py` skips every Playwright test file cleanly when Playwright is not installed (`b2603d4`).

### Call-flow reliability (Dec 26 morning, each with a test that fails without the fix)
- **Both sides always know where the call stands:** the elder is told when the caller leaves, with a big End call button (`8a8e800`); Decline reaches the caller, who sees "Waiting for them to answer…" until the elder joins and a Call again flow that shows the new link to send (`bde64c5`, `30b9de7`); a stray decline after the call started returns `409` (`516fa4e`, `30b9de7`).
- **No more stuck "Speaking…":** if translation or the voice fails mid-sentence, or the voice service fails to connect, the listener goes back to Listening and the speaker is asked to say it again (`bfaeecd`, `27b435d`).
- **Own voice fails safe:** if cloning fails to start or breaks mid-call, both screens say a standard voice is in use and the next sentence uses it (`9b8bb12`); the other person's status can never hide your "Don't use my voice" button (`9ce84d1`).
- **Reconnects keep state:** mute and the own-voice answer survive a reconnect (`30b9de7`); words held during a short pause are delivered if the speaker's connection drops (`4e3f3dd`).
- **Judge page `/try`:** sample buttons unlock only when both sides are connected, languages lock during a session, Start again after a drop or time limit, failed requests never leave it stuck, AI-voice label (`ddc9275`); shows `#tryNoKeyBanner` when `/api/status` `live_ready === false` (`25ced0b`), and disables a side's sample button while incoming audio or peer translation/playback is active (+300 ms, `00343ca`, `d11ac8e`).
- **Auto-Talk & docs polish (`25ced0b`, `0d27c8a`):** `/autotalk` shows `#atNoKeyBanner` and disables `#sendOutBtn` when `live_ready === false`; `README.md` notes local-open HTML links and `ffprobe` video lengths (`57 s` v4 vs `66 s` v3); `docs/video/index.html` defaults to `demo_v4.mp4`; callee `#homeLink` hidden and `#declinedHomeBtn` points to `/memories?lang=` (`applyLocale`); `docs/SUBMISSION.md` labels per-hop vs end-to-end p50s.
- **Two-browser integration test** covering consent, decline guard, error split, clone failure and drop flush with stubbed Sarvam APIs (`tests/test_two_browser_m198_pw.py`).

### Security
- **Per-device isolation & 96-bit share IDs:** anonymous `HttpOnly`, `SameSite=Lax`, `Secure` cookies, owner-scoped list/delete endpoints (`e525152`), 96-bit call-room, memory and Auto-Talk IDs (room IDs were 48-bit until `d69d53b`), and `Cache-Control: private` on recap audio (`63068c1`, `9aea12d`).
- **Hardening, privacy page & self-review:** optional `ACCESS_KEY` lock, strict CSP (no `unsafe-eval`), per-IP `60/min` rate limits and `413` body caps (`9bbb9ea`, `ce8c01f`), WS robustness checks (`33bfbd6`), `/privacy` page (`33015cb`), and Bandit/manual audit fixes (`de5e529`).
- **API & WebSocket input hardening:** non-object JSON returns `400` instead of `500`/`502` on rooms, memories, and Auto-Talk (`80d8d6b`), and wrong-type / `{"type":null}` WS frames produce zero server tracebacks (`2512b63`).
- **Owner isolation & XSS check (`87eead9`):** verified `ct_owner` isolation on `/api/memories`, `/api/reminders/*/toggle`, and `/api/autotalk`, and removed static `innerHTML =` hints in `try.html` (`tests/test_m204_owner_isolation.py`).
- **Judges' one-tap `/?key=` & share links (`4e8bff6`, `a5ffa2a`):** `POST /api/rooms` (`callee_url`) and Auto-Talk share links now carry `&key=<ACCESS_KEY>` when `ACCESS_KEY` is set, and the 403 page shows `"This demo is private. Ask the sender for the full link."` (`tests/test_m205_key_link_pw.py`).

### Performance
- **Sub-second live latency & cost:** `502 ms` p50 `kn→en` / `730 ms` `en→kn` (`evals/M35_LATENCY.md` `688.2 ms` mixed p50), speculative in-flight translation reuse (`192d2d4`), 3-room load safety (`0` errors, `7.00 MB`/room), and `₹1.69/min` call cost (`evals/cost_per_min_dec26.json`, 6 full calls ≥30 s; `₹2.34/min` across 130 rooms).
- **Slow 3G web performance:** gzip compression, `SHA-256` `ETag`, and `Cache-Control` cut Slow 3G payloads `-68%` on `/` (`8.5 KB` / `1,146 ms`) and `-72%` on `/call` (`27.7 KB` / `1,473 ms`) while preserving media `Range` requests (`fd2d71a`).
- **Static route gzip fix:** fixed duplicate `Content-Type` 500 on `/sw.js` and `/manifest.json`, verified with all-routes gzip test (`4ed7a2a`, `0538d67`).

### Accessibility
- **Elder-first UI & mobile audit:** localized callee screen in 10 Indic languages (`0` English leaks), `>=112 px` Answer/Decline buttons, `>=48 px` tap targets across all pages (`934e6c7`, `fcc8f03`), `0` `axe-core` WCAG A/AA violations across 9 URLs × 2 viewports (`scripts/axe_audit.py`, `evals/axe_audit.json`), and `aria-live` caption regions.
- **Elder-side localisation (`120` keys × `11` languages, `web/i18n.js`):** call-screen consent dialog, toggles, `Privacy` link & captions `aria-label` (`933f576`, `1c86a9b`), localized 3-sentence `/privacy?lang=xx-IN` summary via CSP-safe `web/privacy.js` (`d90b0ed`, `8d42772`), `/autotalk/{msg_id}?for=callee` recipient view via `web/autotalk_i18n.js` keeping sender view English (`4de1a64`, `ce9a566`), and localized `/memories?lang=xx-IN` plus callee after-call home link (`ba05adc`, `1c5d488`); Playwright-verified (`tests/test_callee_i18n_m155_pw.py`, `tests/test_autotalk_i18n_m160_pw.py`, `tests/test_m200_memory_i18n_pw.py`, `tests/test_m201_mobile_polish_pw.py`).
- **Mobile polish (`/memories?lang=` & `/try` at 390 px, `1c5d488`):** hid the English `← Back to Live Calls` link when `?lang=` is set on `/memories`, and locked `.panel-captions` height on narrow viewports in `/try` so sample buttons do not shift under the thumb as captions arrive.
