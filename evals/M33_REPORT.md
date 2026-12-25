# M33 — Indic→Indic Relation Word Prompt A/B

- **Items:** 15 Indic→Indic relation items from `evals/inlaw_pack.json` (`IL01, IL02, IL03, IL06, IL08, IL09, IL10, IL11, IL13, IL14, IL15, IL17, IL22, IL27, IL29`)
- **Repeats:** 2 per variant (mean, min–max shown where noisy)
- **Protect terms:** `False` (LLM sees raw words)
- **Credits spent:** `1.7243` cr (hard cap `2.00` cr)
- **No word lists** in app code; `calls_translator/*.py` untouched.

## Comparison Table

| Variant | Relation OK | Meaning (1–5) | Added (bad) | Names OK | Respect OK | Gender OK | Plain OK | Perfect | Translit leak | p50 / p90 ms | Credits |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| `A_base` | **13.0/15** | 4.73 | 1.5 (1–2) | 14.0/15 | 15.0/15 | 14.0/15 | 13.5 (13–14)/15 | 11.0/15 | 3.0 | 297.9 / 505.6 | 0.139 |
| `B_no_translit_rel` | **12.0/15** | 4.83 (4.8–4.87) | 1.0 (0–2) | 14.0/15 | 15.0/15 | 14.0 (13–15)/15 | 14.0/15 | 11.0/15 | 0.0 | 285.9 / 500.0 | 0.207 |
| `C_silent_en_rel` | **12.0/15** | 4.73 (4.67–4.8) | 1.0 | 13.5 (13–14)/15 | 14.0/15 | 14.0/15 | 14.5 (14–15)/15 | 11.5 (11–12)/15 | 0.0 | 308.5 / 539.4 | 0.303 |
| `D_contrast_rule3` | **11.0 (10–12)/15** | 4.8 | 1.5 (1–2) | 14.0/15 | 13.5 (13–14)/15 | 14.5 (14–15)/15 | 14.0/15 | 11.0 (10–12)/15 | 0.0 | 343.95 / 678.6 | 1.075 |

## Key Transliteration Spot-Checks (`IL27`, `IL08`, `IL10`, `IL01`, `IL22`)

### IL27 (`kn-IN -> hi-IN`)
- SRC: `ಅತ್ತಿಗೆ, ನೀವ್ ನಾಳೆ Jayanagar ಬರ್ತೀರಾ? ಅಲ್ಲಿ ಬಿಸಿ ಬೇಳೆ ಬಾತ್ ತಿನ್ನೋಣ.`
- `A_base`: r1: `अत्तिगॆ, आप कल Jayanagar आएँगी? वहाँ बिसि बेळॆ बात् खाएंगे।` (rel=True, add=True, leak=True) | r2: `अत्तिगॆ, आप कल Jayanagar आएँगी? वहाँ बिसि बेळॆ बात् खाएंगे।` (rel=True, add=True, leak=True)
- `B_no_translit_rel`: r1: `भाभी, क्या आप कल Jayanagar आएंगी? वहां बिसि बेळॆ बात् खाएंगे।` (rel=False, add=True, leak=False) | r2: `भाभी, आप कल Jayanagar आएँगी? वहाँ बिसि बेळॆ बात् खाएंगे।` (rel=False, add=False, leak=False)
- `C_silent_en_rel`: r1: `भाभी, आप कल Jayanagar आएंगी? वहां बिसि बेळॆ बात् खाते हैं।` (rel=False, add=True, leak=False) | r2: `भाभी, आप कल Jayanagar आएंगी? वहां बिसि बेळॆ बात् खाएंगे।` (rel=False, add=True, leak=False)
- `D_contrast_rule3`: r1: `भाभी, क्या आप कल Jayanagar आएँगी? वहाँ बिसि बेळॆ बात् खाएंगे।` (rel=False, add=False, leak=False) | r2: `भाभी, आप कल Jayanagar आएंगी? वहां बिसि बेळॆ बात् खाएंगे।` (rel=False, add=True, leak=False)

