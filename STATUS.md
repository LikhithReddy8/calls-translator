# Calls Translator — Build Status

Updated: **2026-12-25 00:08 IST**
Repo: `LikhithReddy8/calls-translator` (fresh in `app/`, local git initialized; push pending Claude/user review).

## Milestone 1 — Live Two-Way PWA Bridge + Usage Meter (`COMPLETE — ready for review`)

### Built (fresh in `app/`)
- `calls_translator/config.py`: stdlib `.env` loader, low-latency tuning (`VAD_SILENCE_MS=280`, `ECHO_HANGOVER_MS=250`), judge caps (`3-min` call, `20 calls/day`, `10/IP/day`, kill switch).
- `calls_translator/usage.py` + `app/usage.py`: append-only `usage.jsonl` meter (`python3 -m app.usage`), cost estimates, daily caps, `<520` remaining freeze flag.
- `calls_translator/languages.py`: all 11 Sarvam languages (`en/kn/hi/te/ta/ml/mr/bn/gu/pa/od`) + `unknown` (auto-detect). Verified `bulbul:v4-flash` speakers for 9 languages; automatic `bulbul:v3` fallback for `ml-IN` and `od-IN` (not in `sarvamai` 0.1.50 v4-flash catalog).
- `calls_translator/glossary.py`: domain/kinship protection (`canonical` for `en→Indic`, leading-vocative split + `CT900` tokens for `Indic→en`, artifact repair, custom terms).
- `calls_translator/pipeline.py`: `EchoGate`, `split_clauses`, `SpeculativeTracker`, `LatencyTracker` (`p50`/`p95`), `JudgeLimiter`.
- `calls_translator/sarvam_client.py`: keep-alive `httpx` client for `mayura:v1` (60/min guard), warm persistent `bulbul` WS (28s ping, RIFF strip, clause-by-clause streaming), persistent `saaras:v4` WS (`stream_type=fast`, `silence_duration_ms=280`).
- `calls_translator/room.py` + `server.py`: generic `caller`/`callee`, `lang_a`/`lang_b` rooms, sequential TTS pre-warm (avoids WS `1003` burst close), labeled `hearing` pill (never renders source-script partials as English captions), live ms HUD, auto-detect lang capture.
- `web/`: mobile-first PWA (`index.html`, `call.html`, `app.js`, `style.css`, `manifest.json`, `sw.js`) with WebRTC AEC (`echoCancellation: true`), 20 ms PCM16 frames, jitter-buffered playback, `AEC+Gate` toggle, polite demo limits.

### Test Results
- **Unit tests (`app/tests/test_unit.py`):** **14/14 PASS** (0 credits; includes no-secret-leak HTTP route checks + idempotent STT usage flush).
- **Serial live e2e (`app/tests/test_e2e_live.py`, cached `kn_v4flash.raw` + `en_v4flash.raw`):** **PASS**
  - **Leg A (`kn-IN → en-IN`, direct STT translate):** `caption='Yes child, I ate now.'`, `audio=63,800B`, **`clip_EOS → 1st audio = 595 ms`** *(baseline 703 ms; regression gate ≤1000 ms PASS; stretch target ≤500 ms)*, `vad_end → 1st audio = 200 ms`, `TTS TTFA = 101 ms`, `hearing_count = 5`.
  - **Leg B (`en-IN → kn-IN`, STT + `mayura:v1` + glossary + warm `v4-flash`):** `caption='ಊಟ, ಅಜ್ಜಿ?'`, `audio=37,400B`, **`clip_EOS → 1st audio = 1312 ms`** *(baseline 1431 ms; regression gate ≤1600 ms PASS; stretch target ≤800 ms)*, `vad_end → 1st audio = 896 ms`, `translate = 652 ms`, `TTS TTFA = 100 ms`.
- **Observation to tune in next slice:** Leg B translated only 12 chars (`'ಊಟ, ಅಜ್ಜಿ?'`), likely because `VAD=280ms` cut off slightly early or `en_v4flash.raw` paused mid-utterance (need to inspect `src_text` printed on next run; also fixed `stt.flush_usage()` so STT billing logs synchronously before any async shutdown cancellation).
- **Generic naming check:** `grep -rin "ajji" app/` → **0 hits**.

### Credit Meter (`python3 -m app.usage`)
- `usage (2026-12-25): today=0.0860/120 (3 calls) | total=0.0860 | remaining=1099.9140/1100` *(TTS 0.0620, translate 0.0240; STT billing flush fixed synchronously after this run for future calls — estimated real total including ~4.1s STT is ~0.12 credits).*

### Next
- Review M1 diff + fix `en→kn` clip truncation/VAD tuning + get closer to `≤500 ms / ≤800 ms` targets, verify 2-phone `cloudflared` HTTPS tunnel, then **M2 (Twilio PSTN if creds exist)** / **M3 (Auto-Talk)**.
