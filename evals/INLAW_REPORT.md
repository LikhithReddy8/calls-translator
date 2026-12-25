# M28 Two-States In-Law Evaluation Report

Live round-trip: `source TEXT → premium-TTS (fallback flash/v3) → saaras:v4 STT → sarvam-105b translate (mayura hedge) → live bulbul TTS → saaras:v4 STT-back`.

## Summary

- **Items tested:** `30` across 6 non-English pairs (`ta⇄hi`, `kn⇄te`, `bn⇄ml`, `mr⇄gu`, `pa⇄ta`, `kn⇄hi`)
- **Mean meaning score:** **`4.63 / 5.00`**
- **Names & numbers preserved:** **`83.3%`** (`25/30`)
- **Respect level OK:** **`83.3%`** (`20/24` checked)
- **Gender verb form OK:** **`33.3%`** (`1/3` checked)
- **Foreign Indic script leaks:** **`0`** items
- **Credits spent (M28 delta):** **`9.1665`** (limit `<= 15.0`)

## Per-Pair Averages

| Pair | Items | Mean (1–5) | Kept Names/# | Respect OK | Gender OK | Foreign Script |
| :--- | ---: | ---: | ---: | ---: | ---: | ---: |
| `ta<->hi` | 5 | 4.8 | 5/5 | 5/5 | 0/1 | 0 |
| `kn<->te` | 5 | 4.8 | 5/5 | 3/4 | 0/0 | 0 |
| `bn<->ml` | 5 | 5.0 | 5/5 | 3/3 | 0/0 | 0 |
| `mr<->gu` | 5 | 4.8 | 5/5 | 3/4 | 1/1 | 0 |
| `pa<->ta` | 5 | 4.0 | 2/5 | 2/3 | 0/1 | 0 |
| `kn<->hi` | 5 | 4.4 | 3/5 | 4/5 | 0/0 | 0 |

## Full Results Table

| ID | Pair | Category | Meaning | Names/# | Respect | Gender | Notes |
| :--- | :--- | :--- | :---: | :---: | :---: | :---: | :--- |
| `IL01` | `ta<->hi` | kinship_respect | 5/5 | PASS | PASS | n/a | ok |
| `IL02` | `ta<->hi` | gender_kinship | 4/5 | PASS | PASS | FAIL | ok |
| `IL03` | `ta<->hi` | colloquial_codemix_place | 5/5 | PASS | PASS | n/a | ok |
| `IL04` | `ta<->hi` | numbers_respect | 5/5 | PASS | PASS | n/a | ok |
| `IL05` | `ta<->hi` | food_codemix | 5/5 | PASS | PASS | n/a | ok |
| `IL06` | `kn<->te` | regional_respect | 5/5 | PASS | PASS | n/a | ok |
| `IL07` | `kn<->te` | regional_place | 5/5 | PASS | n/a | n/a | ok |
| `IL08` | `kn<->te` | food_codemix_kinship | 4/5 | PASS | FAIL | n/a | ok |
| `IL09` | `kn<->te` | numbers_respect | 5/5 | PASS | PASS | n/a | ok |
| `IL10` | `kn<->te` | food_numbers_kinship | 5/5 | PASS | PASS | n/a | ok |
| `IL11` | `bn<->ml` | kinship_respect | 5/5 | PASS | PASS | n/a | ok |
| `IL12` | `bn<->ml` | food_codemix | 5/5 | PASS | n/a | n/a | ok |
| `IL13` | `bn<->ml` | numbers_kinship | 5/5 | PASS | PASS | n/a | ok |
| `IL14` | `bn<->ml` | numbers_kinship | 5/5 | PASS | n/a | n/a | ok |
| `IL15` | `bn<->ml` | place_respect | 5/5 | PASS | PASS | n/a | ok |
| `IL16` | `mr<->gu` | gender_respect | 5/5 | PASS | PASS | n/a | ok |
| `IL17` | `mr<->gu` | food_codemix_kinship | 4/5 | PASS | FAIL | n/a | ok |
| `IL18` | `mr<->gu` | numbers_respect | 5/5 | PASS | PASS | n/a | ok |
| `IL19` | `mr<->gu` | gender_numbers | 5/5 | PASS | PASS | PASS | ok |
| `IL20` | `mr<->gu` | place_codemix | 5/5 | PASS | n/a | n/a | ok |
| `IL21` | `pa<->ta` | food_kinship | 4/5 | FAIL | PASS | n/a | missT=sarson,saag |
| `IL22` | `pa<->ta` | codemix_respect | 5/5 | PASS | PASS | n/a | ok |
| `IL23` | `pa<->ta` | place_numbers | 4/5 | FAIL | n/a | n/a | missT=amritsar |
| `IL24` | `pa<->ta` | regional_food | 3/5 | FAIL | FAIL | n/a | missT=pongal |
| `IL25` | `pa<->ta` | gender_numbers | 4/5 | PASS | n/a | FAIL | ok |
| `IL26` | `kn<->hi` | gender_respect | 5/5 | PASS | PASS | n/a | ok |
| `IL27` | `kn<->hi` | regional_place_food | 4/5 | FAIL | PASS | n/a | missT=bisi |
| `IL28` | `kn<->hi` | food_codemix_respect | 4/5 | FAIL | PASS | n/a | missT=sarson,saag |
| `IL29` | `kn<->hi` | codemix_numbers_respect | 5/5 | PASS | PASS | n/a | ok |
| `IL30` | `kn<->hi` | gender_respect | 4/5 | PASS | FAIL | n/a | ok |