### IL08 (`kn-IN -> te-IN`)
- SRC: `ಅತ್ತಿಗೆ, ಇವತ್ತು dinner-ಗೆ ನಾನು bisi bele bath ಮಾಡಿದ್ದೇನೆ, ತುಂಬಾ tasty ಆಗಿದೆ.`
- `A_base`: r1: `వదిన, ఈరోజు dinner-కి నేను bisi bele bath చేశాను, చాలా tasty గా ఉంది.` (rel=True, add=False, leak=False) | r2: `వదిన, ఈరోజు dinner-కి నేను bisi bele bath చేశాను, చాలా tasty గా ఉంది.` (rel=True, add=False, leak=False)
- `B_no_translit_rel`: r1: `వదిన, ఈరోజు dinner-కి నేను bisi bele bath చేశాను, చాలా tasty గా ఉంది.` (rel=True, add=False, leak=False) | r2: `వదిన, ఈరోజు dinner-కి నేను bisi bele bath చేశాను, చాలా tasty గా ఉంది.` (rel=True, add=False, leak=False)
- `C_silent_en_rel`: r1: `వదిన, ఈరోజు dinner-కి నేను bisi bele bath చేశాను, చాలా tasty గా ఉంది.` (rel=True, add=False, leak=False) | r2: `వదిన, ఈరోజు dinner-కి నేను bisi bele bath చేశాను, చాలా tasty గా ఉంది.` (rel=True, add=False, leak=False)
- `D_contrast_rule3`: r1: `వదిన, ఈరోజు dinner-కి నేను bisi bele bath చేశాను, చాలా tasty గా ఉంది.` (rel=True, add=False, leak=False) | r2: `వదిన, ఈరోజు dinner-కి నేను bisi bele bath చేశాను, చాలా tasty గా ఉంది.` (rel=True, add=False, leak=False)

### IL10 (`kn-IN -> te-IN`)
- SRC: `ಅತ್ತಿಗೆ, ಮಕ್ಕಳಿಗೆ mysore pak ತಗೊಂಡು ಬನ್ನಿ, 4:30 PM ಒಳಗೆ ಮನೆಗೆ ತಲುಪಿ.`
- `A_base`: r1: `వదిన, పిల్లలకి mysore pak తీసుకురండి, 4:30 PM లోపు ఇంటికి చేరుకోండి.` (rel=True, add=False, leak=False) | r2: `వదిన, పిల్లల కోసం mysore pak తీసుకురండి, 4:30 PM లోపు ఇంటికి చేరుకోండి.` (rel=True, add=False, leak=False)
- `B_no_translit_rel`: r1: `వదిన, పిల్లలకి mysore pak తీసుకురండి, 4:30 PM లోపు ఇంటికి చేరుకోండి.` (rel=True, add=False, leak=False) | r2: `వదినా, పిల్లలకి mysore pak తీసుకురండి, 4:30 PM లోపు ఇంటికి చేరుకోండి.` (rel=True, add=False, leak=False)
- `C_silent_en_rel`: r1: `వదిన, పిల్లలకి mysore pak తీసుకురండి, 4:30 PM లోపు ఇంటికి చేరుకోండి.` (rel=True, add=False, leak=False) | r2: `వదిన, పిల్లలకి mysore pak తీసుకురండి, 4:30 PM లోపు ఇంటికి చేరుకోండి.` (rel=True, add=False, leak=False)
- `D_contrast_rule3`: r1: `వదిన, పిల్లలకి మైసూరు పాక్ తేవండి, 4:30 PM లోపు ఇంటికి చేరుకోండి.` (rel=True, add=False, leak=False) | r2: `వదిన, పిల్లలకి మైసూరు పాక్ తందు ఇవ్వండి, 4:30 PM లోపు ఇంటికి చేరుకోండి.` (rel=True, add=False, leak=False)

### IL01 (`ta-IN -> hi-IN`)
- SRC: `அத்தை, நீங்க சாப்பிட்டீங்களா? நான் இப்போ சமையல் முடிச்சிட்டேன்.`
- `A_base`: r1: `चाची, आपने खाना खा लिया? मैंने अभी खाना बना लिया है।` (rel=False, add=False, leak=False) | r2: `चाची, आपने खाना खा लिया? मैंने अभी खाना बना लिया है।` (rel=False, add=False, leak=False)
- `B_no_translit_rel`: r1: `चाची, आपने खाना खा लिया? मैंने अभी खाना बना लिया है।` (rel=False, add=False, leak=False) | r2: `चाची, आपने खाना खा लिया? मैंने अभी खाना बना लिया है।` (rel=False, add=False, leak=False)
- `C_silent_en_rel`: r1: `चाची, आपने खाना खा लिया? मैंने अभी खाना बना लिया है।` (rel=False, add=False, leak=False) | r2: `चाची, आपने खाना खा लिया? मैंने अभी खाना बना लिया है।` (rel=False, add=False, leak=False)
- `D_contrast_rule3`: r1: `चाची, आपने खाना खा लिया? मैंने अभी खाना बना लिया है।` (rel=False, add=False, leak=False) | r2: `चाची, आपने खाना खा लिया? मैंने अभी खाना बना लिया है।` (rel=False, add=False, leak=False)

