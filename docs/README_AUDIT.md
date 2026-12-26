# M56 — `README.md` Fact Audit

Audited every claim in `README.md` against current code, evals, and tests (0 API calls, `README.md` untouched).

## Policy & Secret Scan
- **Beta TTS model ID:** `0` occurrences
- **`pro`:** `0` occurrences
- **Tunnel URLs (`trycloudflare` / `ngrok` / `loca.lt`):** `0` occurrences
- **Emails:** `0` occurrences

## Status Summary
- **VERIFIED:** `24`
- **STALE:** `3`
- **WRONG:** `2`
- **UNPROVEN:** `2`

## Claim-by-Claim Table

| Claim | Line | Source `file:line` | Status | Suggested exact fix text |
|---|---:|---|---|---|
| All 11 Sarvam-supported languages + auto-detect (`en`, `kn`, `hi`, `te`, `ta`, `ml`, `mr`, `bn`, `gu`, `pa`, `od`) | 3, 55 | `calls_translator/languages.py:13-131`, `docs/LANG_MATRIX.md:3` | VERIFIED | — |
| `docs/screens/*.png` (6 screenshots) | 6–11 | `docs/screens/` (all 6 files exist) | VERIFIED | — |
| `kn→en` 502/542 ms p50/p95 (best 487 ms, `vad_end` 189/209 ms, TTFA 98/124 ms) | 14, 112 | `docs/PITCH.md:47`, `docs/LANG_MATRIX.md:32` | VERIFIED | — |
| `en→kn` 730/749 ms p50/p95 (best 690 ms, `vad_end` 360/387 ms, translate 183/192 ms, TTFA 95/101 ms) | 14, 113 | `docs/PITCH.md:48`, `docs/COST_PER_MIN.md:27` | VERIFIED | — |
| Per-person own-voice cloning opt-in, mid-call toggle, deleted at hang-up, gender-matched fallback voices | 20, 166 | `calls_translator/room.py:214-260`, `calls_translator/languages.py:133-147` | VERIFIED | — |
| "Between Indian languages that's Gemma 4 on Sarvam Token Factory" / `Gemma 4 on Token Factory (Indian↔Indian)` / `Translation between two Indian languages` | 21, 83, 165 | `calls_translator/model_router.py:46-96`, `evals/routing_table.json` (`en-IN>od-IN` and other `en↔Indic` routes also pick `gemma4`; `ta>hi`, `te>ta`, `mr>gu` pick `105b`) | WRONG | Replace `(Indian↔Indian)` with `(measured per direction; e.g. Indic↔Indic + en→od)` and update lines 21 & 165 to say the router sends most Indic↔Indic and measured `en↔Indic` wins (like `en→od`) to Gemma 4. |
| On 30 in-law sentences, exact word match `27/30` (`24/30` before rule) | 21 | `evals/mt_harness_rule2b_r2_oracle.json` (`inlaw_rel_ok_mean: 27.0`) | VERIFIED | — |
| "If a model errors, the same sentence moves to the next model; a model that turns slow sits out for a minute." | 21 | `calls_translator/model_router.py:10-12, 66` (`max_errors=2` in `60s`, `slow_ms=900`, `cooldown_s=60.0`) | VERIFIED | — |
| 70-sentence harness, 2-run avg: `meaning 4.94/5`, `2.5/70` added words | 22 | `evals/mt_harness_rule2b_r2_oracle.json` (`mean_meaning: 4.94`, `added_content_n: 2.5`) | VERIFIED | — |
| 70-sentence harness, 2-run avg: `65/70 perfect` | 22 | `evals/mt_harness_rule2b_r2_oracle.json` (`perfect_5_n: 63.0`) | STALE | Change `65/70 perfect` to `63/70 perfect` (after M34.1 strict relation-oracle grading). |
| Slower voice (~16% slower) with bigger captions + "Show in English letters" + `/privacy` + delete own memories/messages | 23 | `calls_translator/room.py:214` (`SLOW_VOICE_PACE = 0.90`), `web/privacy.html`, `calls_translator/server.py` | VERIFIED | — |
| `/try` judge mode instructions (`Start session`, `▶ Play sample (English / Kannada)`, `⚡ ms`) | 28 | `web/try.html`, `calls_translator/server.py` | VERIFIED | — |
| `162` unit/mock tests | 30, 182 | `python3 -m pytest -q` (`162 passed`) | VERIFIED | — |
| `57 s` demo video `docs/video/demo_v4.mp4` + `demo_v4_sheet.png` + `demo_draft.mp4` + `docs/video/index.html` + `demo_multilang.mp4` | 30, 37 | `ffprobe docs/video/demo_v4.mp4` (`56.64 s`), `docs/video/*` | VERIFIED | — |
| Twilio keypad-phone (PSTN) adapter built + mock-tested | 31, 52, 55 | `calls_translator/twilio_bridge.py:1-150`, `tests/test_twilio_mock.py:1-140` | VERIFIED | — |
| Supporting docs (`docs/SUBMISSION.md`, `docs/deck/index.html`, `docs/VIDEO_SCRIPT.md`) | 41 | All 3 files exist on disk | VERIFIED | — |
| Competitor comparison table (Apple / Samsung / Pixel / TrueSay / TaiTalk) | 47–51 | External competitor claims (no in-repo verification artifact) | UNPROVEN | Add `(as of Dec 2026, from public product docs)` in the section note or keep as product positioning. |
| Mermaid: `Echo Gate (mute + 250ms hangover)` | 73, 122 | `calls_translator/config.py:88` (`ECHO_HANGOVER_MS=250`), `calls_translator/room.py:111` | VERIFIED | — |
| Mermaid: `subgraph SARVAM["Sarvam AI Stack (4 products)"]` | 79 | `README.md:80-86` lists 6 nodes (`saaras:v4`, `sarvam-105b-conversations`, `Gemma 4`, `Voice cloning WS`, `mayura:v1`, `bulbul:v4-flash`); table at 159–167 lists 7 | WRONG | Change `"Sarvam AI Stack (4 products)"` to `"Sarvam AI Stack"` (or `"Sarvam AI Stack (6–7 endpoints)"`). |
| Mermaid: `saaras:v4 WS ... 200ms VAD`, `350ms hedge`, `bulbul:v4-flash WS` | 80–86 | `calls_translator/config.py:87` (`200`), `calls_translator/sarvam_client.py:534` (`hedge_ms=350`) | VERIFIED | — |
| `bulbul:v3` fallback on `ml` / `od` and female `ta`/`pa` voices (`ml` 190 ms, `od` 180 ms TTFA; `mr→en` 190 ms `vad_end`; `en→pa` 412 ms `vad_end`) | 118, 164 | `calls_translator/languages.py:140-146`, `docs/LANG_MATRIX.md:10-20` | VERIFIED | — |
| Concurrency load test: 3 rooms, 0 `1003`/`429`, `en→kn` 393/473 ms, `kn→en` 173/189 ms, `24 rpm`, `7.00 MB/room`, `0.541 s/room`, `MAX_CONCURRENT_ROOMS=4` | 119 | `docs/LOAD_TEST.md:15-57`, `calls_translator/config.py:102` | VERIFIED | — |
| Elderly pause test (`500 ms` + `800 ms` gaps, 3 fragments -> 1 turn) & 15 dB fan/traffic noise | 116–117 | `docs/NOISE_EVAL.md:11`, `calls_translator/room.py` | VERIFIED | — |
| Noisy-home benchmark: `5.00/5` @ 15 dB, `4.65/5` @ 10 dB, `4.58/5` @ 5 dB, `88–97.5 ms` `vad→final` | 121 | `docs/NOISE_EVAL.md:11-14` (`88.0–97.5 ms` `vad→final`; note README says `84–97 ms`) | STALE | Change `84–97 ms` to `88–97.5 ms` to match `docs/NOISE_EVAL.md`. |
| Prompt-injection XML `<source_text>` test (`232 ms`) | 123 | `calls_translator/sarvam_client.py:327-348` (`<source_text>` guard verified; `232 ms` figure has no committed eval artifact) | UNPROVEN | Keep the `<source_text>` guard claim and drop or cite the `232 ms` figure if not in `evals/`. |
| Two-Chrome Playwright E2E (`⚡ 396 ms` / `⚡ 176 ms`, 0 JS errors) | 124 | `tests/test_browser_mobile_net.py:4, 120` | VERIFIED | — |
| 40-utterance fidelity eval (`96.3%` -> `100.0%` 27/27, `95.0%` 38/40, `4.83/5.00`, `p50 263 / p95 394 ms`) | 132–140 | `docs/FIDELITY_EVAL.md:11-18`, `docs/COST_PER_MIN.md:27` | VERIFIED | — |
| Cost per minute: `₹2.05 / min` (2 rooms, ~1.03 min, ~₹10.25/5m), `₹2.29 / min` (22 rooms, 3.56 min, ₹8.17), shares `47.5% / 43.6% / 7.1% / 1.8%` | 146–151 | `docs/COST_PER_MIN.md:11-26` | VERIFIED | — |
| `Run Locally & Test` commands (`venv`, `requirements.txt`, `requirements-dev.txt`, `.env.example`, `pytest`, `mt_harness.py`, `demo`, `usage --cost`) | 173–201 | `requirements.txt`, `requirements-dev.txt`, `.env.example`, `scripts/mt_harness.py`, `calls_translator/demo.py`, `calls_translator/usage.py` | VERIFIED | — |
| `mt_harness.py` note: `~0.8 credits` | 188 | `README.md:188` (current 70-item harness with `--judge-cache` / 1 repeat is ~0.5–0.8 cr; `evals/mt_harness_ph_off.json` exists) | STALE | Clarify `~0.5–0.8 credits` (varies with `--judge-cache`). |
| Safeguards: 3-min max call (`180s`), 20 calls/day, per-IP limit (`60 req/min`, `10 calls/IP/day`), `DEMO_DISABLED=1` | 206 | `calls_translator/config.py:78, 94-97` | VERIFIED | — |

## Claude review (Dec 26 00:20)
- Routing finding corrected: with the clear-win rule (+0.3 meaning or 2 fewer additions, n>=12) the live router deviates from the defaults ONLY for en-IN>od-IN (gemma4). ta>hi, te>ta, mr>gu stay on gemma4. README now says "Indian↔Indian, en→od".
- Applied: 63/70 perfect, mermaid title, noise 88–97.5 ms, dropped unproven 232 ms, competitor date note, harness ~0.5–0.8 cr.
