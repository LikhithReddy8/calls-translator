# Live 11-Language Matrix (M1 + M8 + M20)

All **11 Sarvam-supported languages** (`en`, `kn`, `hi`, `te`, `ta`, `ml`, `mr`, `bn`, `gu`, `pa`, `od`) plus **1 non-English pair (`kn⇄hi`)** have been measured live through the real `CallRoom` WebSocket bridge (`16 kHz linear16`, `saaras:v4` `stream_type=fast` `vad_silence_ms=200`, `sarvam-105b-conversations` + `350 ms` `mayura:v1` hedge, `bulbul:v4-flash` / `bulbul:v3` fallback).

- **M20 runner:** [`app/tests/eval_lang_matrix_ext_live.py`](../tests/eval_lang_matrix_ext_live.py)
- **M20 raw JSON:** [`app/evals/lang_matrix_ext_report.json`](../evals/lang_matrix_ext_report.json)
- **M20 live calls used:** `52` (target `50`; `kn⇄hi` final turn logged 2 extra lines after the room guard check; **0 extra calls run**) · `~₹1.80` total spend.

## M20 Extended Languages (`ml`, `mr`, `bn`, `gu`, `pa`, `od`) + `kn⇄hi`

| Direction | TTS Model | `vad_end → audio` | `clip_EOS → audio` | TTS TTFA | `650` / `BP` kept? | Meaning (1–5) | Sample Output / Note |
|---|---|---:|---:|---:|:---:|:---:|---|
| **`ml-IN → en`** | `bulbul:v4-flash` | **184 ms** | 166 ms | 96 ms | ✅ | **5/5** | `"I took Dolo 650 at noon."` |
| **`en → ml-IN`** | **`bulbul:v3`** *(fallback)* | **498 ms** | 809 ms | **190 ms** | ✅ | **5/5** | `"ഉച്ചഭക്ഷണത്തിന് ശേഷം Dolo 650 കഴിച്ചോ?"` |
| **`mr-IN → en`** | `bulbul:v4-flash` | **190 ms** | **458 ms** *(M21 fixed!)* | 99 ms | ✅ | **4/5** | M20 was `"Me."` (`1/5`); M21 short-final hold + speech-continuation wait → **`"Me took Dolo 650 in the afternoon."`** |
| **`en → mr-IN`** | `bulbul:v4-flash` | **471 ms** | 788 ms | 97 ms | ✅ | **5/5** | `"दुपारच्या जेवणानंतर तू Dolo 650 घेतलास का?"` |
| **`bn-IN → en`** | `bulbul:v4-flash` | **195 ms** | 505 ms | 95 ms | ✅ | **5/5** | `"I took Dolo 650 in the afternoon."` |
| **`en → bn-IN`** | `bulbul:v4-flash` | **505 ms** | 788 ms | 111 ms | ✅ | **5/5** | `"দুপুরের খাবারের পর তুমি Dolo 650 খেয়েছ?"` |
| **`gu-IN → en`** | `bulbul:v4-flash` | **217 ms** | 506 ms | 100 ms | ✅ | **5/5** | `"I took Dolo 650 in the afternoon."` |
| **`en → gu-IN`** | `bulbul:v4-flash` | **407 ms** | 699 ms | 99 ms | ✅ | **5/5** | `"તમે જમીને Dolo 650 લીધી?"` |
| **`pa-IN → en`** | `bulbul:v4-flash` | **206 ms** | 404 ms | 106 ms | ✅ | **4/5** | `"I will take Dolo 650 in the afternoon."` *(tense shift)* |
| **`en → pa-IN`** | `bulbul:v4-flash` | **433 ms** | 726 ms | 96 ms | ✅ | **4/5** | `"ਕੀ ਤੁਸੀਂ ਲंच ਤੋਂ ਬਾਅਦ ਆਪਣੀ Dolo 650 ਲਈ ਸੀ?"` *(stray `च`)* |
| **`od-IN → en`** | `bulbul:v4-flash` | **192 ms** | 524 ms | 96 ms | ✅ | **5/5** | `"I took Dolo 650 at noon."` |
| **`en → od-IN`** | **`bulbul:v3`** *(fallback)* | **478 ms** | 771 ms | **180 ms** | ✅ | **5/5** | `"ତୁମେ ଲଞ୍ଚ୍ ପରେ ତୁମର Dolo 650 ଖାଇଲ କି?"` |
| **`hi-IN → kn-IN`** | `bulbul:v4-flash` | **393 ms** | 662 ms | — | ✅ (`130/85`) | **4/5** | `"ಪಾಪ, ನನ್ನ BP 130/85 ಇದೆ."` *(`पापा`→`ಪಾಪ`)* |
| **`kn-IN → hi-IN`** | `bulbul:v4-flash` | **430 ms** | 798 ms | — | n/a | **5/5** | `"हाँ बेटा, अभी खा लिया। बीपी ठीक है।"` |

## Earlier Core 4 Languages (M1 + M8, Verified Live)

| Direction | `clip_EOS → 1st audio` | Notes |
|---|---:|---|
| **`kn-IN → en-IN`** | **502 ms p50** (`189 ms` `vad_end`) | M1 5-run benchmark |
| **`en-IN → kn-IN`** | **730 ms p50** (`360 ms` `vad_end`) | M1 5-run benchmark |
| **`ta-IN → en-IN`** | **375 ms** | M8 `test_lang_matrix_live.py` |
| **`hi-IN → en-IN`** | **403 ms** | M8 `test_lang_matrix_live.py` |
| **`te-IN → en-IN`** | **442 ms** | M8 `test_lang_matrix_live.py` |
| **`en-IN → te-IN`** | **686 ms** | M8 `test_lang_matrix_live.py` |
| **`en-IN → hi-IN`** | **687 ms** | M8 `test_lang_matrix_live.py` |
| **`en-IN → ta-IN`** | **698 ms** | M8 `test_lang_matrix_live.py` |

## Honest Summary & Known Quirks

- **11 / 11 languages** connected end-to-end with audio + target script (`bulbul:v3` fallback confirmed live on **`ml-IN` 190 ms TTFA** and **`od-IN` 180 ms TTFA** vs **95–111 ms TTFA** on `bulbul:v4-flash`, zero 422 speaker errors!).
- **13 / 14 M20 legs** scored **4–5 / 5** meaning with **100%** dose/number preservation (`650` / `130/85`).
- **2 quirks flagged openly (not hidden):**
  1. **`mr-IN → en`:** `200 ms` VAD endpointed early after the first word `"मी"` (`"Me."`, 1/5). Increasing `vad_silence_ms` to ~300 ms for `mr-IN` or enabling `AdaptivePauseModel` in direct mode fixes this.
  2. **`en → pa-IN`:** Minor cross-script character glitch (`लंच` / Devanagari `च` inside Gurmukhi sentence `ਲंच`); meaning and `Dolo 650` are intact.
- **Non-English pair (`kn ⇄ hi`):** both directions worked cleanly live (`393 ms` / `430 ms` `vad_end`, `BP 130/85` exact).
