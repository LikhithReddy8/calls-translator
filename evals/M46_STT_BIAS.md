# M46: Saaras v4 vocabulary hints for medicine names

**Question:** do the realtime STT `keyterms` / `prompt` parameters
(https://docs.sarvam.ai/api/speech-to-text-realtime/transcribe) help Saaras hear tablet names and doses?

**Setup:** 10 medicine clips (en, kn, hi, ta, te, mr), each run clean and with 10 dB background noise,
under three settings: no hint, `keyterms` (the drug names + doses), `prompt` (one sentence of context).
Script: `scripts/eval_m46_stt_bias.py`. Raw data: `evals/m46_stt_bias.json`. Cost 2.67 credits.

| Setting | Clean | Noisy 10 dB |
|---|---|---|
| none | 16/22 | 14/22 |
| keyterms | 16/22 | 14/22 |
| prompt | 16/22 | 12/22 |

## What the misses really are
Reading each transcript: almost every "miss" is the scorer, not Saaras. In Indian-language clips Saaras
writes the drug name in the speaker's script, which is correct: डोलो 650, ಮೆಟ್ಫಾರ್ಮಿನ್ 500, ஈகோஸ்ப்ரின் 75,
డోలో 650. The scorer only counted Latin spellings. Doses (650, 500, 75, 130/85) came through as digits
in every clip.

The real errors were in noise only: "Take Pan 40" heard as "Cake pan 40", and ஈகோஸ்ப்ரின் split into
"ஈகோ ஸ்ப்ரிங்" (prompt and no-hint runs). `keyterms` did not change any listed term in either direction.

## Decision
Not wired into the app: no measurable gain, and `prompt` was worse in noise. Our existing path already
keeps drug names and doses intact downstream (glossary + number guard). A fairer scorer would also accept the
native-script spelling of each drug name (not done yet).
