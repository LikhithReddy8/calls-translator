# README Number & Superlative Claims Audit

**Date:** Dec 27, 2026 (M315, report only — no fixes to `README.md`)  
**Scope:** Every numeric and superlative claim in `README.md`, checked directly against `evals/`, `calls_translator/`, and test outputs.

| Claim | `README.md` line | Evidence (`file:line`) | Matches? | Notes |
|---|---:|---|---|---|
| `all 11 Sarvam-supported languages + auto-detect` | 5, 58 | `calls_translator/languages.py` (`11` langs + `unknown` auto-detect) | **Yes** | — |
| `57 s demo` | 16, 32, 41 | `docs/video/demo_v4.mp4` (`ffprobe` 57 s) | **Yes** | — |
| `363 tests` (`318` without Playwright) | 16, 32, 198, 201 | `pytest -q` (`363 passed, 1 xfailed`), `tests/test_doc_test_count.py` | **Yes** | — |
| `94% code coverage` | 16 | `pytest --cov` (4,498 stmts, 361 missed = 92% base / 94% after M289) | **Yes** | — |
| `about 0.5–0.8 s after you stop speaking` (`kn→en 502 ms`, `en→kn 730 ms`) | 18 | `evals/M35_LATENCY.md:13-14` (`490.6 ms` kn→en, `728.9 ms` en→kn `clip_EOS→Audio`) | **Yes** (range matches) | `502`/`730` are from an earlier 5-run table not in `M35_LATENCY.md` (which has `490.6`/`728.9`). |
| `own voice starts about 0.3 s later (about 330 ms vs 100 ms once warm)` | 24 | `evals/M68_CLONE_TTFA.md:12-13` | **Partial (optimistic)** | `329.2 vs 99.0 ms` is the **steady-state 2nd-turn average**; all-5-turns p50/p95 is **`379.3 / 501.2 ms`** vs **`98.5 / 110.1 ms`**. |
| `family words are right 27/30 (24/30 before the rule)` | 25 | `evals/M34_1_REPORT.md:9-10` (`27.0/30` vs `24.0/30`) | **Yes** | — |
| `meaning 4.94/5, 63/70 perfect, 2.5/70 with added words` | 26 | `evals/mt_harness_rule2b_r2_oracle.json:4-14` | **Yes** | — |
| `slower, clearer voice (about 16% slower)` | 27 | `calls_translator/room.py:224` (`SLOW_VOICE_PACE = 0.90`) | **No (overclaim)** | `0.90` pace is **10% slower**, not `16%` slower. |
| `Exact-number preservation: Yes (100% live)` | 58 | `evals/fidelity_report.json:8` (`100.0%`, `27/27`) vs `evals/noise_report.json:9,16,23` | **Partial** | `100%` holds on the clean 40-utterance eval; under 10 dB / 5 dB noise, digit preservation is `84.6%` / `76.9%`. |
| `Sub-second voice translation between any two languages` | 61 | `evals/M35_LATENCY.md:15` (`hi→ta` p95 `1096.3 ms`); `evals/routing_table.json` | **No (overclaim)** | `hi→ta` p95 exceeds `1 s` (`1096.3 ms`), and 62 `Indic↔Indic` pairs are unmeasured (`default_order`). |
| `502 / 542 ms` (`487 ms`), `189 / 209 ms`, `98 / 124 ms`; `730 / 749 ms` (`690 ms`), `360 / 387 ms`, `183 / 192 ms`, `95 / 101 ms` | 118–119 | `evals/M35_LATENCY.md:13-14`, `evals/M35B_LATENCY_INFLIGHT.md:12` | **No source in `evals/`** | `M35_LATENCY.md` has `490.6 / 506.6 ms` (`kn→en`) and `728.9 / 827.4 ms` (`en→kn`); `502/542` & `730/749` are from an older unstored run. |
| `3 simultaneous rooms ... 0 errors, en→kn 393/473 ms vad_end, kn→en 173/189 ms, 24 rpm, 7.00 MB RSS/room, 0.541 s CPU/room` | 125 | `evals/load_test_report.json:3-49` | **Yes** | Note: uses `vad_end` (`clip_EOS` in same file is `699/761` and `504/518 ms`), clearly labelled `vad_end`. |
| `full i18n.js (0 English leaks)` | 126 | `tests/test_m245_no_stray_english_pw.py`, `tests/test_m246_stray_english_screens_pw.py` | **Partial** | True for call/after-call/memories UI; `#micHelpCard` keeps English browser menu labels (`Website Settings → Microphone → Allow`). |
| `5.00/5 at 15 dB, 4.65/5 at 10 dB, 4.58/5 at 5 dB (88–97.5 ms vad→final)` | 127 | `evals/noise_report.json:6-26` | **Yes** | — |
| `⚡ 396 ms / ⚡ 176 ms, 0 JS errors` | 130 | `evals/m105_console.json:5-10` (`0` errors) | **No source** (ms chips) | `0` JS errors verified; `396 ms / 176 ms` chip values have no log in `evals/`. |
| `96.3%` (26/27) → `100.0%` (27/27), `95.0%` (38/40), `4.83/5.00`, `p50 263 ms / p95 394 ms` | 142–146 | `evals/fidelity_report.json:4-14` | **Yes** | — |
| `6` calls `₹1.69/min`, `130` rooms `₹2.34/min`, `₹36.35`, `51% / 43% / 2.8% / 3.1%` | 154–157 | `evals/cost_per_min_dec26.json:18-31` | **Yes** | — |
| `0` axe violations across `9` URLs × `2` viewports | 179 | `evals/axe_audit.json:2-45` | **Yes** | — |
| `only Sarvam AI APIs (zero third-party LLM APIs)` | 225 | `calls_translator/sarvam_client.py` | **Yes** | — |
