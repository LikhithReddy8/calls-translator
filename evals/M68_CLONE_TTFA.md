# M68 — Own-Voice Clone WS vs `bulbul:v4-flash` TTFA

- **Method:** `scripts/bench_clone_m68.py` built a ~6 s `16 kHz` WAV from committed `demo_assets/` (`demo_02_caller_en.wav` + `demo_03_caller_en.wav`) and ran 5 short sentences (`kn-IN` ×2, `hi-IN` ×2, `ta-IN` ×1) through `CloneTTSStream` and warm `PersistentTTSStream` (`bulbul:v4-flash`).
- **Timing boundary:** `await st.connect()` (WS handshake + initial `config` frame with `ref_audio`) ran **outside** the `ttfa_ms` timer (matching `CallRoom` pre-warming). Even so, the **first sentence per stream** (`kn_1`, `hi_1`, `ta_1`) carried extra voice-setup latency compared to the **steady-state 2nd sentence** (`kn_2`, `hi_2`) on the same warm stream.
- **Credits spent:** `0.608` cr (cap `1.50` cr). Raw data: `evals/m68_clone_ttfa.json`.
- **Follow-up:** A 1-word warm-up test (`evals/M69_CLONE_WARMUP.md`) was inconclusive at `n=1`/lang (`kn` `441→445 ms`, `hi` `364→273 ms`, `ta` `402→269 ms`), so `room.py` was left unchanged.

## Summary (p50 / p95 TTFA)

| Arm | All 5 Turns p50 / p95 | 1st Turn on Stream (voice setup) | Steady-State 2nd Turn (`kn_2`, `hi_2`) |
|---|---:|---:|---:|
| **`CloneTTSStream` (voice-clone WS)** | **379.3 / 501.2 ms** | `379.3–501.2 ms` | **313.4–344.9 ms** (avg `329.2 ms`) |
| **`bulbul:v4-flash` (warm WS)** | **98.5 / 110.1 ms** | `84.0–110.1 ms` | **97.4–100.6 ms** (avg `99.0 ms`) |

## Per-Sentence Breakdown

| ID | Lang | Clone TTFA (ms) | Clone Bytes | Flash TTFA (ms) | Flash Bytes |
|---|---|---:|---:|---:|---:|
| `kn_1` | `kn-IN` | 500.9 | 103,282 | 110.1 | 101,200 |
| `kn_2` | `kn-IN` | 313.4 | 90,650 | 97.4 | 103,400 |
| `hi_1` | `hi-IN` | 379.3 | 65,016 | 84.0 | 50,600 |
| `hi_2` | `hi-IN` | 344.9 | 105,882 | 100.6 | 110,000 |
| `ta_1` | `ta-IN` | 501.2 | 126,316 | 98.5 | 63,800 |
