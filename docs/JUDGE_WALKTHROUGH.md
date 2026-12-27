# M55 — Judge Walk-Through (390×844 Mobile Viewport)

Walked through `http://127.0.0.1:8000` with Playwright at `390×844` (no live mic, no Sarvam API calls; `Try Demo Call` uses committed WAVs in `demo_assets/`).

## Pages checked
- **Home (`/`)**: `Start call`, `Try Demo Call` (`#demoBtn`), `One-Laptop Judge Mode` (`/try`), `Voice Messages` (`/autotalk`), `Memories & Care` (`/memories`), `Privacy` (`/privacy`).
- **Call (`/call/{room}`)**: `Start speaking` (`#joinBtn`), incoming-call `Answer` (`#answerBtn`) / `Decline` (`#declineBtn`), own-voice consent `Yes, use my voice` (`#ownVoiceYes`) / `No, use a standard voice` (`#ownVoiceNo`), separate `#ownVoiceNote` (`#ownVoiceOff`) and `#peerOwnVoiceNote`, `Show in English letters` (`#romanToggle`), `Slower, clearer voice` (`#slowVoiceToggle`), `"Say that again"` replay (`#replayBtn`, replays last translated line from browser PCM with mic paused, `db8c602`, `tests/test_m237_say_again_pw.py`), speakerphone turn cue (`waitTurn` in `#stateText` while playing peer translation in speakerphone mode, hidden in headphones mode via broadcast `gate_mode`, `61d9966`, `887175f`, `tests/test_m240_turn_cue_pw.py`), tap-to-resume audio (`#resumeAudioBtn` when `playCtx` stays `suspended`, `ec5c6b9`, `tests/test_m241_resume_audio_pw.py`), `#captions` bottom-pinning (`<= 40 px` from bottom) + `.bubble-latest` highlight (`132f3a4`, `tests/test_m242_captions_pin_pw.py`), `Dev stats` (`#devStatsToggle`), AI-voice label (`#aiVoiceBadge`), peer-left banner (`#peerLeftBanner`, `#peerLeftHangupBtn`), declined recovery (`#peerDeclinedCard`, `#callAgainBtn`, `#callAgainShare`), `#afterCallHomeBtn`, and `#toast` connection-lost rejoin prompt (`#joinBtn` re-enabled). For `role=callee`, `applyLocale()` hides `#homeLink` and points `#declinedHomeBtn` and `#afterCallHomeBtn` to `/memories?lang=<lang>` labelled with `memTitle` (`25ced0b`, `tests/test_m215_judge_fixes_pw.py`).
- **One-Laptop Judge Mode (`/try`)**: renders cleanly, `0` small controls, home link works; `Play sample (English)` / `Play sample (Kannada)` stay disabled until both legs receive `ready`, `#langA`/`#langB` lock while active, AI-voice badges (`#callerAiBadge`, `#calleeAiBadge`) show on both panels, `Start again` (`#resetBtn`) resets cleanly on `limit_reached` or disconnect, `.panel-captions` height stays fixed at `390×844` so buttons don't shift (`1c5d488`), `#tryNoKeyBanner` appears when `/api/status` `live_ready === false` (`25ced0b`), and `refreshSampleButton()` disables a side's sample button while playing incoming audio or `state` (`speaker`/`status`) is busy +300 ms (`00343ca`, `d11ac8e`, `tests/test_m220_try_playback_gate_pw.py`).
- **Voice Messages (`/autotalk`)**: renders cleanly, `← Back to Live Calls` works; shows `#atNoKeyBanner` and disables `#sendOutBtn` when `/api/status` `live_ready === false` (`0d27c8a`, `tests/test_m217_autotalk_pw.py`); `/autotalk/{msg_id}?for=callee` localizes recipient controls in `msg.lang_b` via `web/autotalk_i18n.js` while sender view (no `?for=callee`) stays English (`tests/test_autotalk_i18n_m160_pw.py`).
- **Memories & Care (`/memories`)**: renders cleanly, `← Back to Live Calls` works; `?lang=xx-IN` localizes all visible strings via `web/i18n.js` and hides `#memBackLink` (`ba05adc`, `1c5d488`, `tests/test_m200_memory_i18n_pw.py`, `tests/test_m201_mobile_polish_pw.py`).
- **Privacy (`/privacy`)**: renders cleanly, 2 home/back links work; `?lang=xx-IN` displays the localized 3-sentence `#privacySummary` via CSP-safe `web/privacy.js` (`#privacyLink` on `/call` passes the active locale).
- **Elder-side i18n (`web/i18n.js`, `131` keys × `11` languages):** callee consent dialog, toggles, `Privacy` link, and `#captions` `aria-label` verified in `kn-IN` (`tests/test_callee_i18n_m155_pw.py`).
- **M105 page check (re-run after `/sw.js` + `/manifest.json` 500 fix):** `12/12` checks clean across `390×844` and `1280×800` (`0` console errors, `0` failed requests; `evals/m105_console.json`).
- **Judges' one-tap `/?key=` unlock (`access.py`, `4e8bff6`, `a5ffa2a`):** opening `/?key=<ACCESS_KEY>` sets an `HttpOnly` `ct_access` cookie and strips `key=` from the URL; room `callee_url` and Auto-Talk share links carry `&key=` when `ACCESS_KEY` is set, and a missing/wrong key returns a friendly 403 (`"This demo is private. Ask the sender for the full link."`; `tests/test_m205_key_link_pw.py`).
- **110-pair model routing (`ModelRouter`, `evals/routing_table.json`, `d72b100`):** all 110 ordered pairs have a primary + fallback chain (`19` `en↔Indic` → `sarvam-105b-conversations`, `en→od` + `90` `Indic↔Indic` → `gemma4`, `mayura:v1` `350 ms` hedge; `tests/test_m203_routing_coverage.py`).
- **Owner isolation & XSS (`test_m204_owner_isolation.py`, `87eead9`):** `ct_owner` isolates `/api/memories`, `/api/reminders/*/toggle`, and `/api/autotalk`; `memory.html` and `try.html` never assign non-empty `innerHTML`.
- **TTS pronunciation dictionary (`pronunciation_dict.py`, `e08b676`, `e45b533`):** wired behind `TTS_PRONUNCIATION_DICT=0` (off by default); live check showed no measured gain (standard voices already read BP and Dolo right).
- **Latency labels & evening smoke (`25ced0b`, `bfad95a`):** `docs/SUBMISSION.md` pairs per-hop p50s (`79.5 ms` STT, `210.5 ms` translate, `104.5 ms` TTFA) with end-to-end `clip_EOS→Audio` p50s (`688.2 ms` mixed, `490.6 ms` `kn→en` in `evals/M35_LATENCY.md`; `502`/`730 ms` in `docs/LANG_MATRIX.md`); evening `/try` smoke recorded `0.28 cr`, `0` errors (`evals/SMOKE_DEC26_EVENING.md`).
- **Barge-in flag, real-phone runbook & known gaps (`e2fc9c1`, `a92aad7`, `c797485`, `f00fcd0`, `7d89587`):** `BARGEIN_DURING_PLAYBACK=0` stays off by default (speakerphone echo safety) and can be tested alongside `FRAGMENT_HOLD_ON_RESUME=1` via `docs/REAL_PHONE_TEST.md`; `docs/SUBMISSION.md` lists all three off-by-default flags/gaps (`BARGEIN_DURING_PLAYBACK`, `FRAGMENT_HOLD_ON_RESUME`, `TTS_PRONUNCIATION_DICT`).

