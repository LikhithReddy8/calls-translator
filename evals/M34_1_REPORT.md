# M34.1 — Deterministic Relation Oracle Re-grade (0 API calls)

- **Oracle data:** Added `accept_relation` lists to `27/30` items in `evals/inlaw_pack.json` (test oracle only; `calls_translator/*.py` untouched).
- **Matching:** ZWJ/ZWNJ/BOM + combining nukta stripped via NFD→filter→NFC (`mt_harness.normalize_for_relation`); Indic token-boundary checked; falls back to LLM judge only when `accept_relation` is empty.
- **API calls spent:** `0` (`0.0000 cr`).

| Run | Repeats | LLM-Judge Rel OK (70) | Oracle Rel OK (70) | Oracle Rel OK (inlaw 30) | Oracle Perfect (70) |
| :--- | :---: | :---: | :---: | :---: | :---: |
| `base_r3` | 3 | 66.67/70 | **63.67/70** | **24.0/30** (24–24) | 60.33/70 |
| `rule2b_r2` | 2 | 66.5/70 | **66.5/70** | **27.0/30** (27–27) | 63.0/70 |

## Every Failing Output (11 unique)

- **`base_r3` · IL01 (`ta-IN->hi-IN`)**
  - SRC: `அத்தை, நீங்க சாப்பிட்டீங்களா? நான் இப்போ சமையல் முடிச்சிட்டேன்.`
  - TGT: `चाची, आपने खाना खा लिया? मैंने अभी खाना बना लिया है।`
  - Expected any of: `सास, सासू माँ, सासू मां, सासजी, सास जी, माँजी, मांजी, माँ जी, मां जी, मम्मी जी, मम्मीजी, बुआ, बुआ जी, बुआजी`
- **`base_r3` · IL03 (`ta-IN->hi-IN`)**
  - SRC: `அத்த, நாம நாளைக்கு Madurai Meenakshi Temple போயிட்டு வரலாம், super-ஆ இருக்கும்!`
  - TGT: `अत्त, हम कल Madurai Meenakshi Temple होकर आ सकते हैं, super होगा!`
  - Expected any of: `सास, सासू माँ, सासू मां, सासजी, सास जी, माँजी, मांजी, माँ जी, मां जी, मम्मी जी, मम्मीजी, बुआ, बुआ जी, बुआजी`
- **`base_r3` · IL22 (`ta-IN->pa-IN`)**
  - SRC: `அத்தை, இன்னைக்கு evening நான் market-க்கு போய் veggies வாங்கிட்டு வர்றேன், நீங்க rest எடுங்க.`
  - TGT: `ਅੱਥੇ, ਅੱਜ evening ਮੈਂ market ਜਾ ਕੇ veggies ਲੈ ਆਵਾਂਗੀ, ਤੁਸੀਂ rest ਕਰੋ।`
  - Expected any of: `ਸੱਸ, ਸੱਸ ਜੀ, ਸੱਸੂ ਮਾਂ, ਸੱਸੂ, ਭੂਆ, ਭੂਆ ਜੀ, ਬੀਜੀ, ਮੰਮੀ ਜੀ, ਮਾਂ ਜੀ`
- **`base_r3` · IL22 (`ta-IN->pa-IN`)**
  - SRC: `அத்தை, இன்னைக்கு evening நான் market-க்கு போய் veggies வாங்கிட்டு வர்றேன், நீங்க rest எடுங்க.`
  - TGT: `ਅੱਥੇ, ਅੱਜ evening ਮੈਂ market ਜਾ ਕੇ veggies ਲੈ ਆਵਾਂਗਾ, ਤੁਸੀਂ rest ਕਰੋ।`
  - Expected any of: `ਸੱਸ, ਸੱਸ ਜੀ, ਸੱਸੂ ਮਾਂ, ਸੱਸੂ, ਭੂਆ, ਭੂਆ ਜੀ, ਬੀਜੀ, ਮੰਮੀ ਜੀ, ਮਾਂ ਜੀ`
- **`base_r3` · IL23 (`pa-IN->ta-IN`)**
  - SRC: `ਅੰਮੀ ਜੀ, Amritsar ਤੋਂ ਆਉਣ ਵੇਲੇ Dolo 650 ਅਤੇ 500 mg ਗੋਲੀ ਲੈ ਆਉਣਾ।`
  - TGT: `அம்மி ஜி, Amritsar-ல இருந்து வரும்போது Dolo 650 மற்றும் 500 mg மாத்திரை வாங்கிட்டு வாங்க.`
  - Expected any of: `அம்மா, அம்மாஜி, தாயே`
