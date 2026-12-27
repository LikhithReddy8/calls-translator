# README First-Screen Judge Review & Draft Top Section

**Date:** Dec 27, 2026 (M321, draft only — `README.md` untouched)

## (a) What a Busy Judge Learns in 60 Seconds Now (`README.md:1-40`)
- **Product & languages (`README.md:5`):** Two-way voice translation across all 11 Sarvam-supported languages + auto-detect, with bilingual captions, Auto-Talk, and Call Memory + Care Reminders.
- **Visuals (`README.md:7-14`):** Six mobile screenshots (Home, Kannada incoming, `en→kn`, `kn→en`, Call Memory, `/try`).
- **Quick try & proof (`README.md:16, 18, 31-35`):** `57 s` demo (`docs/video/demo_v4.mp4`), `366` tests / `94%` coverage, `/try` One-Laptop Judge Mode, and measured `clip_EOS→Audio` latency (`~0.5–0.8 s` for `en⇄kn`, `490.6 ms` / `728.9 ms` p50; `~0.8–0.9 s` for `hi⇄ta`, `773.6 ms` / `850.5 ms` p50; `evals/M35_LATENCY.md`).
- **Track & differentiators (`README.md:20, 24-27`):** Resolution 06 ("Call Family More"), own-voice cloning (`379.3 ms` vs `98.5 ms` p50 TTFA; `evals/M68_CLONE_TTFA.md`), Gemma 4 Indic↔Indic relation accuracy (`27/30` vs `24/30`; `evals/M34_1_REPORT.md`), `70`-sentence harness (`4.94/5`, `63/70` perfect; `evals/mt_harness_rule2b_r2_oracle.json`), `0.90×` slower voice, and `/privacy`.

## (b) What's Missing, Buried, or Duplicated on the First Screen
1. **Elder problem is missing from lines 1–20:** A judge doesn't see *why* this exists (flagship call translators miss Kannada/Telugu/Tamil and lock out keypad phones) until the comparison table at line 53.
2. **Resolution 06 is buried at line 20:** Appears below the 6-screenshot strip and two dense paragraphs.
3. **Duplicated quickstart (`lines 16` vs `31-35`):** Both blocks repeat the `57 s` demo, `366` tests, and `/try` instructions within 20 lines, pushing the clickable demo contact sheet (`line 43`) below the first screen.
4. **2-minute proof command & live-link note:** Line 32 calls it a "15-second" proof (actual: `40 passed in 18.92 s` with Playwright, `34 passed, 5 skipped in 6.73 s` without, via `bash scripts/judge_proof.sh`), and doesn't state up front that there is no public hosted link yet (local/tunnel run or zero-credit proof).

## (c) Draft Replacement for Top ~40 Lines (Sourced, No Hype)

```markdown
# Calls Translator

[![Tests](https://github.com/LikhithReddy8/calls-translator/actions/workflows/tests.yml/badge.svg)](https://github.com/LikhithReddy8/calls-translator/actions/workflows/tests.yml)

> **Resolution 06 — "Call Family More" (Sarvam Year-End Hackathon, Dec 25–29, 2026).**  
> Browser-link two-way voice translation for families who don't share a comfortable spoken language — across **all 11 Sarvam-supported languages + auto-detect**, with **elder-first Kannada/Indic UI**, **medicine & dose protection** (`27/27` clean, `evals/fidelity_report.json`), **Auto-Talk**, and **Call Memory + Care Reminders**. *(No hosted public URL; run locally in 30 s or verify with zero API credits below.)*

<p align="center">
  <img src="docs/screens/home_mobile.png" width="150" alt="Home screen">
  <img src="docs/screens/callee_incoming_mobile.png" width="150" alt="Incoming call screen (Kannada)">
  <img src="docs/screens/caller_mobile.png" width="150" alt="Caller screen (en→kn)">
  <img src="docs/screens/callee_mobile.png" width="150" alt="Callee screen (kn→en)">
  <img src="docs/screens/memory_mobile.png" width="150" alt="Call Memory & Care Reminders">
  <img src="docs/screens/try_mobile.png" width="150" alt="One-Laptop Judge Mode (/try)">
</p>

- **Zero-credit judge path (no `SARVAM_API_KEY` needed):** ▶ [Watch the 57 s demo](docs/video/demo_v4.mp4) (real app, live Sarvam output) · run `bash scripts/judge_proof.sh` (`40 passed in 18.92 s` with Playwright; `34 passed, 5 skipped in 6.73 s` without) · full suite: `366` tests, `94%` coverage ([`docs/COVERAGE.md`](docs/COVERAGE.md)).
- **Live one-laptop try (needs your `SARVAM_API_KEY`):** `pip install -r requirements.txt && cp .env.example .env && python3 -m calls_translator.server` → open **`http://localhost:8000/try`** → **Start session** → **▶ Play sample**.
- **Measured live turn-taking latency (`clip_EOS → 1st Audio`, [`evals/M35_LATENCY.md`](evals/M35_LATENCY.md)):** **about 0.5–0.8 s** for `en⇄kn` (`kn→en` **490.6 ms**, `en→kn` **728.9 ms** p50) and **about 0.8–0.9 s** for `hi⇄ta` (`ta→hi` **773.6 ms**, `hi→ta` **850.5 ms** p50).
- **Measured accuracy & cost:** `4.94/5` meaning, `63/70` perfect ([`evals/mt_harness_rule2b_r2_oracle.json`](evals/mt_harness_rule2b_r2_oracle.json)), `27/30` in-law family words (`24/30` before rule, [`evals/M34_1_REPORT.md`](evals/M34_1_REPORT.md)), `₹1.69/min` on calls `≥30 s` (`n=6`, [`evals/cost_per_min_dec26.json`](evals/cost_per_min_dec26.json)). Twilio keypad-phone (PSTN) adapter is built and mock-tested (awaits live `+91` creds).
```
