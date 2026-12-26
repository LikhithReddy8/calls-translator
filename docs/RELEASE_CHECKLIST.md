# Release checklist: Calls Translator

Status as of Dec 26, 2026, 07:05 IST (`287 passed, 1 xfailed`, `92%` coverage, CI green). ✅ = done and tested, ⬜ = still to do.

## Security and privacy
- ✅ **Private access lock:** set `ACCESS_KEY` and only devices that opened `/?key=…` once can use the app (30-day HttpOnly cookie, the key is removed from the URL). Requests from the same machine are exempt.
- ✅ **Per-device data:** Auto-Talk messages, memories, reminders and streaks are scoped to the device that created them.
- ✅ **Cost limits:** calls per day, per-IP limits, a kill switch, max 4 live calls at once, and input size caps on text and audio. Unused calls free their slot after 3 minutes.
- ✅ **Browser security headers:**
  - a Content-Security-Policy (no off-site scripts, can't be embedded in other sites);
  - `Referrer-Policy: no-referrer`, so the private link never leaks to other sites;
  - microphone allowed only on this site, and camera and location blocked;
  - HSTS on HTTPS.
- ✅ **Prompt-injection guard:** speech is wrapped and treated only as text to translate, never as instructions.
- ✅ **No secrets in the repo:** keys are only in a `chmod 600` env file, and every push is scanned across the full git history.
- ✅ **No HTML injection:** user and model text is always inserted as text, not HTML.
- ✅ **Pinned dependencies** (`requirements.txt`).

## Voice cloning (own-voice calls)
- ✅ **Each person says yes on their own screen.** The setup choice only *offers* own-voice translation. When they join, each person is asked "Speak your translation in your own voice?" and nothing of their voice is collected until they tap Yes.
- ✅ **Either person can turn it off** during a call ("Don't use my voice"). Both people see when a cloned voice is in use.
- ✅ **Voice samples stay in memory only** and are deleted when the call ends. Nothing is written to disk.
- ✅ **A person's voice is cloned only from their own microphone**, never from the other person's audio.
- ✅ **Falls back to a gender-matched voice** if cloning fails.
- ✅ **Listeners always see an "AI voice" label** (localized in all 11 languages; switches to "AI copy of their voice" when own-voice cloning is active) on live calls, Auto-Talk audio, and saved voice recaps (`web/i18n.js`, `web/call.html`, `web/autotalk.html`, `web/memory.html`).
- ⬜ AI-audio watermark check for shared cloned-voice recordings: Sarvam's public docs (docs.sarvam.ai, checked Dec 26) list no detection API, so this waits for one. Listeners already see the AI-voice label.

## Quality
- ✅ Tested: number and dose guard, unit guard, script-purity guard, Kannada numbers spoken as words, tablet names kept in English.
- ✅ The translator follows general rules instead of word lists: faithful with no additions, the same family relation, names kept, the same politeness, everyday words, and the speaker's gender in verb forms.
- ✅ **A/B harness** (`scripts/mt_harness.py`): every translation change is measured on 70 sentences before it ships.
- ✅ **Best model per language, chosen live** (`calls_translator/model_router.py`):
  - each direction uses the model the harness measured best (Gemma 4 on Token Factory for Indian↔Indian + en→od, 27/30 exact family-word matches vs 24/30 before rule B);
  - a model that errors twice in a minute or slows past 900 ms sits out for 60 s, and the sentence fails over to the next model instead of dropping;
  - a direction only moves off the default on a clear win measured on 12+ items (a 6-item table once flipped two routes that then added words);
  - `/api/status` shows each model's live latency and whether it is benched.
- ✅ **The LLM sees the real words.** The old placeholder codes made it misread sentences ("அம்மா சாப்பிட்டாங்க" became "They took Amma"); without them the harness scored better on every metric.
- ⬜ 3/30 in-law misses remain (the Kannada→Hindi sound-alike slip is fixed by rule B, 27/30 exact; see `docs/FEEDBACK.md` #16).
- ⬜ Run a real-voice test with the user's family (not synthetic voices).

## Hosting (before a public release)
- ⬜ Move from the Mac plus quick tunnel to an always-on server in India (low latency), with a named domain and HTTPS.
- ⬜ Rotate `ACCESS_KEY` and the Sarvam key before going public. Use a separate key with its own spending cap for the public demo.
- ✅ **Monitoring:** `scripts/watchdog.py` polls `/api/status` (default 60 s) and alerts on low remaining credits, daily budget overshoot, freeze/kill-switch, unreachable server, or >10% error/fallback rate over the last 50 turns (`turn_health`); optional `--email` via `SMTP_*` env vars.
- ✅ Privacy page (`/privacy`, linked from the home and call screens): what's sent to Sarvam, what's kept and where, cookies, and how to delete it. Each statement was checked against the code.
- ✅ **Delete your own saved data:** each memory (with its reminders and voice recap) and each Auto-Talk message has a Delete button; only the device that saved it can delete it (others get a plain 404).

## Release hardening & verification (M43–M48)
- ✅ **WebSocket hardening:** malformed JSON, unknown control types, wrong field types, >1 MB frames, pre-join/odd-byte binary frames, rapid join/leave x50, and duplicate role joins handled cleanly without crashing (`tests/test_ws_robustness.py`).
- ✅ **Per-IP rate limits (60 req/min):** in-memory token bucket on `/api/*` and `/ws` join, with `X-Forwarded-For` trusted only from `127.0.0.1` (`tests/test_limits.py`).
- ✅ **Oversized body `413` fix:** voice-message and memory endpoints cleanly return `413` on oversized uploads instead of a generic `400` (`tests/test_limits.py`).
- ✅ **Elderly accessibility (`a11y`) audit:** `axe-core` 4.10.2 WCAG 2 A/AA audit of all 6 pages plus the Kannada callee, memories, and privacy views (9 URLs) at 390 px and 1280 px (`0` violations, re-run Dec 26 14:23 after the M200/M201 localisation; `scripts/axe_audit.py`, `evals/axe_audit.json`), `aria-live` on captions/own-voice prompt, `>=48 px` tap targets (`tests/test_a11y_static.py`, `tests/test_m23_callee_a11y_pw.py`).
- ✅ **Soak test & leak fixes:** simulated 10-min call (200 turns) + 20 short calls (`2.43 s` wall); asyncio tasks (`1→6→1`), open TTS streams (`0→4→0`), rooms (`0→1→0`), and `spec_inflight` (`0`) all return to baseline (`tests/test_soak.py`, `evals/M47_SOAK.md`).
- ✅ **Post-refactor live smoke:** 2 real calls (`en-IN⇄kn-IN`, `hi-IN⇄ta-IN`), `4/4` turns ok, Roman + slow voice ok, memory saved, `0` errors, `0.51` cr (`evals/M48_SMOKE.md`).

## Release verification & polish (M50–M61)
- ✅ **Fair medicine STT rescore (M50):** offline native-script + Latin oracle (`evals/m46_oracle.json`, `evals/M46_STT_BIAS.md`).
- ✅ **In-law prompt experiment (M51):** tested English disambiguation rule and reverted cleanly when accuracy dropped (`evals/M51_REPORT.md`).
- ✅ **Code hygiene (M52):** `ruff` and `pyflakes` at `0` issues across `calls_translator/` and `scripts/`; `0` `TODO`/`FIXME` left.
- ✅ **Python 3.13+ audio codec (M53):** pure-Python G.711 μ-law & PCM16 resampler replacing removed `audioop` (`calls_translator/audio_codec.py`, `tests/test_audio_codec.py`).
- ✅ **Fresh-clone & Docker check (M54):** clean venv + Docker `/api/languages` verified (`docs/RUN_NOTES.md`, `requirements-dev.txt`, `tests/conftest.py`).
- ✅ **Mobile judge walk-through (M55):** `390×844` Playwright pass across all pages (`0` console/HTTP errors, `0` overflow, `>=48 px` back pills & selects; `docs/JUDGE_WALKTHROUGH.md`).
- ✅ **Docs fact audit & sync (M56–M57):** audited `README.md` (`docs/README_AUDIT.md`) and synced `SUBMISSION.md`, `deck/index.html`, `VIDEO_SCRIPT.md`, `STATUS.md`, and `MORNING.md`.
- ✅ **Slow 3G web performance (M58):** gzip + `ETag` + `Cache-Control` cut Slow 3G payload `-68%` on `/` and `-72%` on `/call` while keeping media `Range` requests intact (`tests/test_static_caching.py`, `docs/PERF_SLOW3G.md`).
- ✅ **Network-drop reconnect & i18n (M59–M60):** immediate `online` retry + localized connection-lost rejoin UI across all 11 languages (`tests/test_reconnect_pw.py`, `tests/test_i18n_keys.py`).
- ✅ **Security self-review (M61):** Bandit + manual audit (`SHA-256` ETag, cookie preservation, recap ID check, 96-bit share IDs, no path traversal or key leaks; `docs/SECURITY_REVIEW.md`, `tests/test_security_audit.py`).

## Overnight hardening (M65–M108)
- ✅ **Coverage & suite (M92–M180):** `91%` total no-PW (`4,276` stmts, `369` missed; `92%` w/ Playwright, every module `>=85%`) across `250` tests (+`1` xfail) (`docs/COVERAGE.md`).
- ✅ **Static/gzip 500 fix & bad-body/WS hardening (M105–M108):** fixed `/sw.js` & `/manifest.json` 500 (`4ed7a2a`, `12/12` page check clean), non-object JSON → `400` (`80d8d6b`), WS wrong-type/null type → `0` tracebacks (`tests/test_all_routes_ok.py`, `tests/test_api_bad_bodies.py`, `tests/test_ws_robustness.py`).
- ✅ **Dose/script & doc-drift guards (M65–M66, M77–M91):** `mg`/`ml` prefix audit, Devanagari `ऩ`/`ऱ`/`ऴ` normaliser, plus automated checks for README numbers, test count, walkthrough `#id`s, and `SUBMISSION.md` `file:line` cites.
- ✅ **CI on GitHub Actions (M124–M125):** [![Tests](https://github.com/LikhithReddy8/calls-translator/actions/workflows/tests.yml/badge.svg)](https://github.com/LikhithReddy8/calls-translator/actions/workflows/tests.yml) runs on every push/PR to `main` (Python 3.11 + 3.13, `checkout@v6` + `setup-python@v6`; 1 test skipped on 3.13 by design for removed `audioop` comparison).
