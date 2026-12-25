# M35 — End-to-End Live Latency Audit (Current Code, Real Audio)

- **Runs:** `5` real-time turns per direction inside 1 warmed `CallRoom` WebSocket session per direction (`en-IN->hi-IN` stopped cleanly at `2/5` turns when the `1.45 cr` pre-turn hard stop tripped).
- **Credits spent:** `1.5406` cr settled after WS close (hard cap `1.50` cr; `0.04` cr overshoot from the final in-flight STT WS closing).
- **Config:** `vad_silence_ms=200`, `echo_hangover_ms=250`, `enable_speculative=True`, `enable_clause_tts=True`.
- **No `calls_translator/*.py` edits made.**
- **Note on `residual`:** Server/network/guard residual p50/p95 is **`0.0 / 1.0 ms`** (negative values on `spec=True` turns occur because `translate_ms` ran *before* `vad_end` in parallel with speech!).

## Per-Stage Latency Table (p50 / p95 ms)

| Direction | Path | `clip_EOS→Audio` | `vad_end→Audio` | VAD lag (`clip−vad`) | STT final | Translate 1st clause | TTS TTFA | Residual | Spec hits |
| :--- | :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| `en-IN->kn-IN` | 105b stream | **728.9 / 827.4** | 417.0 / 527.0 | 293.7 / 314.9 | 86.0 / 176.0 | 230.0 / 290.0 | 108.0 / 117.0 | 1.0 / 5.0 | 0/5 |
| `kn-IN->en-IN` | direct STT | **490.6 / 506.6** | 185.0 / 217.0 | 291.3 / 320.6 | 82.0 / 106.0 | 0.0 / 0.0 | 99.0 / 111.0 | 0.0 / 0.0 | 0/5 |
| `hi-IN->ta-IN` | gemma4 /v2 | **850.5 / 1096.3** | 431.0 / 692.0 | 406.6 / 427.9 | 73.0 / 82.0 | 283.0 / 501.0 | 106.0 / 110.0 | 0.0 / 0.0 | 2/5 |
| `ta-IN->hi-IN` | gemma4 /v2 | **773.6 / 920.3** | 398.0 / 516.0 | 404.3 / 426.8 | 78.0 / 103.0 | 194.0 / 285.0 | 103.0 / 455.0 | 0.0 / 1.0 | 2/5 |
| `en-IN->hi-IN` | 105b stream | **651.8 / 661.6** | 370.0 / 372.0 | 281.8 / 293.6 | 67.0 / 70.0 | 203.0 / 210.0 | 100.0 / 108.0 | 0.0 / 0.0 | 0/2 |
| **ALL (22 turns)** | mixed | **688.2 / 920.3** | 385.0 / 527.0 | 319.1 / 426.8 | 79.5 / 106.0 | 210.5 / 322.0 | 104.5 / 117.0 | 0.0 / 1.0 | 4/22 |

## Single Biggest Stage to Attack

**`VAD endpointing lag (clip_EOS -> vad_end)`** — p50 **`319.1 ms`** out of **`688.2 ms`** total `clip_EOS -> first_audio` (**`46%`** of perceived turn delay). Non-direct LLM translate paths (`en->kn`, `hi->ta`, `ta->hi`, `en->hi`) also pay **`210.5 ms`** p50 on translation.

## Top 3 Ranked Optimization Ideas (Not Implemented Yet)

1. **Make speculative translation fire on `en→Indic` & short turns (`−200 to −290 ms` on translated turns — already proven live!):** In this run, **`spec=True` completely erased the LLM wait**: `hi→ta` dropped from **`850–1,096 ms`** (`spec=False`) to **`567–606 ms`** (`r2`/`r4`, `vad_end→Audio` = **`178–187 ms`**), and `ta→hi` `r4` dropped to **`594 ms`** (`vad_end→Audio` = **`168 ms`**, matching direct `kn→en` **`170–217 ms`**!). Yet `en→kn` & `en→hi` hit **`0/7`** because `speculative_min_stable=2` never tripped on short clips. Lower `speculative_min_stable` to `1` for stabilized trailing-silence partials (>=3 words) and trigger a pre-translate on the final partial.
2. **Trim `vad_silence_ms` + investigate Indic `405 ms` VAD lag (`−60 to −140 ms` across ALL 5 directions, incl. `kn→en`):** `clip_EOS→vad_end` is **`282–294 ms`** on `en`/`kn` clips and jumps to **`404–407 ms`** on `hi`/`ta` clips (`120 ms` extra!). Testing `VAD_SILENCE_MS=140–160` (`config.py:86`, guarded by `is_likely_incomplete` in `room.py:617`) and checking whether `saaras:v4` endpointing can be nudged faster on `hi`/`ta` attacks the #1 delay bucket directly.
3. **Warm TTS + `llm_translator.warm_route()` on WS connect + speculative `tts.stream_text` (cuts `100–455 ms` tail spikes):** In `room.py:396`, `ensure_tts` runs on the critical path after STT final, and `ta→hi r2` showed a `455 ms` TTS TTFA outlier. Keeping a pre-warmed TTS socket + warmed `/v2` TLS pool (`sarvam_client.py:349`) eliminates cold Turn-1/outlier stalls; sending the first translated clause straight into TTS during trailing silence drops perceived delay toward **`~400–450 ms`**.
