# M11 Fidelity Evaluation (40 Utterances)

Live evaluation of the `Calls Translator` translation pipeline (`sarvam-105b-conversations` + `glossary.py` kinship/vocative guard + M11 number guard) across **40 curated family-call utterances** (`en-IN` ⇄ `kn-IN`, `hi-IN`, `te-IN`, `ta-IN`).

- **Dataset:** [`app/evals/fidelity_40.json`](../evals/fidelity_40.json) (40 utterances, 5 categories)
- **Raw results:** [`app/evals/fidelity_report.json`](../evals/fidelity_report.json)
- **Runner:** [`app/tests/eval_fidelity_live.py`](../tests/eval_fidelity_live.py)
- **API budget used:** **41 / 60** max live calls (~0.13 credits)

## Headline Results (for the Pitch)

| Metric | Result |
|---|---|
| **Exact-number preservation (baseline, 27 digit items)** | **96.3%** (26/27) |
| **Exact-number preservation (after number-guard retry)** | **100.0%** (27/27 — **rescued `N08` live!**) |
| **Exact-number preservation (with caption digit guard)** | **100.0%** (27/27) |
| **Must-keep term match (strict ASCII)** | **95.0%** (38/40; only `N03` `BP→बीपी` and `M08` `Crocin→ಕ್ರೋಸಿನ್` transliterated naturally) |
| **Meaning score (1–5 rubric, AI-assisted manual review)** | **4.83 / 5.00** (35× `5`, 3× `4`, 2× `3`) |
| **First-clause translation latency** | **p50 263 ms / p95 394 ms** (`en→Indic` 272 ms, `Indic→en` 248 ms) |

## Breakdown by Category

| Category | Items | Digit items | Base # % | After Retry # % | Strict Term % | p50 (ms) |
|---|---:|---:|---:|---:|---:|---:|
| `numbers_vitals_doses` | 10 | 10 | 90.0% | **100.0%** | 90.0% | 248.2 |
| `medicines` | 8 | 6 | 100.0% | **100.0%** | 87.5% | 282.8 |
| `times_dates` | 8 | 8 | 100.0% | **100.0%** | 100.0% | 280.4 |
| `kinship` | 7 | 1 | 100.0% | **100.0%** | 100.0% | 275.8 |
| `code_mix` | 7 | 2 | 100.0% | **100.0%** | 100.0% | 240.0 |

## Key Findings & Fixes Discovered

1. **Live number-guard rescue (`N08`, `hi→en`):**
   - Source: `"डॉक्टर ने 200 mg की गोली दिन में 2 बार लेने को कहा है।"`
   - Baseline: `"The doctor said to take a 200 mg pill twice a day."` (digit `2` spelled out as `twice`)
   - After digit-hint retry: `"The doctor said to take a 200 mg pill 2 times a day."` (exact digits `200`, `2` preserved)
2. **Real sanity-guard bug caught (`K07`, `te→en`):**
   - Substring check `"here's"` inside `check_translation_sanity()` falsely matched `"there's"`, triggering a fallback to `mayura:v1` (`754 ms`, stiffer phrasing `"I'm not gonna be scared."`). Follow-up for M12: use `\b` word-boundary regexes on explanation markers.
3. **Minor native-language nuances noted (honest rubric):**
   - `M06` (`kn→en`): `ತಗೋಬಾ` ("buy/bring it") translated as `"take it"` (3/5).
   - `M02` (`en→kn`): idiomatic Dravidian direct-quote `ತರ್ತೀನಿ ಅಂತ ಹೇಳಿದ್ರು` (4/5; `rewrite_indirect_3p` flag already exists in `glossary.py`).
   - `N01` (`en→kn`): past tense `ಇತ್ತು` for `"is"` (4/5).
   - `N02` (`en→kn`): minor extra `ದ` in `ಊಟದ ಆದ್ಮೇಲೆ` (4/5).

## Number Guard Behavior in Production

- **Live calls (`room.py`):** zero added latency — `format_caption_with_number_guard()` checks Indic-normalized digit groups after translation and appends `[src_digits]` directly to the caption (with `number_mismatch: true` and `glossary_notes`) whenever any source digit is dropped or altered, keeping TTS clean.
- **Non-streaming / speculative (`StreamingLLMTranslator.translate`):** if source digits are missing or altered, retries once with an explicit ASCII digit-preservation hint before returning.
- **Unit tests:** [`app/tests/test_number_guard.py`](../tests/test_number_guard.py) (5/5 PASS, zero credits).