## Findings
- **Console errors:** `0`
- **HTTP 4xx/5xx:** `0`
- **Horizontal overflow (`scrollWidth > innerWidth`):** `0` across all 6 pages (`390 == 390`).
- **Dead ends:** `0` (every subpage links back to `/`).
- **Tap targets `< 48 px` found:**
  1. `a.pill` (`← Back to Live Calls`) on `/autotalk` and `/memories` measured `144×24 px`.
  2. `<select>` controls (`langA`, `langB`, `voiceA`, `voiceB`) on `/` and `/autotalk` measured `45 px` tall (`3 px` under `48 px`).
  *(Note: `#cloneVoice` is a `24×24 px` visual checkbox inside a full-width `<label class="clone-opt">`, so its tap target is already full-row.)*

## Fixes applied (`web/style.css`)
- Added `min-height: 48px;` to `select, input[type="text"]` (`45 px → 48 px`).
- Added `a.pill { min-height: 48px; padding: .6rem .95rem; }` so interactive back-pill links on `/autotalk` and `/memories` meet `>= 48 px` height (`24 px → 48 px`) without changing non-interactive badge pills.

## Prove it in 2 minutes (no key needed)

Run the credit-safety, security, and elder-edge-case tests in one command (`0` Sarvam API calls; the `*_pw.py` browser tests auto-skip if Playwright is not installed):