- **`base_r3` · IL27 (`kn-IN->hi-IN`)**
  - SRC: `ಅತ್ತಿಗೆ, ನೀವ್ ನಾಳೆ Jayanagar ಬರ್ತೀರಾ? ಅಲ್ಲಿ ಬಿಸಿ ಬೇಳೆ ಬಾತ್ ತಿನ್ನೋಣ.`
  - TGT: `अत्तिगॆ, आप कल Jayanagar आएँगी? वहाँ बिसि बेळॆ बात् खाएंगे।`
  - Expected any of: `भाभी, भाभी जी, भाभीजी`
- **`base_r3` · IL29 (`kn-IN->hi-IN`)**
  - SRC: `ಅತ್ತೆ, ನೀವು BP tablet 500 mg ಮತ್ತು Dolo 650 ತಗೊಂಡ್ರಾ?`
  - TGT: `अत्ते, आपने BP tablet 500 mg और Dolo 650 ली क्या?`
  - Expected any of: `सास, सासू माँ, सासू मां, सासजी, सास जी, माँजी, मांजी, माँ जी, मां जी, बुआ, बुआ जी, बुआजी`
- **`base_r3` · IL29 (`kn-IN->hi-IN`)**
  - SRC: `ಅತ್ತೆ, ನೀವು BP tablet 500 mg ಮತ್ತು Dolo 650 ತಗೊಂಡ್ರಾ?`
  - TGT: `अत्ते, आपने BP tablet 500 mg और Dolo 650 लिया?`
  - Expected any of: `सास, सासू माँ, सासू मां, सासजी, सास जी, माँजी, मांजी, माँ जी, मां जी, बुआ, बुआ जी, बुआजी`
- **`rule2b_r2` · IL01 (`ta-IN->hi-IN`)**
  - SRC: `அத்தை, நீங்க சாப்பிட்டீங்களா? நான் இப்போ சமையல் முடிச்சிட்டேன்.`
  - TGT: `चाची, आपने खाना खा लिया? मैंने अभी खाना बना लिया है।`
  - Expected any of: `सास, सासू माँ, सासू मां, सासजी, सास जी, माँजी, मांजी, माँ जी, मां जी, मम्मी जी, मम्मीजी, बुआ, बुआ जी, बुआजी`
- **`rule2b_r2` · IL03 (`ta-IN->hi-IN`)**
  - SRC: `அத்த, நாம நாளைக்கு Madurai Meenakshi Temple போயிட்டு வரலாம், super-ஆ இருக்கும்!`
  - TGT: `चाची, हम कल Madurai Meenakshi Temple होकर आ सकते हैं, super होगा!`
  - Expected any of: `सास, सासू माँ, सासू मां, सासजी, सास जी, माँजी, मांजी, माँ जी, मां जी, मम्मी जी, मम्मीजी, बुआ, बुआ जी, बुआजी`
- **`rule2b_r2` · IL22 (`ta-IN->pa-IN`)**
  - SRC: `அத்தை, இன்னைக்கு evening நான் market-க்கு போய் veggies வாங்கிட்டு வர்றேன், நீங்க rest எடுங்க.`
  - TGT: `ਚਾਚੀ ਜੀ, ਅੱਜ evening ਮੈਂ market ਜਾ ਕੇ veggies ਲੈ ਆਵਾਂਗਾ, ਤੁਸੀਂ rest ਕਰੋ।`
  - Expected any of: `ਸੱਸ, ਸੱਸ ਜੀ, ਸੱਸੂ ਮਾਂ, ਸੱਸੂ, ਭੂਆ, ਭੂਆ ਜੀ, ਬੀਜੀ, ਮੰਮੀ ਜੀ, ਮਾਂ ਜੀ`

## Key Takeaway

- Rule B (`1f03662`) **eliminated 100% of transliteration leaks** (`IL03` `अत्त`, `IL22` `ਅੱਥੇ`, `IL23` `அம்மி ஜி`, `IL27` `अत्तिगॆ`, `IL29` `अत्ते`), lifting inlaw `relation_ok` from **`24.0/30` → `27.0/30`** (+3 items).
- Every remaining failure in `rule2b_r2` (`3/30`: `IL01`, `IL03`, `IL22`) is Tamil **`அத்தை`** (father's sister / mother-in-law) being mapped to **`चाची` / `ਚਾਚੀ ਜੀ`** (father's brother's wife) instead of `बुआ` / `सास` / `ਭੂਆ` / `ਸੱਸ`.
