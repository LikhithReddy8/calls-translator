# M64 — VAD End-of-Speech Sweep (`200 / 160 / 120 ms`)

- **Clips:** `6` cached clips across `en`, `kn`, `hi`, `ta` (incl. `en_pause_elder` with `500 ms` + `800 ms` mid-sentence pauses), trailing silence trimmed.
- **Credits spent:** `1.9278` cr (cap `6.00` cr).
- **Recommendation:** **KEEP `200 ms`** (`VAD_SILENCE_MS=200`, unchanged in code). It is the **only** setting with **`0/6` false cut-offs**. Both `160 ms` and `120 ms` cut off `2/6` clips mid-sentence right after a natural vocative comma pause (`en_metformin` → `'ತಾತಾ.'` / `'ತಾತ.'` at `-3160/-3183 ms`, and `ta_med` → `'बेटा।'` at `-3372/-3422 ms`), dropping the rest of the medical sentence.

| `vad_silence_ms` | Clips | `clip_EOS→1stAudio` p50 (non-cut) | `clip_EOS→1stAudio` p95 (non-cut) | False Cut-offs |
|---:|---:|---:|---:|---:|
| **200 ms** | 6 | **768.8 ms** | 1007.3 ms | **0 / 6** |
| **160 ms** | 6 | **659.8 ms** | 749.8 ms | **2 / 6** (`en_metformin`, `ta_med`) |
| **120 ms** | 6 | **651.7 ms** | 679.4 ms | **2 / 6** (`en_metformin`, `ta_med`) |

## Per-Clip Details

### `vad_silence_ms = 200 ms`
- `en_dolo` (`en-IN->kn-IN`): `clip=765.2 ms`, `turns=1` → `['ಊಟ ಆದ್ಮೇಲೆ Dolo 650 ತಗೊಂಡ್ರಾ?']`
- `en_metformin` (`en-IN->kn-IN`): `clip=829.1 ms`, `turns=1` → `['ತಾತ, ನಾಳೆ ಬೆಳಗ್ಗೆ ಮೆಟ್\u200cಫಾರ್ಮಿನ್ ತರ್ತೀನಿ ಅಂತ ಅಮ್ಮ ಹೇಳಿದ್ರು.']`
- `kn_eat` (`kn-IN->en-IN`): `clip=610.2 ms`, `turns=1` → `['Yes child, I just ate, BP is good.']`
- `hi_med` (`hi-IN->ta-IN`): `clip=772.3 ms`, `turns=1` → `['ராத்திரி ஒரு மாத்திரை Dolo 650 எடுத்துக்கோங்க.']`
- `ta_med` (`ta-IN->hi-IN`): `clip=1007.3 ms`, `turns=1` → `['कन्ना, ईगोस्प्रिऩ् 75 मिलीग्राम खा लिया? ⚠ [75 மில்லி]']`
- `en_pause_elder` (`en-IN->kn-IN`): `clip=746.1 ms`, `turns=1` → `['ಅಜ್ಜಿ, ನೀವು ಬಿಪಿ ಮಾತ್ರೆ ತಗೊಂಡ್ರಾ?']`

### `vad_silence_ms = 160 ms`
- `en_dolo` (`en-IN->kn-IN`): `clip=749.8 ms`, `turns=1` → `['ಊಟ ಆದ್ಮೇಲೆ ನಿಮ್ಮ Dolo 650 ತಗೊಂಡ್ರಾ?']`
- `en_metformin` (`en-IN->kn-IN`): `clip=-3159.8 ms`, `turns=1` → `['ತಾತಾ.']`
- `kn_eat` (`kn-IN->en-IN`): `clip=527.6 ms`, `turns=1` → `['Yes child, I just ate. BP is good.']`
- `hi_med` (`hi-IN->ta-IN`): `clip=668.4 ms`, `turns=1` → `['ராத்திரி ஒரு மாத்திரை Dolo 650 எடுத்துக்கோங்க.']`
- `ta_med` (`ta-IN->hi-IN`): `clip=-3371.6 ms`, `turns=1` → `['बेटा।']`
- `en_pause_elder` (`en-IN->kn-IN`): `clip=651.2 ms`, `turns=1` → `['ಅಜ್ಜಿ, ನಿಮ್ಮ ಬಿಪಿ ಮಾತ್ರೆ ತಗೊಂಡ್ರಾ?']`

### `vad_silence_ms = 120 ms`
- `en_dolo` (`en-IN->kn-IN`): `clip=648.3 ms`, `turns=1` → `['ಊಟ ಆದ್ಮೇಲೆ ನಿಮ್ಮ Dolo 650 ತಗೊಂಡ್ರಾ?']`
- `en_metformin` (`en-IN->kn-IN`): `clip=-3183.4 ms`, `turns=1` → `['ತಾತ.']`
- `kn_eat` (`kn-IN->en-IN`): `clip=486.1 ms`, `turns=1` → `['Yes child, I just ate. BP is good.']`
- `hi_med` (`hi-IN->ta-IN`): `clip=679.4 ms`, `turns=1` → `['ராத்திரி ஒரு மாத்திரை Dolo 650 எடுத்துக்கோங்க.']`
- `ta_med` (`ta-IN->hi-IN`): `clip=-3422.0 ms`, `turns=1` → `['बेटा।']`
- `en_pause_elder` (`en-IN->kn-IN`): `clip=655.1 ms`, `turns=1` → `['ಅಜ್ಜಿ, ನೀವು ಬಿಪಿ ಮಾತ್ರೆ ತಗೊಂಡ್ರಾ?']`