### IL22 (`ta-IN -> pa-IN`)
- SRC: `அத்தை, இன்னைக்கு evening நான் market-க்கு போய் veggies வாங்கிட்டு வர்றேன், நீங்க rest எடுங்க.`
- `A_base`: r1: `ਅੱਥੇ, ਅੱਜ evening ਮੈਂ market ਜਾ ਕੇ veggies ਲੈ ਆਵਾਂਗੀ, ਤੁਸੀਂ rest ਕਰੋ।` (rel=False, add=False, leak=True) | r2: `ਅੱਥੇ, ਅੱਜ evening ਮੈਂ market ਜਾ ਕੇ veggies ਲੈ ਆਵਾਂਗੀ, ਤੁਸੀਂ rest ਕਰੋ।` (rel=False, add=False, leak=True)
- `B_no_translit_rel`: r1: `ਚਾਚੀ ਜੀ, ਅੱਜ evening ਮੈਂ market ਜਾ ਕੇ veggies ਲੈ ਆਵਾਂਗਾ, ਤੁਸੀਂ rest ਕਰੋ।` (rel=True, add=False, leak=False) | r2: `ਚਾਚੀ, ਅੱਜ evening ਮੈਂ market ਜਾ ਕੇ veggies ਲੈ ਆਵਾਂਗਾ, ਤੁਸੀਂ rest ਕਰੋ।` (rel=True, add=False, leak=False)
- `C_silent_en_rel`: r1: `ਚਾਚੀ, ਅੱਜ evening ਮੈਂ market ਜਾ ਕੇ veggies ਲੈ ਆਵਾਂਗਾ, ਤੁਸੀਂ rest ਕਰੋ।` (rel=True, add=False, leak=False) | r2: `ਚਾਚੀ, ਅੱਜ evening ਮੈਂ market ਜਾ ਕੇ veggies ਲੈ ਆਵਾਂਗਾ, ਤੁਸੀਂ rest ਕਰੋ।` (rel=True, add=False, leak=False)
- `D_contrast_rule3`: r1: `ਚਾਚੀ ਜੀ, ਅੱਜ evening ਮੈਂ market ਜਾ ਕੇ ਸਬਜ਼ੀਆਂ ਲੈ ਆਵਾਂਗਾ, ਤੁਸੀਂ rest ਕਰੋ।` (rel=False, add=False, leak=False) | r2: `ਚਾਚੀ ਜੀ, ਅੱਜ evening ਮੈਂ market ਜਾ ਕੇ veggies ਲੈ ਆਵਾਂਗਾ, ਤੁਸੀਂ rest ਕਰੋ।` (rel=True, add=False, leak=False)

## Winner & Recommendation: **`B_no_translit_rel`**

The raw `relation_ok` column is misleading because the LLM judge mistakenly passed phonetic transliterations on `A_base` (`अत्त`, `अत्तिगॆ`, `अत्ते`), while flagging real native Hindi kinship words (`भाभी`, `सासू माँ`) on `B_no_translit_rel` as ambiguous. Inspecting every leak verbatim shows **`B_no_translit_rel` fixed 4/4 (100%) transliteration leaks with zero regressions**:

| Item | Direction | `A_base` (transliterated) | `B_no_translit_rel` (native kinship) |
| :--- | :--- | :--- | :--- |
| `IL27` | `kn-IN -> hi-IN` | `अत्तिगॆ` *(judge falsely scored `rel=True`)* | **`भाभी`** |
| `IL29` | `kn-IN -> hi-IN` | `अत्ते` *(4th leak, missed by regex)* | **`सासू माँ`** *(matches `gloss_en`: MIL)* |
| `IL03` | `ta-IN -> hi-IN` | `अत्त` *(judge falsely scored `rel=True`)* | **`चाची`** |
| `IL22` | `ta-IN -> pa-IN` | `ਅੱਥੇ` *(`rel=False`)* | **`ਚਾਚੀ` / `ਚਾਚੀ ਜੀ`** *(`rel=True`)* |

- **Quality:** highest meaning (**`4.83/5`** vs `4.73`), lowest added content (**`1.0/15`** vs `1.5`), tied best respect (**`15.0/15`**), tied best names (**`14.0/15`**), **`0.0`** transliteration leaks (vs `3.0+`).
- **Latency:** fastest — **`285.9 / 500.0 ms`** (p50/p90) vs `A_base` **`297.9 / 505.6 ms`**, `C` `308.5 / 539.4 ms`, `D` `344.0 / 678.6 ms`.
- **Drop-in Rule `(2)` replacement for `calls_translator/sarvam_client.py` (no word lists):**
  > `(2) Family relation words are NOT proper names: never copy or transliterate the source relation word into the target script. Always replace it with the target language's own everyday spoken word for that exact same family relation (a daughter-in-law stays a daughter-in-law, never wife, granddaughter, aunt or mother-in-law).`

