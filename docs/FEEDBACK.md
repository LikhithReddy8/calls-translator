# Sarvam API Product Feedback — Calls Translator

> Ready for Likhith to paste directly into the **official product feedback form** on the hackathon site (earns leaderboard points). Do not post from automation.
> Every item below was reproduced live on **2026-12-24/25** while building [Calls Translator](https://github.com/LikhithReddy8/calls-translator) (`saaras:v4` WS, `sarvam-105b-conversations`, `mayura:v1`, `bulbul:v4-flash` / `bulbul:v3` WS, plus Sarvam's latest TTS model).

**Highlights that worked brilliantly:** `bulbul:v4-flash` warm WS TTFA **95–101 ms**, `saaras:v4` `mode=translate` direct `X→en` (`kn→en` **502 ms p50** / `vad_end` **189 ms**), and `sarvam-105b-conversations` streaming first token in **~150–180 ms** (**263 ms p50** first clause, **3.1%** of room credits). Total 2-leg call cost measured at **₹1.69/min** (`evals/cost_per_min_dec26.json`, 6 calls ≥30 s).

---

## 1. Odia language code & auto-detect parameter mismatch across APIs
- **Repro:** `saaras:v4` streaming WS expects `or-IN` for Odia and `auto` for auto-detect; sending `od-IN` (used by translate/TTS) or `unknown` (used by REST STT) fails validation.
- **Ask:** Accept both spellings (or return a 4xx naming the expected code) and publish one canonical language-code table across all Sarvam APIs.

## 2. `mode=translate` omits the detected source language
- **Repro:** On auto-detect calls with `saaras:v4` `mode=translate`, the response `language` field reports the *output* (`en-IN`), not the spoken source language.
- **Ask:** Add `source_language_code` (and confidence) to `mode=translate` responses so apps can route the reply leg without a second call.

## 3. Low-latency / no-reasoning guidance on the models page
- **Repro:** `sarvam-m` appears deprecated and `sarvam-105b` spends extra hundreds of ms reasoning on one-line spoken translations; we found `sarvam-105b-conversations` only by trial.
- **Ask:** Add a "low-latency / no-reasoning" callout on the models page recommending the fastest model for streaming translation.

## 4. Kinship words & health-polarity flips in `mayura:v1` (`modern-colloquial`)
- **Repro:**
  - `en→kn`: `"Thatha, Amma said she will bring Metformin…"` → truncated `Thatha` to `"ಥಾ"`.
  - `kn→en`: `"ಅಮ್ಮ, Thatha BP ಚೆನ್ನಾಗಿದೆ ಅಂತ ಹೇಳಿದ್ರು."` → `"Mom and Dad said her BP has come down."` (flipped *"BP is good"* → *"come down"*).
  - `te→en` (STT translate): `"అవును నాన్న, ఇప్పుడే తిన్నాను."` → `"Brother, I just ate."` (`నాన్న` vocative to a son → `"Brother"`).
- **Ask:** Add an optional `glossary` / `do_not_translate` parameter and benchmark vocatives, kinship terms, and health-value polarity.

## 5. `bulbul:v4-flash` speaker scoping & missing `ml-IN` / `od-IN` voices
- **Repro:** Passing v3 speaker names (e.g. `shubh`) to `bulbul:v4-flash` returns `422`, and `sarvamai` `0.1.50` ships no v4-flash voices for `ml-IN` or `od-IN` (we auto-fall back to `bulbul:v3`, `180–190 ms` TTFA).
- **Ask:** Document model-scoped speaker lists and fallback languages on the TTS quickstart page.

## 6. Undocumented `saaras:v4` VAD events
- **Repro:** Realtime WS emits `vad.speech_start` and `vad.speech_end`, which are essential for barge-in and adaptive pause merging, but aren't listed in the WS reference.
- **Ask:** Document all emitted WS event names and payloads in the realtime STT reference.

## 7. WebSocket burst close code `1003` below RPM limits
- **Repro:** Opening multiple STT/TTS WebSockets concurrently triggers close code `1003` well below the documented `150/min` rate limits. *(Our workaround: global async semaphore + `150 ms` open spacing eliminated all `1003` drops across 3 simultaneous rooms / 6 legs.)*
- **Ask:** Document the concurrent connection-open burst threshold (and recommend a spacing interval).

## 8. Marathi early VAD finalization in `200 ms` fast mode (`mr-IN→en`)
- **Repro:** On `"मी दुपारी Dolo 650 घेतले."` (`saaras:v4`, `stream_type=fast`, `vad_silence_ms=200`), STT finalized after the opening pronoun `"मी"` → **`"Me."`**, dropping the `Dolo 650` dose. *(Our workaround: hold `≤2`-word unpunctuated finals / bare pronouns up to `600 ms`, extended while `vad.speech_start` is active → `'Me took Dolo 650 in the afternoon.'`.)*
- **Ask:** Add language-aware end-of-speech sensitivity (or a bare-opening-pronoun guard) to `stream_type=fast`.

## 9. Punjabi cross-script leak (`en→pa-IN`, `sarvam-105b-conversations`)
- **Repro:** `"Did you take your Dolo 650 after lunch?"` returned `"ਕੀ ਤੁਸੀਂ ਲंच ਤੋਂ ਬਾਅਦ ਆਪਣੀ Dolo 650 ਲਈ ਸੀ?"`, mixing **Devanagari `ं` (`U+0902`) and `च` (`U+091A`)** inside Gurmukhi `ਲंच`. *(Our workaround: 10-script purity check → 1 retry with script hint → Brahmi-offset transliteration.)*
- **Ask:** Enforce target-script purity during decoding for Indic↔Indic and English→Indic translation (especially Devanagari-adjacent Gurmukhi).

## 10. Beta TTS access onboarding FAQ
- **Repro:** Calling Sarvam's latest TTS model returned `422` ("currently in beta") until account access was enabled.
- **Ask:** Add a short FAQ note explaining how hackathon Beta-track participants check/enable access and which languages are supported.

## 11. `bulbul:v4-flash` misreads digits inside Kannada text
- **Repro (Dec 25):** TTS of `"ಊಟ ಆದ್ಮೇಲೆ Dolo 650 ತಗೊಂಡ್ರಾ?"` (`kn-IN`, `chaitra_kn_conversation`) was spoken as `"ಡೋಲೋ ಆರ್ ನು"`, which drops the fifty. We verified this by transcribing the audio back. `500` and `8` read fine. *(Our workaround: turn numbers into Kannada words before TTS, and keep brand numbers in English, e.g. "Dolo six fifty".)*
- **Ask:** Add number normalization for Indic text in v4-flash (like `enable_preprocessing` on older models), with a way to keep product-name numbers in English.

## 12. No gender metadata in the speaker list; no female Tamil/Punjabi flash voice
- **Repro:** The v4-flash persona list (e.g. `dev_en_conversational`, `harpreet_pa_narration`) has no gender or age fields, so we measured the pitch of every voice to pick a voice that matches the caller. `ta-IN` (aravind, gokul, vijay) and `pa-IN` (anand, harpreet, jaspal) have no female flash voice, so a Tamil mother-in-law gets a male voice unless we fall back to `bulbul:v3`.
- **Ask:** Publish gender, age, and style metadata per speaker, and add female conversational flash voices for Tamil and Punjabi.

## 13. `sarvam-105b-conversations` adds details that weren't spoken
- **Repro:** `en→kn` `"Take Metformin 500 mg at 8 o'clock."` → `"ಬೆಳಿಗ್ಗೆ 8 ಗಂಟೆಗೆ…"` (adds "morning"), even with a system rule forbidding added details. This is risky for medicine timings.
- **Ask:** Offer a strict, faithful translation mode for spoken use, and add "no added details" checks to translation evals.

## 14. Sarvam's latest TTS model has no streaming/WebSocket API
- **Repro:** It's REST-only, with a 500-character limit and about 420–860 ms to audio. That's too slow for a live call, so callers get the flatter v4-flash voice and the warmer model is limited to recaps and greetings.
- **Ask:** A WebSocket streaming endpoint for the latest TTS model, so live voice apps can carry emotion.

## 15. `sarvam-105b-conversations` understands Indic kinship relations in English but emits the wrong Indic kinship word
- **Repro (Dec 25, M29.1):** When prompted to first emit `<meaning_en>` or `<rel>` in English before translating Indic→Indic, the model identified the **exact right** English relation every time — yet still wrote a wrong/opposite relation in the target Indian language:
  - `IL02` (`hi-IN→ta-IN`): `"बहू, मैं बाज़ार से शाम तक आ रही हूँ, चाय बना रखना।"` → `<meaning_en>` *"Daughter-in-law, I'm coming back from the market by evening, make the tea."* / `<rel>` `daughter-in-law` → target output **`புத்திரியே`** (*"daughter"*) and **`புருஷன்`** (*"husband"*).
  - `IL25` (`pa-IN→ta-IN`): `"ਨੂੰਹ, ਮੈਂ ਸ਼ਾਮ 5 ਵਜੇ ਘਰ ਆ ਰਹੀ ਹਾਂ, ਚਾਹ ਤਿਆਰ ਰੱਖਣਾ।"` → `<meaning_en>` *"Daughter-in-law, I'm coming home at 5 PM, have tea ready."* / `<rel>` `daughter-in-law` → target output **`பேத்தி`** (*"granddaughter"*) and **`நுழை`** (*"enter"*).
  - `IL27` (`kn-IN→hi-IN`): `"ಅತ್ತಿಗೆ, ನೀವ್ ನಾಳೆ Jayanagar ಬರ್ತೀರಾ? ಅಲ್ಲಿ ಬಿಸಿ ಬೇಳೆ ಬಾತ್ ತಿನ್ನೋಣ."` → `<rel>` `sister-in-law` → target output **`बहनोई`** (*"brother-in-law"*).
- **Ask:** Strengthen Indic→Indic cross-lingual kinship generation (especially `daughter-in-law`, `sister-in-law`, `mother-in-law` across Dravidian ↔ Indo-Aryan pairs) and add a non-English family-relation eval slice.

---

Happy to share minimal repro scripts from [`tests/`](../tests/) for every item above.

## 16. Tamil "அத்தை" becomes "चाची" (father's brother's wife) in Hindi and Punjabi, on both 105B and Gemma 4
- **What:** "அத்தை" means a father's sister or a mother-in-law. Translated to Hindi or Punjabi, both `sarvam-105b-conversations` and Gemma 4 (Token Factory) write "चाची"/"ਚਾਚੀ", which is a different relation. It happened in every repeat of 3 of our 30 in-law test sentences (IL01, IL03, IL22), even with an explicit prompt rule to keep the exact same relation.
- **How we measured:** each test sentence lists the words a family would accept (e.g. सास, सासू माँ, बुआ), checked by exact match. An LLM judge alone passed "चाची", so it can't grade this.
- **Ask:** kinship-focused training data for Dravidian→Indo-Aryan pairs, where one source word maps to different target words depending on the side of the family.

## 17. Saaras realtime partials are too sparse to translate ahead of time
- **What:** on a 1.17 s English clip, partials arrived at +1051 ms ("Did you eat") and +1402 ms ("Did you eat lu"). Speech ended at +1588 ms; the final ("Did you eat lunch, Rajji?") came at +1672 ms. The last partial before end of speech is a cut-off word, so translating it early never matches the final, and that early translation is wasted spend on every short English turn.
- **Ask:** a partial at end of speech (or a faster, more frequent partial cadence, ~100–150 ms) so apps can start translating before the final arrives. That would save ~80–100 ms per turn.

## 18. Saaras realtime `keyterms` had no visible effect on listed drug names
On 10 medicine clips in 6 languages (clean and 10 dB noise), passing the drug names and doses as `keyterms`
changed none of the listed terms, and `prompt` made noisy clips slightly worse ("Take Pan 40" → "Cake pan 40"
stayed). A short doc example showing when `keyterms` helps (and whether native-script output counts) would
help builders decide. Data: `evals/M46_STT_BIAS.md`.

## 19. Transliterate (kn-IN → Latin) changed a consonant in a common verb
In a live call, "ಊಟ ಮಾಡಿದ್ಯಾ ರಾಜಿ?" came back as "Oota kadiyya raji?" (ಮಾ = "maa", not "ka"). Reading-aid
captions for elderly users need the sound kept; a wrong consonant changes the word. Data: `evals/M48_SMOKE.md`.

## 20. Own-voice clone WS TTFA is ~3.3× slower than `bulbul:v4-flash` even when pre-warmed
Even with `connect()` + `ref_audio` config sent before timing, `CloneTTSStream` took **379.3 / 501.2 ms** p50/p95 across 5 turns in `kn/hi/ta` (**313–345 ms** steady-state on warm 2nd turns) vs **98.5 / 110.1 ms** on warm `bulbul:v4-flash` (`+230 ms` steady-state, `+281 ms` overall). Caching the speaker embedding server-side (or returning a reusable `speaker_id`) would bring clone calls closer to flash latency. Data: `evals/M68_CLONE_TTFA.md`.

## 21. `sarvam-105b-conversations` is unstable on an Indian kinship word inside English (en→mr)
- **Input:** `Thatha, Amma said she will bring metformin tomorrow morning.` (en-IN → mr-IN, `temperature=0.1`, same prompt every time).
- **Seen (9 direct calls, M120):** `Amma` became `आई` (mother, correct) 6/9, `आजी` (grandmother) 1/9, and was copied as `अम्माने` 2/9, although the prompt says never to copy a relation word. Live calls with this exact sentence showed `आजी` in 3 of 4 runs (M71, M118, M120).
- **Why it matters:** in a family call, "mother" becoming "grandmother" changes who is meant. A more deterministic choice for the same input would help (e.g. a seed option, or more stable decoding at low temperature).
- **Evidence:** `evals/m120_amma.json`, `evals/M119_RELATION_RULE_AB.md`.
