# M36 — `vad_silence_ms` Sweep (120 / 160 / 200 ms) + Elderly Pause Check

- **Credits spent:** `1.4446` cr (hard cap `1.50` cr; `calls_translator/*.py` untouched).
- **Apples-to-apples trim:** Stripped built-in trailing silence before measurement (`en_v3`: `-149 ms`, `kn_v3`: `-132 ms`, `hi_slice`: `-0 ms`).
- **Turns:** `2` real-audio turns per direction (`en→kn`, `kn→en`, `hi→ta`) + 1 elderly-pause clip (`Grandma,` `[500 ms]` `did you take` `[800 ms]` `your BP tablet?`) per setting.

## Why M35 Showed `~120 ms` Extra VAD Lag on `hi`/`ta` (0-API Proof)

It was **100% clip trailing silence**, NOT a slower Hindi/Tamil STT model:
- `en_v3.raw` had **`149 ms`** of built-in trailing silence (`294 + 149 ≈ 443 ms` true post-speech lag).
- `kn_v3.raw` had **`132 ms`** of built-in trailing silence (`291 + 132 ≈ 423 ms` true post-speech lag).
- `hi_slice` (`0..1.72 s`) and `ta_slice` (`1.58..2.84 s`) had **`0 ms`** trailing silence (`407 ms` and `404 ms` true post-speech lag).
- All 4 languages share the same **`~405–440 ms`** true post-speech endpointing latency at `silence_duration_ms=200`.

## Sweep Results (p50 / p95 ms)

| `vad_silence_ms` | Overall `clip_EOS→Audio` | Overall VAD lag | `en→kn` clip | `kn→en` clip | `hi→ta` clip | Elderly fragments | Elderly captions |
| :---: | :---: | :---: | :---: | :---: | :---: | :---: | :--- |
| **`200 ms`** | **734.7 / 929.0** | 402.1 / 451.2 | 796.8 / 816.4 | 645.5 / 676.2 | 810.6 / 929.0 | **1** | `Grandma, did you take your BP tablet?` |
| **`160 ms`** | **774.8 / 885.8** | 335.5 / 382.6 | 797.2 / 819.6 | 716.7 / 885.8 | 698.5 / 698.5 | **1** | `Grandma, did you take your BP tablet.` |

## Recommendation

- **Keep `VAD_SILENCE_MS=200` for now (conservative recommendation):** `160 ms` **cut VAD endpointing lag by `66–79 ms` across every direction** (`402.1 → 335.5 ms` p50: `en→kn` `377→298`, `kn→en` `439→370`, `hi→ta` `402→336`) and kept elderly-pause fragments at **`1`** (`Grandma, did you take your BP tablet.`). However, end-to-end `clip_EOS→Audio` p50 on this small sample was `774.8 ms` vs `734.7 ms` (skewed by a single `kn→en r1` `529 ms` post-VAD outlier), and `120 ms` was skipped when the **`1.38 cr` pre-turn hard stop** tripped (`1.4446 cr` settled vs `1.50 cr` cap).
- Next step if desired: test `160 ms` vs `120 ms` with `n=5` turns once Claude's speculative-translate fix lands (`160 ms` is very promising because `lag` dropped monotonically with zero extra elderly fragments).
- Note: `VAD_SILENCE_MS` is passed to `saaras:v4` via `&silence_duration_ms={self.vad_silence_ms}` (`sarvam_client.py:1163`).
