# M72 — Offline Audio Analysis of `IL18_src.wav` (`Call 5.1 mr→en`)

- **File:** `caches/inlaw_eval/IL18_src.wav`
- **Format:** `16,000 Hz`, `mono`, `16-bit PCM`, `143,360` frames (**`8.960 s`**), peak `31,945`, **`0` clipped samples**.
- **Slice sent by `smoke_live_m71.py`:** `read_wav_slice(...)` sent the **full `8.960 s` WAV** (not cut short).

## Silence Gaps (`RMS < 300`, `20 ms` frames, `>= 80 ms`)

| Start | End | Duration | Note |
|---:|---:|---:|---|
| **`0.860 s`** | **`1.260 s`** | **`400 ms`** | **Right after `"तुम्ही सकाळी"` (`> 200 ms` VAD)** |
| `1.840 s` | `2.200 s` | `360 ms` | Internal pause |
| `3.280 s` | `3.660 s` | `380 ms` | Internal pause |
| `3.840 s` | `3.920 s` | `80 ms` | Brief pause |
| `5.300 s` | `5.640 s` | `340 ms` | Internal pause |
| `6.100 s` | `6.180 s` | `80 ms` | Brief pause |
| `6.840 s` | `7.240 s` | `400 ms` | Internal pause |
| `7.640 s` | `8.140 s` | `500 ms` | Internal pause |
| `8.820 s` | `8.960 s` | `140 ms` | Trailing silence |

## Conclusion
- **Root cause:** `IL18_src.wav` was synthesized from `"तुम्ही सकाळी. डोलो 650 आणि 500 मिलीग्राम गोळी घ्या. बीपी 120. बाय. 80 आहे।"` with artificial periods, creating a **`400 ms` pause at `0.860–1.260 s`** right after `"तुम्ही सकाळी"` (`2×` longer than `vad_silence_ms = 200 ms`).
- `saaras:v4` legitimately endpointed Turn 1 at `~1.06 s` (`clip_EOS→Audio = -8265.1 ms`), so `stream_turn` returned on the Turn 1 caption (`"You in the morning,"`). No code or script change needed.
