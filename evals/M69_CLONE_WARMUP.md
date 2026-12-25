# M69 — Clone TTS 1-Word Warm-up A/B (`INCONCLUSIVE`)

- **Setup:** `scripts/bench_clone_m69.py` compared `cold` (`connect()` + `ref_audio` -> 1st sentence) vs `warmed` (`connect()` + `ref_audio` -> 1-word throwaway synthesis of `3–4` chars, audio discarded -> 1st sentence) across `kn-IN`, `hi-IN`, `ta-IN` (`n=1` per language).
- **Credits spent:** `0.368` cr (cap `1.00` cr). Raw data: `evals/m69_clone_warmup.json`.
- **Verdict:** **INCONCLUSIVE (`n=1` per language) — do NOT change `calls_translator/room.py`.** Kannada showed no gain (`441.0 -> 444.5 ms`), while Hindi (`363.9 -> 272.9 ms`) and Tamil (`402.0 -> 268.5 ms`) improved.

| Lang | Warm-up Word (chars) | Cold 1st-Turn TTFA | Warmed 1st-Turn TTFA | Saved |
|---|---:|---:|---:|---:|
| `kn-IN` | 4 | 441.0 ms | 444.5 ms | `-3.5 ms` |
| `hi-IN` | 3 | 363.9 ms | 272.9 ms | `+91.0 ms` |
| `ta-IN` | 3 | 402.0 ms | 268.5 ms | `+133.5 ms` |
| **p50** | — | **402.0 ms** | **272.9 ms** | **`+129.1 ms`** |
