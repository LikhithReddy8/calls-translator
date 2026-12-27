# Docs & Demo Subtitles Claims Audit

**Date:** Dec 27, 2026 (M317, report only — no fixes)  
**Scope:** `docs/SUBMISSION.md`, `docs/PITCH.md`, `docs/deck/index.html`, `docs/JUDGE_WALKTHROUGH.md`, `docs/video/subs/demo.en.vtt`, and `docs/video/index.html` (excluding items already fixed in M316). Checked against `evals/`, `calls_translator/`, and `web/`.

## Flagged Claims (Mismatch / Stale / Better Than Stored Evidence / No Source in `evals/`)

| Doc & Line | Claim | Evidence (`file:line`) | Status | Notes |
|---|---|---|---|---|
| `docs/SUBMISSION.md:20, 84` | `131` i18n keys | `web/i18n.js` (`en-IN` object) | **Stale (understates)** | `web/i18n.js` now has **`136`** keys per locale (after `hintJoined`, `incomingNoName`, `atSubtitle`, `atFromLabel`, `atToLabel`). |
| `docs/SUBMISSION.md:28` | `bulbul:v4-flash` speaks back in `~95 ms TTFA` | `evals/M35_LATENCY.md:13-14,18`; `evals/M68_CLONE_TTFA.md:13` | **Slightly optimistic / unsourced** | `evals/M35_LATENCY.md` measures `99.0 ms` (`kn→en`), `108.0 ms` (`en→kn`), `104.5 ms` (`ALL 22 turns`); `evals/M68_CLONE_TTFA.md` measures `98.5 ms` p50. `95 ms` came from the unstored README table. |
| `docs/deck/index.html:201` | `95 ms` Warm TTS TTFA p50 | `evals/M35_LATENCY.md:13-14,18`; `evals/M68_CLONE_TTFA.md:13` | **Slightly optimistic / unsourced** | Same as above: stored `evals/` TTS TTFA p50 is `98.5–108.0 ms` (`99.0 ms` `kn→en`, `108.0 ms` `en→kn`). |
| `docs/SUBMISSION.md:78` | Noise — `10 dB SNR`: `100% semantic # (95 ms)` | `evals/noise_report.json:16-18` | **Different / unstored metric** | `evals/noise_report.json` records `num_pct: 84.6%` (`11/13` strict) and `vad_p50_ms: 95`; `"100% semantic #"` is not stored in `noise_report.json`. |
| `docs/SUBMISSION.md:10` | Tagline: `sub-second two-way voice translation for 11 Indian languages` | `evals/M35_LATENCY.md:15`; `evals/routing_table.json` | **Overclaim (unscoped)** | `hi→ta` `clip_EOS→Audio` p95 is `1096.3 ms` (`> 1 s`), and 62 `Indic↔Indic` pairs are unmeasured (`default_order`). |
| `docs/SUBMISSION.md:59, 80`; `docs/PITCH.md:60, 75`; `docs/deck/index.html:292` | `0.112 ms/frame` (`<0.14 ms/frame`), `−10.5 dB` / `−192.6 dB` | No JSON/log file in `evals/` | **No source in `evals/`** | `evals/M35_LATENCY.md:7` has `0.0 / 1.0 ms` total server/guard residual, and `calls_translator/pipeline.py` implements `LiveNoiseFilter`, but the `0.112 ms` / `−10.5 dB` / `−192.6 dB` microbenchmark is not stored in `evals/`. |
| `docs/SUBMISSION.md:76`; `docs/PITCH.md:60` | First-word retention `1/3 → 3/3 (100%)` | `HANDOFF.md` (M16 note only) | **No source in `evals/`** | No M16 JSON/MD report in `evals/`. |
| `docs/video/subs/demo.en.vtt:21` | `"Grandson hears it in English, under half a second later"` | `evals/M35_LATENCY.md:14` (`kn→en` p50 `490.6 ms`, p95 `506.6 ms`) | **Matches p50, borderline at p95** | Holds at p50 (`490.6 ms < 500 ms`), slightly over at p95 (`506.6 ms`). Note: `demo.en.vtt` is the 66 s v3 subtitle track. |

## Verified Clean (Sampled Key Claims)

| Doc & Line | Claim | Evidence (`file:line`) | Status |
|---|---|---|---|
| `docs/SUBMISSION.md:39, 47`; `docs/JUDGE_WALKTHROUGH.md:18` | `688.2 ms` mixed `clip_EOS` p50; `210.5 ms` translate p50; `79.5 ms` STT; `104.5 ms` TTFA | `evals/M35_LATENCY.md:18` | **Yes** |
| `docs/PITCH.md:42`; `docs/deck/index.html:178, 202` | `263 ms` p50 first-clause translate | `evals/fidelity_report.json:13` (`263.3 ms`) | **Yes** |
| `docs/SUBMISSION.md:70-71`; `docs/PITCH.md:50-51`; `docs/deck/index.html:199-200` | `490.6 / 506.6 ms` (`kn→en`), `728.9 / 827.4 ms` (`en→kn`) | `evals/M35_LATENCY.md:13-14` | **Yes** |
| `docs/deck/index.html:224-225`; `docs/PITCH.md:58, 60` | `95.0%` strict ASCII (`100%` semantic); `K07` `754 ms → 364 ms` | `evals/fidelity_report.json:12` (`95.0%`), `docs/FIDELITY_EVAL.md:38` | **Yes** |
| `docs/deck/index.html:292`; `docs/PITCH.md:75` | `27/30` family words, `63/70` perfect (`4.94/5`), `3` rooms `0` errors `7.00 MB`/room, `364` tests, `94%` coverage | `evals/M34_1_REPORT.md:10`, `evals/mt_harness_rule2b_r2_oracle.json:7,14`, `evals/load_test_report.json:23,46`, `pytest -q` | **Yes** |
| `docs/JUDGE_WALKTHROUGH.md:55-56` | `40 passed in 17.60 s` | `pytest -q` on 19 proof files | **Yes** |
| `docs/video/subs/demo.en.vtt:6` | `"no English on her screen"` (incoming screen) | `evals/NONCALL_PAGES_WALK_DEC27.md` (`05_elder_landing_kn.png`, `ascii_words: []`) | **Yes** |
| `docs/video/index.html` | `66 s` v3 multilingual player (`en`/`kn`/`hi`/`te`/`ta` tracks) | `docs/video/subs/demo.*.vtt` | **Yes** |
