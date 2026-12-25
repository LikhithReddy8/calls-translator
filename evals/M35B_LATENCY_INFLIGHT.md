# M35 — End-to-End Live Latency Audit (Current Code, Real Audio)

- **Runs:** `5` real-time turns per direction inside 1 warmed `CallRoom` WebSocket session per direction.
- **Credits spent:** `0.9933` cr (hard cap `1.50` cr).
- **Config:** `vad_silence_ms=200`, `echo_hangover_ms=250`, `enable_speculative=True`, `enable_clause_tts=True`.
- **No `calls_translator/*.py` edits made.**

## Per-Stage Latency Table (p50 / p95 ms)

| Direction | Path | `clip_EOS→Audio` | `vad_end→Audio` | VAD lag (`clip−vad`) | STT final | Translate 1st clause | TTS TTFA | Residual | Spec hits |
| :--- | :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| `en-IN->kn-IN` | 105b stream | **717.7 / 730.0** | 430.0 / 447.0 | 277.2 / 300.0 | 90.0 / 95.0 | 220.0 / 248.0 | 115.0 / 125.0 | 0.0 / 6.0 | 0/5 |
| `hi-IN->ta-IN` | gemma4 /v2 | **753.8 / 760.0** | 352.0 / 361.0 | 401.8 / 404.5 | 93.0 / 100.0 | 243.0 / 255.0 | 107.0 / 110.0 | -91.0 / -84.0 | 2/2 |
| **ALL (7 turns)** | mixed | **718.7 / 760.0** | 422.0 / 447.0 | 296.7 / 404.5 | 90.0 / 100.0 | 231.0 / 255.0 | 110.0 / 125.0 | 0.0 / 6.0 | 2/7 |

## Single Biggest Stage to Attack

**`VAD endpointing lag (clip_EOS -> vad_end)`** — p50 **`296.7 ms`** out of **`718.7 ms`** total `clip_EOS -> first_audio` (**`41%`** of perceived turn delay). Non-direct LLM translate paths (`en->kn`, `hi->ta`, `ta->hi`, `en->hi`) also pay **`231.0 ms`** p50 on translation.

## Top 3 Ranked Optimization Ideas (Not Implemented Yet)

1. **Overlap STT endpointing & speculative translate (estimated `−180 to −300 ms` on translated turns):** `spec_hits` above shows how often `SpeculativeTracker` (`room.py:542-557`) actually fires before `transcript.final`. Lower `speculative_min_stable` from `2` to `1` for short clauses (>=3 words) and start streaming translated clauses as soon as a partial stabilizes during the trailing silence window (`vad_detect_lag`), instead of waiting for `transcript.final`.
2. **Trim `vad_silence_ms` / adaptive endpointing (estimated `−60 to −120 ms` across ALL turns, incl. `kn->en`):** Current default `VAD_SILENCE_MS=200` (`config.py:86`) plus server-side STT flush creates the `clip_EOS -> vad_end` gap measured above. Drop `vad_silence_ms` to `140–160 ms` for snappy turns (keeping `is_likely_incomplete` hold guard in `room.py:617` so mid-sentence pauses don't clip).
3. **Pre-warm TTS & avoid cold `ensure_tts()` / HTTP round-trips on turn 1 (estimated `−150 to −400 ms` on first turn, `−20 to −60 ms` steady-state):** In `room.py:396`, `await self.ensure_tts(tgt_lang, role)` runs on the critical path AFTER STT final. Opening TTS + calling `llm_translator.warm_route(src_lang, tgt_lang)` (`sarvam_client.py:349`) concurrently when the call leg connects removes cold TLS/WS handshake overhead from Turn 1 and removes residual jitter.
