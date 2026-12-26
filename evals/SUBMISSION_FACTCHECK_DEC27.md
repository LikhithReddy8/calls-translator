# `docs/SUBMISSION.md` Fact-Check (M280, Dec 27, 2026)

| Claim in `docs/SUBMISSION.md` | Proof (`file:line`) | Status |
|---|---|---|
| **11** Sarvam languages + auto-detect | `calls_translator/languages.py` (`SUPPORTED_LANGUAGES`, `AUTO_DETECT`) | OK |
| `502 / 542 ms` `kn→en` (best `487 ms`), `730 / 749 ms` `en→kn` p50/p95 (`491` / `729 ms` in M35) | `README.md:118-119`, `evals/m35_latency.json` | OK |
| `490.6 ms` `clip_EOS→Audio`, `79.5 ms` `vad_end→stt_final`, `210.5 ms` LLM, `104.5 ms` TTS, `688.2 ms` mixed E2E | `evals/M35_LATENCY.md` | OK |
| `saaras:v4`, `sarvam-105b-conversations`, `mayura:v1` (`350 ms` hedge), `bulbul:v4-flash` / `bulbul:v3`, Token Factory (Gemma 4), Voice cloning WS, `/transliterate`, `PREMIUM_TTS_MODEL` | `calls_translator/sarvam_client.py`, `model_router.py`, `languages.py`, `transliterate.py`, `config.py` (all verified by `tests/test_submission_cites.py`) | OK |
| **120** i18n keys (`web/i18n.js`) | `web/i18n.js` (`en-IN` has **131** keys) | **STALE** (fixed → `131`) |
| **331 PASS** (`+1 xfail`) | `pytest -q` (`331 passed, 1 xfailed`), `tests/test_doc_test_count.py` | OK |
| **92%** coverage (`4,454` stmts) | `docs/COVERAGE.md:5-6` (`4,454` statements, `359` missed, `92%`) | OK |
| **0** `axe-core` violations (`9` URLs × `2` viewports) | `evals/axe_audit.json` (`total_violations: 0`, `18` entries) | OK |
| **48/110** measured routing pairs (`62` via `default_order`) | `evals/routing_table.json` (`48` routes), `calls_translator/model_router.py` | OK |
| **₹1.69 / min** (6 calls ≥30 s), **₹2.34 / min** (130 rooms), **3.1%** LLM (`₹1.12/₹36.35`), TTS `51%`, STT `43%` | `evals/cost_per_min_dec26.json`, `docs/COST_PER_MIN.md` | OK |
| **4 CI jobs** | `.github/workflows/tests.yml` defines **3** jobs (`pytest` with 3.11/3.13 matrix, `browser`, `docker`) | **STALE** (fixed → `3 CI jobs`) |
| Demo video `docs/video/demo_v4.mp4` (`57 s`, burnt-in English subtitles) | `docs/video/demo_v4.mp4`, `README.md:16,41` | OK |
| **6-way core matrix** (`375–698 ms`, `<700 ms`) & extended 6 langs + `kn⇄hi` (`184–505 ms`) | `docs/LANG_MATRIX.md` | OK |
| **Fidelity (40 utt.):** `96.3% → 100.0%` (`27/27`), `4.83 / 5.00` meaning | `docs/FIDELITY_EVAL.md` | OK |
| **First-word retention:** `1/3 → 3/3 (100%)` after pre-roll | `HANDOFF.md` (M16) | OK |
| **Noise eval (15/10/5 dB):** `5.00/5`, `4.65/5`, `4.58/5`, `0.112 ms/frame`, `−10.5 dB` / `−192.6 dB` | `docs/NOISE_EVAL.md`, `calls_translator/pipeline.py` | OK |
| **Load test (3 rooms / 6 legs):** `0` errors, `7.00 MB` RSS/room, `MAX_CONCURRENT_ROOMS=4` | `docs/LOAD_TEST.md` | OK |
| **MT harness (70 utt. × 2 runs):** `4.94 / 5`, `63 / 70` perfect, `2.5 / 70` added, `27 / 30` family words | `evals/mt_harness_rule2b_r2_oracle.json` | OK |
| **Security & privacy:** `secrets.token_urlsafe(12)`, `ct_owner`/`ct_access` cookies, `..` traversal block | `tests/test_share_ids.py`, `docs/SECURITY_REVIEW.md`, `tests/test_security_audit.py`, `tests/test_m257_path_traversal_and_key_leak.py` | OK |
| **Off-by-default flags:** `BARGEIN_DURING_PLAYBACK=0` (`103/130` frames), `FRAGMENT_HOLD_ON_RESUME=0`, `TTS_PRONUNCIATION_DICT=0` (`e45b533`) | `evals/M223_BARGEIN_REPRO.md`, `evals/M75_FRAGMENT_HOLD_AB.md`, `docs/proposals/PRONUNCIATION_DICT.md` | OK |
| **Competitor claims:** Apple (`0` Indian langs), Pixel (`hi` only), Samsung (`hi`/`gu`), TrueSay (`ta`, `te`, `kn`), TaiTalk (`70` langs) | External product pages (no in-repo proof file) | **UNPROVEN** |
| **`₹1,500` keypad phones** | General market figure (no in-repo proof file) | **UNPROVEN** |
| **Final `90–120 s` real-phone video cut** | Planned in `docs/VIDEO_SCRIPT.md` (not yet recorded) | **UNPROVEN** |


## Claude review (03:35 IST Dec 27)
- "3 CI jobs" was wrong: GitHub runs 4 jobs (`pytest (3.11)`, `pytest (3.13)`, `browser`, `docker`; the pytest matrix is 2 jobs). Restored to 4 with the job list.
- `/privacy?lang=` is only partly localized (summary only, see `evals/I18N_HARDCODED_DEC27.md`); wording now says "summary".
- `131` keys verified.
- Competitor language counts: sourced (Apple support, Pixel help, Samsung newsroom; from research/live_translation_sota.md); links added inline.
- "₹1,500 keypad phones": no source, changed to "basic keypad phones".
- Real-phone video: reworded as planned, not yet recorded.
