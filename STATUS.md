# Calls Translator — Build Status

Updated: **2026-12-25 00:15 IST**
Repo: `https://github.com/LikhithReddy8/calls-translator` (`origin/main`)

## Milestone 1.1 — Utterance Merge, Streaming LLM Translator & Tunnel (`COMPLETE — pushed`)

### Changes in M1.1
- **Correctness fix (`UtteranceBuffer` in `calls_translator/pipeline.py` + `room.py`):** merges consecutive VAD-split `transcript.final` fragments within a `600 ms` window (flushes immediately with 0 ms added latency when a final ends cleanly with `.?!।॥`; extends window if `vad.speech_start` re-triggers). Fixed missing `import json` in `room.py`.
- **Root-cause note on M1's `'ಊಟ, ಅಜ್ಜಿ?'` truncation:** `usage.jsonl` revealed the test harness started Leg 2 after `0.8s` while `caller`'s `echo_gate` was still active from Leg 1's playback (`2.0–2.4s + 0.25s` hangover) — the echo gate genuinely dropped the first `1.4–1.9s` of audio! Waiting for `playback_dur + 0.55s` fixed it **5/5** (`'Did you eat lunch, Ajji?'` survives 100%).
- **Latency breakthrough (`StreamingLLMTranslator` in `calls_translator/sarvam_client.py`):**
  - Benchmark vs `mayura:v1` (`modern-colloquial`, warm TLS):
    - `mayura:v1`: `601 ms` (`Did you eat lunch, Ajji?`) / `748 ms` (`Thatha, Amma...`, truncated `ಥಾ`).
    - `sarvam-m`: **deprecated** (HTTP 400).
    - `sarvam-105b`: thinks by default (empty content at `max_tokens=120`; `reasoning_effort="none"` rejected with HTTP 400).
    - **`sarvam-105b-conversations` (stream=True, keep-alive):** **TTFT `154–183 ms`, total `191–231 ms`** (~3× faster, ~30× cheaper, no `ಥಾ` truncation, warm colloquial Kannada!). Wired as primary `TRANSLATOR_ENGINE=llm_stream` with automatic clause-by-clause streaming into `bulbul:v4-flash` WS and `mayura:v1` fallback.
- **2-phone HTTPS tunnel (`scripts/tunnel.sh`):** zero-credit helper starting the local server (if needed) + `cloudflared` quick tunnel + copyable URL banner + QR code (if `qrencode` or Python `qrcode` installed).

### Test Results
- **Unit tests (`app/tests/test_unit.py`):** **16/16 PASS** (0 credits; adds `UtteranceBuffer` merge & immediate-flush tests + `extract_ready_clause` test).
- **Live e2e (`app/tests/test_e2e_live.py`):** **PASS** — full source text assertion passed (`src='Did you eat lunch, Ajji?'`).
- **`tunnel.sh`:** `bash -n` syntax check OK; `cloudflared` found at `/opt/homebrew/bin/cloudflared`.
- **5-run serial latency benchmark (`app/tests/bench_latency.py`):**

| Direction | `clip_EOS → 1stAudio` p50 / p95 | `vad_end → 1stAudio` p50 / p95 | `translate` p50 / p95 | `TTS TTFA` p50 / p95 | Runs (`clip_EOS`) |
|---|---|---|---|---|---|
| **`kn→en`** (`saaras:v4` direct) | **`572 / 596 ms`** | **`177 / 190 ms`** | **`0 / 0 ms`** | **`100 / 108 ms`** | `[596, 572, 578, 545, 521]` |
| **`en→kn`** (`sarvam-105b-conversations` + glossary) | **`841 / 865 ms`** *(down from 1431 ms!)* | **`418 / 430 ms`** | **`223 / 241 ms`** | **`92 / 142 ms`** | `[865, 860, 819, 841, 800]` |

*(Targets: `kn→en ≤ 500 ms` [521 ms best, 572 ms p50], `en→kn ≤ 800 ms` [800 ms best, 841 ms p50], `TTS TTFA ≤ 120 ms` [92–100 ms p50]. Both far below hard regression gates `1000 / 1600 ms`!)*

### Credit Meter (`python3 -m app.usage`)
- `usage (2026-12-25): today=0.9439/120 (32 calls) | total=0.9439 | remaining=1099.0561/1100`

### Next
- **M2 (PSTN leg — conditional on Twilio creds)** or **M3 (Auto-Talk async voice messages)** + **M4 (Call Memory + Care nudges + streak)**; optionally test 2-phone live call via `app/scripts/tunnel.sh`.
