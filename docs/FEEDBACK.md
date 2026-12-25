# Sarvam API feedback from building Calls Translator

> For Likhith to paste into the **official product feedback form** on the hackathon site (it earns leaderboard points).
> Don't post this from automation. Everything below was seen live on 2026-12-24/25 while building
> [Calls Translator](https://github.com/LikhithReddy8/calls-translator), a two-way real-time voice translation app for phone calls.

**Stack:** `saaras:v4` realtime WS (`mode=translate` / `transcribe`, `stream_type=fast`), `sarvam-105b-conversations`
(streaming translation), `mayura:v1` (fallback), `bulbul:v4-flash` WS.

**What worked brilliantly:** `bulbul:v4-flash` first audio in **~95–110 ms** on a warm socket, and `saaras:v4` `mode=translate`
going straight from Kannada/Hindi/Telugu/Tamil speech to English text. Together they gave us **~500 ms end-of-speech →
first translated audio** (kn→en p50 502 ms) and **~730 ms** for en→kn. `sarvam-105b-conversations` streams its first
token in **~150–180 ms**, about 3× faster than `mayura:v1` for short spoken sentences.

## 1. Language codes are inconsistent across APIs (Odia, auto-detect)
- Odia is `or-IN` on the `saaras:v4` streaming STT but `od-IN` on translate/TTS. Clients need a per-API mapping table.
- Streaming STT rejects `language_code=unknown` (which our client had carried over from the REST STT auto-detect option); the WS wants `auto`.
- **Ask:** accept both spellings (or return a clear 4xx that names the expected value), and publish one language-code table for all APIs.

## 2. `mode=translate` doesn't tell you which language was spoken
With `mode=translate` the response `language` field is the *output* (`en-IN`), not the detected source language. So in
auto-detect calls we can't show "they're speaking Telugu" or route the reply leg to the right TTS voice without running a second request.
- **Ask:** add a `source_language_code` (+ confidence) field in translate mode.

## 3. LLM model surface for real-time use
- `sarvam-m` appears deprecated, and `sarvam-105b` reasons ("thinks") by default, which adds hundreds of ms of latency for a
  one-line translation. We only found the fast path (`sarvam-105b-conversations`) by trial.
- **Ask:** a short "low-latency / no-reasoning" note on the models page, with a recommended model for streaming translation.

## 4. Kinship words in `mayura:v1` (family conversations)
Kinship terms carry the emotion in a family call, and they're the most fragile part (`mode=modern-colloquial`):
| Direction | Input | Output | Issue |
|---|---|---|---|
| en→kn | `Thatha, Amma said she will bring Metformin…` | `ಥಾ, ಅಮ್ಮ … ತರ್ತೀನಿ …` | `Thatha` truncated to `ಥಾ` |
| kn→en | `ತಾತ, Amma ಸಂಜೆ phone ಮಾಡ್ತಾರೆ, tension ತಗೋಬೇಡಿ.` | `…Grandpa and Grandma will call you…` | addressee dropped; Amma→"Grandma" |
| kn→en | `ಅಮ್ಮ, Thatha BP ಚೆನ್ನಾಗಿದೆ ಅಂತ ಹೇಳಿದ್ರು.` | `Mom and Dad said her BP has come down.` | **health meaning flipped** ("BP is good" → "come down") |
| te→en (STT translate) | `అవును నాన్న, ఇప్పుడే తిన్నాను.` | `Brother, I just ate.` | నాన్న (said to a son = "dear") → "Brother" |
- **Ask:** an optional `glossary` / `do_not_translate` parameter, and an eval set that covers vocatives, kinship words and health-value polarity.
  (Our workaround is placeholder substitution: term preservation went from 0/6 to 6/6.)

## 5. Smaller DX notes
- `bulbul:v4-flash` speaker catalogs are model-scoped (v3 names like `shubh` return 422), and the SDK (`sarvamai` 0.1.50)
  had no v4-flash voices for `ml-IN` / `od-IN`, so we fall back to `bulbul:v3` there. It'd help to show this on the quickstart page.
- `saaras:v4` emits `vad.speech_start` / `vad.speech_end`; the event names aren't listed in the WS reference.
- Opening several WebSockets in a burst returns close code `1003` well below the documented per-minute limits. Please
  document the burst threshold.
- The beta TTS model returned a clear 422 ("currently in beta") before access was granted. A line in the FAQ on how Beta-track participants get access would have saved trial and error.

## 6. Language-matrix edge cases caught live (`mr-IN→en`, `en→pa-IN`)
While benchmarking all 11 languages end to end (`docs/LANG_MATRIX.md`):
- **Marathi early VAD cut (`mr-IN→en`, `saaras:v4`, `stream_type=fast`, `vad_silence_ms=200`):** On `"मी दुपारी Dolo 650 घेतले."`, STT emitted a final right after the first word `"मी"` → **`"Me."`**, dropping the rest of the sentence and the `Dolo 650` dose.
  - **Ask:** Language-aware end-of-speech sensitivity (or a short-pronoun guard) so `200 ms` fast mode doesn't finalize on a bare opening pronoun. *(Our workaround: hold `≤2`-word fragments without terminal punctuation / bare pronouns up to `600 ms` for continuation across all languages.)*
- **Punjabi cross-script leak (`en→pa-IN`, `sarvam-105b-conversations`):** `"Did you take your Dolo 650 after lunch?"` returned `"ਕੀ ਤੁਸੀਂ ਲंच ਤੋਂ ਬਾਅਦ ਆਪਣੀ Dolo 650 ਲਈ ਸੀ?"`, embedding **Devanagari `ं` (`U+0902`) and `च` (`U+091A`)** inside Gurmukhi **`ਲंच`**.
  - **Ask:** Enforce target-script purity during decoding when translating between Indic scripts (especially Hindi/Devanagari-adjacent languages like Punjabi). *(Our workaround: per-language Unicode script-purity check → 1 retry with hint → Brahmi-offset transliteration fallback.)*

Happy to share minimal repro scripts.
