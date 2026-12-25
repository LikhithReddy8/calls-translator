# M71 — Final Night Live Smoke Regression (`127.0.0.1:8000`)

- **Credits spent:** `1.5818` cr (cap `2.00` cr).
- **Gzip on `GET /`:** `True`.
- **Memory ID (`96-bit`):** `Mh05L5b6g0MU-yWf` (`len=16`), `owner_listed=True`, `other_listed=False`.
- **Call 1 summary:** `The caller asked if the callee took Dolo 650 after lunch. The callee confirmed they had just eaten and reported that their BP is good.`
- **Server `/api/status` `turn_health`:** `{"window": 50, "turns": 13, "errors": 0, "fallbacks": 0, "error_rate": 0.0}`.
- **Issues across 10 turns:** `0` (`10/10` ok).

| Leg | Direction | Audio (B) | `clip_EOS→Audio` / `vad` | Source (`src_text`) | Caption (`tgt_text`) | Extra Caps | Issues |
|---|---|---:|---:|---|---|---:|---|
| Call 1.1 | `en-IN→kn-IN` | 94600 | 733.3 / 433 ms | `Did you take your Dolo 650 after lunch?` | `ಊಟ ಆದ್ಮೇಲೆ ನಿಮ್ಮ Dolo 650 ತಗೊಂಡ್ರಾ?` | 0 | none |
| Call 1.2 | `kn-IN→en-IN` | 88000 | 554.8 / 210 ms | `ಹೌದು ಮಗು ಈಗ ತಿಂದೆ ಬಿ ಪಿ ಚೆನ್ನಾಗಿದೆ` | `Yes child, I just ate, BP is good.` | 0 | none |
| Call 2.1 | `hi-IN→ta-IN` | 125400 | 720.7 / 467 ms | `रात को एक गोली डोलो 650 ले लेना।` | `ராத்திரி ஒரு மாத்திரை Dolo 650 எடுத்துக்கோங்க.` | 0 | none |
| Call 2.2 | `ta-IN→hi-IN` | 103400 | 869.0 / 500 ms | `கண்ணா, ஈகோஸ்ப்ரின் 75 மில்லிகிராம் சாப்பிட்டீங்களா?` | `कन्ना, ईगोस्प्रिन् 75 मिलीग्राम खा लिया?` | 0 | none |
| Call 3.1 | `en-IN→hi-IN` | 125400 | 761.9 / 441 ms | `Thatha, Amma said she will bring metformin tomorrow morning.` | `दादा, अम्मा ने कहा कि वो कल सुबह मेटफॉर्मिन लाएंगी।` | 0 | none |
| Call 3.2 | `hi-IN→en-IN` | 107800 | 461.1 / 182 ms | `पापा मेरा बीपी एक सौ तीस बाय पचासी है` | `Papa, my BP is 130 by 85.` | 0 | none |
| Call 4.1 | `te-IN→en-IN` | 92400 | 424.9 / 168 ms | `ఉదయం ఐదు మిల్లలీటర్ సిరప్ తీసుకోండి` | `Take 5 ml of syrup in the morning.` | 0 | none |
| Call 4.2 | `en-IN→te-IN` | 116600 | 721.5 / 420 ms | `Did you take your Dolo 650 after lunch?` | `లంచ్ తర్వాత డోలో 650 వేశావా?` | 0 | none |
| Call 5.1 | `mr-IN→en-IN` | 46200 | -8265.1 / 161 ms | `तुम्ही सकाळी` | `You in the morning,` | 0 | none |
| Call 5.2 | `en-IN→mr-IN` | 147400 | 781.0 / 461 ms | `Thatha, Amma said she will bring metformin tomorrow morning.` | `आजोबा, आजी म्हणाली की ती उद्या सकाळी मेटफॉर्मिन आणेल.` | 0 | none |

## Claude review (Dec 26 02:25)
- 10/10 turns returned caption + audio, no false dose warnings, no foreign-script letters; memory id 16 chars and owner-only listing confirmed.
- Call 5.1 mr→en: Saaras returned only `तुम्ही सकाळी` for the whole clip (no follow-up caption), so the half sentence starts at STT, not in our code. Worth a dedicated look at that clip.
- Call 5.2 en→mr: "Amma said" became `आजी` (grandmother) instead of `आई` (mother); the previous run gave `आई`. Model variance on a family word, same class as FEEDBACK #16.
- Run 1 hit the daily per-IP demo cap (429) from tonight's local testing: the limiter works; restarted the server to reset it.