## 5 Worst Real Failures (Manual Audit, Verbatim)

1. **`IL02` (`hi-IN→ta-IN`, kinship hallucination):** `बहू` (*daughter-in-law*) → **`புத்திமதி`** (*"moral advice"*)
   - src: `बहू, मैं बाज़ार से शाम तक आ रही हूँ, चाय बना रखना।`
   - tgt: `புத்திமதி, நான் சாயங்காலம் வரைக்கும் மார்க்கெட்ல இருந்து வர்றேன். டீயை ரெடியா வச்சுக்கோ.`
2. **`IL28` (`hi-IN→kn-IN`, in-law role flip + food translated literally):** `बहू` (*DIL*) → **`ಅತ್ತೆ`** (*MIL*) + `sarson da saag` → **`ಸಾಸಿವೆ ಸೊಪ್ಪು`** (*"mustard leaves"*)
   - src: `बहू, आज lunch में मैंने sarson da saag बनाया है, आप ज़रूर खाएँ।`
   - tgt: `ಅತ್ತೆ, ಇವತ್ತು ಮಧ್ಯಾಹ್ನ ಊಟಕ್ಕೆ ಸಾಸಿವೆ ಸೊಪ್ಪು ಮಾಡಿದ್ದೀನಿ, ನೀವು ಖಂಡಿತ ತಿನ್ನಲೇಬೇಕು.`
3. **`IL17` (`gu-IN→mr-IN`, kinship flip + respect drop):** `વહુ` (*DIL*) → **`बायको`** (*"wife"*) + respectful `તમે` → informal `ये`
   - src: `વહુ, આજે મેં fresh dhokla બનાવ્યા છે, તમે જલ્દી ખાવા આવો.`
   - tgt: `बायको, आज मी फ्रेश ढोकळा बनवलाय, लवकर जेवायला ये.`
4. **`IL25` (`pa-IN→ta-IN`, kinship flip):** `ਨੂੰਹ` (*DIL*) → **`பேத்தி`** (*"granddaughter"*)
   - src: `ਨੂੰਹ, ਮੈਂ ਸ਼ਾਮ 5 ਵਜੇ ਘਰ ਆ ਰਹੀ ਹਾਂ, ਚਾਹ ਤਿਆਰ ਰੱਖਣਾ।`
   - tgt: `பேத்தி, நான் சாயங்காலம் 5 மணிக்கு வீட்டுக்கு வர்றேன், டீ ரெடியா வைங்க.`
5. **`IL21` (`pa-IN→ta-IN`, dish translated literally + kinship shift):** `sarson da saag` → **`கடுகு கீரை`** (*"mustard greens"*) + `ਬੇਟਾ` → **`பாப்பா`** (*"baby"*)
   - src: `ਬੇਟਾ, ਅੱਜ ਮੈਂ ਘਰ ਵਿੱਚ sarson da saag ਬਣਾਇਆ ਹੈ, ਤੁਸੀਂ ਆ ਕੇ ਖਾਓ।`
   - tgt: `பாப்பா, இன்னைக்கு நான் வீட்ல கடுகு கீரை செஞ்சுருக்கேன், வந்து சாப்பிடுங்க.`

*(Additional real kinship bugs: `IL30` `hi→kn` `बहू` → `ಭಾವಿ`, `IL08` `kn→te` `ಅತ್ತಿಗೆ` [SIL] → `అత్తయ్యగారూ` [MIL], `IL24` `ta→pa` `வெண்பொங்கல்` → `ਵੇਂਗ ਪੋਂਗਲ਼`. Note: `IL23` `அம்ரித்சர்` and `IL27` `बिसिबेळ` were minor transliteration/spelling variants — **all numbers `650`, `500`, `130/85`, `120/80`, `5 ml`, `4:30`, `5`, `6` survived 100%** and **0 foreign Indic scripts leaked**.)*
