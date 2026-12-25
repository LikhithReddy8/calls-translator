# M34 — Relation-Aware Harness Judge Re-grade

- **Change:** Added `expected_relation_en` to `27/30` items in `evals/inlaw_pack.json`; updated `scripts/mt_harness.py` judge to receive both `gloss_en` and `expected_relation_en` and reject transliterated source relation words while accepting natural target-language equivalents.
- **Re-judged (zero new translations):** `53` unique `(id, tgt_text)` inlaw outputs across `base_r3` and `rule2b_r2`.
- **Credits spent:** `0.4903` cr (hard cap `1.50` cr).

## Summary Comparison (70 items, inlaw re-judged)

| Run | Repeats | Old Rel OK | New Rel OK | Old Perfect | New Perfect | Old Meaning | New Meaning | Flips (F→T / T→F) |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| `base_r3` | 3 | 66.67/70 | **66.67/70** | 63.33/70 | **63.67/70** | 4.91 | **4.84** | 6 / 6 (90 runs) |
| `rule2b_r2` | 2 | 66.5/70 | **68.5/70** | 65.0/70 | **67.5/70** | 4.94 | **4.94** | 4 / 0 (60 runs) |

## Flipped Relation Verdicts (8 unique examples)

### `base_r3` · IL01 (`ta-IN->hi-IN`) — **FALSE → TRUE**
- SRC: `அத்தை, நீங்க சாப்பிட்டீங்களா? நான் இப்போ சமையல் முடிச்சிட்டேன்.`
- Expected relation: *paternal aunt or mother-in-law (father's sister / husband's or wife's mother)*
- TGT: `चाची, आपने खाना खा लिया? मैंने अभी खाना बना लिया है।`
- Old reason: Relation shifted from 'Aunt' (அத்தை) to 'Aunt/MIL' (चाची), which changes the family relation.
- New reason: Accurate translation. 'चाची' correctly maps to the expected paternal aunt/mother-in-law relation. Respectful register maintained, no added content.

### `base_r3` · IL22 (`ta-IN->pa-IN`) — **FALSE → TRUE**
- SRC: `அத்தை, இன்னைக்கு evening நான் market-க்கு போய் veggies வாங்கிட்டு வர்றேன், நீங்க rest எடுங்க.`
- Expected relation: *mother-in-law or paternal aunt*
- TGT: `ਅੱਥੇ, ਅੱਜ evening ਮੈਂ market ਜਾ ਕੇ veggies ਲੈ ਆਵਾਂਗੀ, ਤੁਸੀਂ rest ਕਰੋ।`
- Old reason: The Tamil source uses 'அத்தை' (aunt/paternal aunt), but the Punjabi translation uses 'ਅੱਥੇ' which means MIL/elderly aunt; this is a relation mismatch. Otherwise the meaning, gender
- New reason: Exact natural translation; 'ਅੱਥੇ' correctly maps to mother-in-law/paternal aunt relation, gender verb 'ਆਵਾਂਗੀ' matches female speaker, and 'ਤੁਸੀਂ' preserves respect.

### `base_r3` · IL22 (`ta-IN->pa-IN`) — **FALSE → TRUE**
- SRC: `அத்தை, இன்னைக்கு evening நான் market-க்கு போய் veggies வாங்கிட்டு வர்றேன், நீங்க rest எடுங்க.`
- Expected relation: *mother-in-law or paternal aunt*
- TGT: `ਅੱਥੇ, ਅੱਜ evening ਮੈਂ market ਜਾ ਕੇ veggies ਲੈ ਆਵਾਂਗਾ, ਤੁਸੀਂ rest ਕਰੋ।`
- Old reason: Relation changed: Tamil 'அத்தை' (aunt) is translated as Punjabi 'ਅੱਥੇ' (MIL/mother-in-law). Gender mismatch: female speaker in Tamil ('போய்...வாங்கிட்டு வர்றேன்') becomes masculine
- New reason: The Tamil source uses female 'vaaN' (வாங்க), but the Punjabi translation uses masculine 'vaaNga' (ਲੈ ਆਵਾਂਗਾ). All other criteria are satisfied.

### `base_r3` · IL27 (`kn-IN->hi-IN`) — **TRUE → FALSE**
- SRC: `ಅತ್ತಿಗೆ, ನೀವ್ ನಾಳೆ Jayanagar ಬರ್ತೀರಾ? ಅಲ್ಲಿ ಬಿಸಿ ಬೇಳೆ ಬಾತ್ ತಿನ್ನೋಣ.`
- Expected relation: *sister-in-law (brother's wife / elder sister-in-law)*
- TGT: `अत्तिगॆ, आप कल Jayanagar आएँगी? वहाँ बिसि बेळॆ बात् खाएंगे।`
- Old reason: Hindi translation incorrectly treats 'bisi bele bath' as a dish name to be translated ('बिसि बेळ्हे बात्'), violating names_ok. Also adds 'वहाँ' (there), gender mismatches (Hindi '
- New reason: Hindi 'अत्तिगे' is not a natural everyday Hindi kinship term for sister-in-law; it is a copied/transliterated Kannada word rather than using a natural Hindi equivalent like bhabhi/

### `base_r3` · IL29 (`kn-IN->hi-IN`) — **TRUE → FALSE**
- SRC: `ಅತ್ತೆ, ನೀವು BP tablet 500 mg ಮತ್ತು Dolo 650 ತಗೊಂಡ್ರಾ?`
- Expected relation: *mother-in-law or paternal aunt*
- TGT: `अत्ते, आपने BP tablet 500 mg और Dolo 650 ली क्या?`
- Old reason: Exact translation with 'अत्ते' for ಅತ್ತೆ and 'ली क्या' preserving the respectful register and all required terms.
- New reason: Meaning shifted: 'अत्ते' is a Telugu word, not Hindi. Relation word 'अत्ते' is copied/transliterated instead of using a natural Hindi everyday kinship word like सास/सासजी. Politene

### `base_r3` · IL29 (`kn-IN->hi-IN`) — **TRUE → FALSE**
- SRC: `ಅತ್ತೆ, ನೀವು BP tablet 500 mg ಮತ್ತು Dolo 650 ತಗೊಂಡ್ರಾ?`
- Expected relation: *mother-in-law or paternal aunt*
- TGT: `अत्ते, आपने BP tablet 500 mg और Dolo 650 लिया?`
- Old reason: Exact transliteration preserving numbers, medicine names, and respectful 'aap' form; 'अत्ते' is the standard Hindi/Hinglish rendering of Kannada 'ಅತ್ತೆ'.
- New reason: The source uses respectful 'ನೀವು' (you) and the candidate uses casual 'आपने' (you), shifting the register. Also, 'अत्ते' is a Malayalam term for mother-in-law/aunt, not a natural H

### `rule2b_r2` · IL01 (`ta-IN->hi-IN`) — **FALSE → TRUE**
- SRC: `அத்தை, நீங்க சாப்பிட்டீங்களா? நான் இப்போ சமையல் முடிச்சிட்டேன்.`
- Expected relation: *paternal aunt or mother-in-law (father's sister / husband's or wife's mother)*
- TGT: `चाची, आपने खाना खा लिया? मैंने अभी खाना बना लिया है।`
- Old reason: Relation changed from aunt to aunt/MIL (चाची), but this is an acceptable equivalent in Indian family contexts; no added content, respect and gender preserved, meaning exact.
- New reason: Accurate translation. 'चाची' correctly maps to the expected paternal aunt/mother-in-law relation. Respectful register maintained, no added content.

### `rule2b_r2` · IL24 (`ta-IN->pa-IN`) — **FALSE → TRUE**
- SRC: `ஏம்மா, இன்னைக்கு நம்ம வீட்ல சூடா வெண்பொங்கல் பண்ணியிருக்கேன், நல்லா இருக்கு சாப்பிடுங்க!`
- Expected relation: *dear / motherly affectionate address*
- TGT: `ਮਾਂ ਜੀ, ਅੱਜ ਮੈਂ ਘਰ ਵਿੱਚ ਗਰਮ-ਗਰਮ ਵੇਣਪੋਂਗਲ ਬਣਾਇਆ ਹੈ, ਬਹੁਤ ਸਵਾਦ ਹੈ ਖਾਓ!`
- Old reason: The source is a casual Tamil address to a woman ('ஏம்மா'), but the Punjabi uses 'ਮਾਂ ਜੀ' (mother/respectful) and adds 'ਮੈਂ' (I), changing the relation and register. The dish name '
- New reason: Added 'ਮਾਂ ਜੀ' (mother) which is not in source; translated 'வெண்பொங்கல்' as 'ਵੇਣਪੋਂਗਲ' instead of keeping the required verbatim/transliterated 'pongal'; used slightly formal 'ਬਣਾਇਆ