```bash
python3 -m pytest -q \
  tests/test_room_branches.py tests/test_m253_listener_left_credits.py \
  tests/test_m255_ws_rest_fuzz.py tests/test_m256_all_endpoints_fuzz.py \
  tests/test_m257_path_traversal_and_key_leak.py tests/test_m258_security_headers_and_cookies.py \
  tests/test_ws_close_codes.py tests/test_access_lock.py tests/test_access_lock_call_ws.py \
  tests/test_seat_settings_reset_on_reconnect.py tests/test_m301_setup_error_frees_seat.py \
  tests/test_m302_idle_limit.py tests/test_m270_credit_cap.py \
  tests/test_m240_turn_cue_pw.py tests/test_m241_resume_audio_pw.py \
  tests/test_m248_reconnect_drop_pw.py tests/test_m252_elder_answers_first_pw.py \
  tests/test_two_browser_m198_pw.py
```

Observed output (with Playwright installed):

```text
........................................                                   [100%]
40 passed in 17.60s
```

What each file proves:
- `tests/test_room_branches.py`: own-voice toggle/fallback, mute gating, and audio dropped while alone in the room (`0` STT calls).
- `tests/test_m253_listener_left_credits.py`: departing listener cancels their TTS without bumping `barge_in_count`, clone prewarm skips when peer is absent, and cancelled turns cancel the 350 ms hedge.
- `tests/test_m255_ws_rest_fuzz.py`: WebSocket control handler and `POST /api/rooms` survive malformed JSON, wrong types, 1 MB text frames, odd/empty binary frames, and 500-ping bursts without 500s or STT/TTS calls.
- `tests/test_m256_all_endpoints_fuzz.py`: all 11 POST/DELETE routes in `server.py` return 4xx (never 500 or stack traces) on junk/100 KB inputs and unknown IDs.
- `tests/test_m257_path_traversal_and_key_leak.py`: path-traversal variants return 400/403/404 and no response leaks `SARVAM_API_KEY`, `ACCESS_KEY`, file paths, or tracebacks.
- `tests/test_m258_security_headers_and_cookies.py`: CSP (no `unsafe-eval`), `nosniff`, `Referrer-Policy`, `X-Frame-Options`, `Permissions-Policy`, `Cache-Control: no-store` on `/api/*`, and `HttpOnly`/`SameSite=Lax`/`Secure` on `ct_access`.
- `tests/test_ws_close_codes.py`: server closes missing rooms with `4404`, and the browser treats `1008`/`4000`/`4404` as final (no retry loop). The `4000` replaced-seat close itself is tested in `tests/test_ws_robustness.py`.
- `tests/test_access_lock.py`: `ACCESS_KEY` 403/cookie unlock, `&key=` forwarding on invites, and loopback health-check bypass.
- `tests/test_access_lock_call_ws.py`: with `ACCESS_KEY` set, a stranger without the key gets `403` on a real room's call page and live WebSocket.
- `tests/test_seat_settings_reset_on_reconnect.py`: a reload or second connection for a seat resets server-side `muted`, buffered audio, and toggles so a reconnecting page never stays silently muted.
- `tests/test_m301_setup_error_frees_seat.py`: a setup error in `handle_participant` frees the seat and schedules the empty-room grace close instead of leaking a room slot.
- `tests/test_m302_idle_limit.py`: an idle WebSocket sending zero frames still hits `max_call_seconds`, receives `limit_reached`, and frees its seat.
- `tests/test_m270_credit_cap.py`: `credit_cap()` / `check_budget()` stops eval scripts before over-cap LLM, STT, per-character translate, and REST/streaming TTS calls (including the automatic fallback).
- `tests/test_m240_turn_cue_pw.py`: speakerphone `waitTurn` cue during playback (hidden in `aec_only` headphones mode).
- `tests/test_m241_resume_audio_pw.py`: localized `#resumeAudioBtn` appears when mobile `AudioContext` stays suspended and resumes on tap.
- `tests/test_m248_reconnect_drop_pw.py`: failed reconnects stop cleanly after backoff with localized drop message + 48 px+ retry button (and immediate drop on `1008`).
- `tests/test_m252_elder_answers_first_pw.py`: elder answering first sees `waitingForJoin` with `0` mic frames streamed until the caller joins.
- `tests/test_two_browser_m198_pw.py`: end-to-end two-browser flows (consent/409/error split/clone fallback/drop flush, plus elder-first + speakerphone cue + speaker disconnect preserving the last sentence).
