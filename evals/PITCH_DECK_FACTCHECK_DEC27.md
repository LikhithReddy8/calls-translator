# `docs/PITCH.md` & `docs/deck/index.html` Fact-Check (M281, Dec 27, 2026)

| Claim (`PITCH.md` / `deck/index.html`) | Proof (`file:line`) | Status |
|---|---|---|
| **11** Sarvam-supported languages + auto-detect | `calls_translator/languages.py` (`SUPPORTED_LANGUAGES`, `AUTO_DETECT`) | OK |
| `~0.2–0.7 s` (`kn→en` `502/542 ms`, `en→kn` `730/749 ms` down from `1431 ms`, `vad_end` `189 ms`, TTS `95–101 ms` / `98 ms`, LLM `263 ms` first clause) | `README.md:118-119`, `docs/LANG_MATRIX.md`, `evals/M35_LATENCY.md` | OK |
| Core 6-way `<700 ms` (`ta→en` `375`, `hi→en` `403`, `te→en` `442`, `en→te` `686`, `en→hi` `687`, `en→ta` `698`), extended 6 langs + `kn⇄hi` `184–505 ms` | `docs/LANG_MATRIX.md` | OK |
| **Apple** (`0` Indian langs), **Samsung** (`hi`, `gu`), **Pixel** (`hi` only) | `../research/live_translation_sota.md:23-26` (Apple Support, Samsung Newsroom, Pixel Help URLs) | OK |
| **TrueSay** (`ta`, `te`, `kn` browser link) & **TaiTalk** (`70` langs incl. `kn`, `ta`, `te`, app-to-app) | Not in `../research/live_translation_sota.md` | **UNPROVEN** |
| **Demo video v4:** `docs/video/demo_v4.mp4` (`57 s`, burnt-in subtitles) | `docs/video/demo_v4.mp4`, `README.md:16,41` | OK |
| **Sarvam stack:** `saaras:v4`, `sarvam-105b-conversations`, `mayura:v1` (`350 ms` hedge), `bulbul:v4-flash` / `bulbul:v3`, Token Factory (Gemma 4), Voice cloning WS, `/transliterate`, Sarvam's latest TTS model (`PREMIUM_TTS_MODEL`) | `calls_translator/sarvam_client.py`, `model_router.py`, `languages.py`, `transliterate.py`, `config.py` | OK |
| **Fidelity (40 utt., `41/60` calls):** `96.3% → 100.0%` numbers (`N08` rescued), `95.0%` strict ASCII (`100%` semantic), `4.83/5` (`35×5`, `3×4`, `2×3`), `K07` `754 → 364 ms` | `docs/FIDELITY_EVAL.md` | OK |
| **Guards & DSP:** `LiveNoiseFilter` (`0.112 ms/frame`, `5.00/4.65/4.58` at `15/10/5 dB`), `600 ms` pre-roll (`1/3→3/3`), `BargeInGuard` (`300 ms` grace, `≥2` words or `≥400 ms`) | `docs/NOISE_EVAL.md`, `calls_translator/pipeline.py`, `HANDOFF.md` (M16) | OK |
| **Unit economics:** `₹1.69/min` (`6` calls `≥30s`, `~₹8.45/5-min`), `₹2.34/min` (`130` rooms), `3.1%` LLM (`₹1.12/₹36.35`), TTS `51%`, STT `43%`, `mayura:v1` `2.8%`, `~₹99` of `₹1,100` by Dec 26 | `evals/cost_per_min_dec26.json`, `docs/COST_PER_MIN.md`, `calls_translator/usage.py:30` | OK |
| **Limits & Twilio:** `3-min` max call, `20` calls/day, `60/min` per-IP limit, `DEMO_DISABLED=1`, `500-char`/`60-s` Auto-Talk caps, `twilio_bridge.py` (`8 kHz ↔ 16 kHz`) | `calls_translator/config.py:78,101-104`, `calls_translator/twilio_bridge.py`, `tests/test_limits.py` | OK |
| **Load, tests, coverage, CI, MT harness:** `3` rooms (`0` errors, `7.00 MB` RSS/room, `MAX_CONCURRENT_ROOMS=4`), `331` tests, `92%` coverage, CI (`3.11`/`3.13`, Chromium, Docker = 4 jobs), `27/30` family words, `63/70` perfect (`4.94/5`) | `docs/LOAD_TEST.md`, `docs/COVERAGE.md`, `.github/workflows/tests.yml`, `evals/mt_harness_rule2b_r2_oracle.json`, `pytest -q` | OK |


## Claude review (Dec 27)
- TrueSay: official site lists Tamil, Telugu, Kannada; other side joins by browser link (https://truesayai.com/). Verified.
- TaiTalk: Google Play listing says 70 languages incl. Kannada/Tamil/Telugu, calls between two TaiTalk users (https://play.google.com/store/apps/details?id=com.taitalk.app). Verified.
- Sources added under the PITCH.md competitor table.
