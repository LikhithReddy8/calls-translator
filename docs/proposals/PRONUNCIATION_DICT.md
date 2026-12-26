# Proposal: Sarvam TTS Pronunciation Dictionary (`dict_id`)

**Status:** Research only (M209, 0 API calls, not wired into runtime).

## 1. Official Support & Endpoints

Yes — Sarvam officially offers a **Pronunciation Dictionary** API for Text-to-Speech:

- **Official guide:** https://docs.sarvam.ai/api/api-guides-tutorials/text-to-speech/pronunciation-dictionary
- **Official API reference:** https://docs.sarvam.ai/api-reference/pronunciation-dictionary/create
- **Base endpoint:** `https://api.sarvam.ai/text-to-speech/pronunciation-dictionary` (`api-subscription-key` header)
  - `POST /text-to-speech/pronunciation-dictionary` — upload `.json` (`{"pronunciations": {"<lang>": {"<word>": "<replacement>"}}}`), returns `dictionary_id` (e.g. `p_5cb7faa6`)
  - `GET /text-to-speech/pronunciation-dictionary` — list dictionary IDs
  - `GET /text-to-speech/pronunciation-dictionary/{dict_id}` — fetch dictionary contents
  - `PUT /text-to-speech/pronunciation-dictionary?dict_id={dict_id}` — update dictionary
  - `DELETE /text-to-speech/pronunciation-dictionary?dict_id={dict_id}` — delete dictionary
- **TTS usage:** Pass `dict_id` in TTS requests across REST, HTTP streaming, and WebSockets.
- **Supported models:** `bulbul:v3` and `bulbul:v4-flash` (matches both TTS models used by Calls Translator).
- **Limits:** Max `10` dictionaries per user, `100` entries per language block, `1 MB` `.json` file size, `1` dictionary per TTS request. On WebSocket, `dict_id` goes in the `config` message (verified on the official guide, Dec 26).

## 2. Comparison Against Our Current Guards

Today we protect numbers, units, and scripts with three functions:
- `StreamingLLMTranslator._apply_number_guard` (`calls_translator/sarvam_client.py`) — retries/repairs translated text when digits are dropped or altered.
- `format_caption_with_guards` (`calls_translator/glossary.py`) — checks number and unit/magnitude consistency (`ml↔l`, `mg↔g` across all 11 languages) and appends a `⚠ [...]` hint to captions if mismatched.
- `normalize_devanagari_rare` (`calls_translator/glossary.py`) — maps rare Devanagari glyphs (`ऩ→न`, `ऱ→र`, `ऴ→ळ`) for `hi-IN`/`mr-IN` before both TTS and captions.

**Could `dict_id` replace them?** No — it is **complementary**:
- **What `dict_id` cannot fix:** `_apply_number_guard` and `format_caption_with_guards` catch **translation** errors (dropped digits like `650`, or `ml`→`l` unit shifts) and protect **written captions**. `dict_id` only performs word-level replacement inside TTS synthesis *after* translation.
- **Where `dict_id` helps:** For **brand names and acronyms** (e.g. `"Dolo"` → `"डोलो"` / `"ಡೋಲೋ"`, `"BP"` → `"B P"`, `"ECG"` → `"E C G"`), `dict_id` improves how `bulbul:v4-flash` / `bulbul:v3` speaks them without altering the clean on-screen caption (`Dolo 650`, `BP`).

## 3. Recommendation

Keep `_apply_number_guard`, `format_caption_with_guards`, and `normalize_devanagari_rare` as-is for translation/caption fidelity. Post-hackathon, upload a small per-language medical/acronym pronunciation JSON (`<= 100` terms per language) and pass `dict_id` on our Bulbul TTS WebSocket/REST calls so brand/acronym audio reads match native pronunciation while captions stay unchanged.

## 4. Live check (Dec 26, 15:50 IST, ~1 credit)

Uploaded `evals/pronunciations.json` once (accepted, id cached locally, not committed). Sent the same Kannada line with Latin-script terms, `"ನಿಮ್ಮ BP ಸರಿಯಾಗಿದೆ, Dolo ತಗೊಳ್ಳಿ."`, to `bulbul:v4-flash` over WebSocket with and without `dict_id` in the `config` message. Both played without error. Saaras transcribed both as `ನಿಮ್ಮ ಬಿಪಿ ಸರಿಯಾಗಿದೆ, ಡೋಲೋ ತಗೊಳ್ಳಿ` — the voice already reads these terms correctly, so **no measurable gain on this line**. Decision: keep `TTS_PRONUNCIATION_DICT=0` by default; it is wired and safe to turn on if a future term is misread. (English brand respellings like "Doh-lo" were removed before upload; only acronyms remain for `en-IN`.)
