# M266 — Back-Translation Check for Tonight's New i18n Phrases (Dec 27, 2026)

- **Scope:** 10 keys added since M237 (`sayAgain`, `sayAgainAria`, `waitTurn`, `tapToResume`, `lang_en`, `movedToAnotherScreen`, `callLinkEnded`, `noAnswerYet`, `sendLinkAgain`, `waitingForJoin`).
- **Method:** `TranslateClient.translate(..., src_lang, "en-IN", use_glossary=False, note="m266:backcheck")` (`mayura:v1`, 1 batch call per language).
- **Credits:** `101.2016` → `101.6636` (**`0.4620` credits spent**, stopped at the `0.5` credit cap after `kn-IN`).
- **Not run (stopped at 0.5-credit cap):** `hi-IN`, `te-IN`, `ta-IN`, `ml-IN`, `mr-IN`, `bn-IN`, `gu-IN`, `pa-IN`, `od-IN`.
- **Result (`kn-IN`):** `8` **OK**, `2` **CHECK** (`waitTurn`, `waitingForJoin`).

| Key | Language | Our text (`web/i18n.js`) | Back-translation (`mayura:v1`) | Status |
|---|---|---|---|---|
| `sayAgain` | `kn-IN` | `↻ ಮತ್ತೊಮ್ಮೆ ಹೇಳಿ` | Say it again. | **OK** |
| `sayAgainAria` | `kn-IN` | `ಮತ್ತೊಮ್ಮೆ ಕೇಳಿ` | Listen again. | **OK** |
| `waitTurn` | `kn-IN` | `ತಡೆಯಿರಿ — ಅವರು ಮಾತನಾಡುತ್ತಿದ್ದಾರೆ` | Stop them — they are speaking. | **CHECK** (`ತಡೆಯಿರಿ` back-translated as "Stop them" rather than "Wait") |
| `tapToResume` | `kn-IN` | `🔊 ಕರೆ ಕೇಳಲು ಇಲ್ಲಿ ಒತ್ತಿ` | Press here to hear the call. | **OK** |
| `lang_en` | `kn-IN` | `ಇಂಗ್ಲಿಷ್` | English. | **OK** |
| `movedToAnotherScreen` | `kn-IN` | `ಈ ಕರೆ ಬೇರೆ ಪರದೆಯಲ್ಲಿ ತೆರೆದಿದೆ.` | This call is open on a different screen. | **OK** |
| `callLinkEnded` | `kn-IN` | `ಈ ಕರೆ ಲಿಂಕ್ ಮುಗಿದಿದೆ.` | This call is disconnected. | **OK** |
| `noAnswerYet` | `kn-IN` | `ಇನ್ನೂ ಉತ್ತರವಿಲ್ಲ. ಮತ್ತೆ ಲಿಂಕ್ ಕಳುಹಿಸಬೇಕೇ?` | We still haven't got an answer. Should I send the link again? | **OK** |
| `sendLinkAgain` | `kn-IN` | `ಮತ್ತೆ ಲಿಂಕ್ ಕಳುಹಿಸಿ` | Send the link again. | **OK** |
| `waitingForJoin` | `kn-IN` | `ಅವರು ಸೇರಲು ಕಾಯುತ್ತಿದೆ…` | They are waiting to join… | **CHECK** (`ಕಾಯುತ್ತಿದೆ` ambiguous subject; back-translated as "They are waiting" instead of "Waiting for them") |

*(Note: `mayura` merged lines 6–9 in the batch output into one paragraph and emitted line 10 separately; each sentence above is aligned to its source line.)*

## Follow-up (Claude, 01:15 IST Dec 27)
- Both CHECK rows fixed in `web/i18n.js` (and `docs/REAL_PHONE_TEST.md`): `waitTurn` → `ಸ್ವಲ್ಪ ಕಾಯಿರಿ — ಅವರು ಮಾತನಾಡುತ್ತಿದ್ದಾರೆ` ("please wait a moment — they are talking"); `waitingForJoin` → `ಅವರು ಸೇರುವವರೆಗೆ ಕಾಯುತ್ತಿದ್ದೇವೆ…` ("we are waiting until they join", same pattern as the existing `waitingForPeer`).
- Cost lesson: `mayura:v1` is billed per character (231 chars = 0.462 credits), so it is NOT the cheap path for checks like this; one LLM call is about 0.004 credits. The other 9 languages are checked in M267 with the LLM path.

---

## M267 — Remaining 9 Languages via LLM (`StreamingLLMTranslator`)

- **Credits:** `101.6636` → `101.7173` (**`0.0537` credits spent**, well under `0.15` cap).
- **Result (90 rows across `hi-IN`, `te-IN`, `ta-IN`, `ml-IN`, `mr-IN`, `bn-IN`, `gu-IN`, `pa-IN`, `od-IN`):** `89` **OK**, `1` **CHECK** (`ta-IN` `waitingForJoin`).

| Key | Language | Our text (`web/i18n.js`) | Back-translation (LLM) | Status |
|---|---|---|---|---|
| `sayAgain` | `hi-IN` | ↻ फिर से कहें | Say it again | **OK** |
| `sayAgainAria` | `hi-IN` | फिर से सुनें | Listen again | **OK** |
| `waitTurn` | `hi-IN` | रुकें — वे बोल रहे हैं | Pause — they are speaking | **OK** |
| `tapToResume` | `hi-IN` | 🔊 कॉल सुनने के लिए यहां दबाएं | Press here to listen to the call | **OK** |
| `lang_en` | `hi-IN` | अंग्रेज़ी | English | **OK** |
| `movedToAnotherScreen` | `hi-IN` | यह कॉल दूसरी स्क्रीन पर खुला है। | This call is open on the second screen. | **OK** |
| `callLinkEnded` | `hi-IN` | यह कॉल लिंक समाप्त हो गया है। | This call link has expired. | **OK** |
| `noAnswerYet` | `hi-IN` | अभी तक कोई जवाब नहीं मिला। क्या लिंक फिर से भेजें? | No response has been received yet. Should the link be sent again? | **OK** |
| `sendLinkAgain` | `hi-IN` | लिंक फिर भेजें | Send the link again | **OK** |
| `waitingForJoin` | `hi-IN` | उनके जुड़ने की प्रतीक्षा है… | Waiting for them to join… | **OK** |
| `sayAgain` | `te-IN` | ↻ మళ్ళీ చెప్పండి | Say it again | **OK** |
| `sayAgainAria` | `te-IN` | మళ్ళీ వినండి | Listen again | **OK** |
| `waitTurn` | `te-IN` | ఆగండి — వారు మాట్లాడుతున్నారు | Wait — they are talking | **OK** |
| `tapToResume` | `te-IN` | 🔊 కాల్ వినడానికి ఇక్కడ నొక్కండి | Tap here to listen to the call | **OK** |
| `lang_en` | `te-IN` | ఇంగ్లీష్ | English | **OK** |
| `movedToAnotherScreen` | `te-IN` | ఈ కాల్ మరొక స్క్రీన్‌లో తెరిచి ఉంది. | This call is open on another screen. | **OK** |
| `callLinkEnded` | `te-IN` | ఈ కాల్ లింక్ ముగిసింది. | This call link has expired. | **OK** |
| `noAnswerYet` | `te-IN` | ఇంకా స్పందన లేదు. మళ్లీ లింక్ పంపాలా? | There is still no response. Should I send the link again? | **OK** |
| `sendLinkAgain` | `te-IN` | మళ్లీ లింక్ పంపండి | Send the link again | **OK** |
| `waitingForJoin` | `te-IN` | వారు చేరడానికి వేచి ఉంది… | Waiting for them to join… | **OK** |
| `sayAgain` | `ta-IN` | ↻ மீண்டும் சொல்லுங்கள் | Say it again | **OK** |
| `sayAgainAria` | `ta-IN` | மீண்டும் கேளுங்கள் | Listen again | **OK** |
| `waitTurn` | `ta-IN` | பொறுங்கள் — அவர்கள் பேசுகிறார்கள் | Wait — they are speaking | **OK** |
| `tapToResume` | `ta-IN` | 🔊 அழைப்பைக் கேட்க இங்கே தட்டவும் | Tap here to listen to the call | **OK** |
| `lang_en` | `ta-IN` | ஆங்கிலம் | English | **OK** |
| `movedToAnotherScreen` | `ta-IN` | இந்த அழைப்பு வேறு திரையில் திறந்துள்ளது. | This call has opened on another screen. | **OK** |
| `callLinkEnded` | `ta-IN` | இந்த அழைப்பு இணைப்பு முடிந்தது. | This call connection is ended. | **OK** |
| `noAnswerYet` | `ta-IN` | இன்னும் பதில் இல்லை. இணைப்பை மீண்டும் அனுப்பவா? | Still no answer. Should I resend the connection? | **OK** |
| `sendLinkAgain` | `ta-IN` | இணைப்பை மீண்டும் அனுப்பு | Resend connection | **OK** |
| `waitingForJoin` | `ta-IN` | அவர்கள் இணையக் காத்திருக்கிறது… | Waiting for the internet… | **CHECK** (`இணைய` read as internet instead of join) |
| `sayAgain` | `ml-IN` | ↻ വീണ്ടും പറയൂ | Say it again | **OK** |
| `sayAgainAria` | `ml-IN` | വീണ്ടും കേൾക്കുക | Play again | **OK** |
| `waitTurn` | `ml-IN` | കാത്തിരിക്കൂ — അവർ സംസാരിക്കുകയാണ് | Wait — they are talking | **OK** |
| `tapToResume` | `ml-IN` | 🔊 കോൾ കേൾക്കാൻ ഇവിടെ തൊടുക | Tap here to listen to the call | **OK** |
| `lang_en` | `ml-IN` | ഇംഗ്ലീഷ് | English | **OK** |
| `movedToAnotherScreen` | `ml-IN` | ഈ കോൾ മറ്റൊരു സ്ക്രീനിൽ തുറന്നിട്ടുണ്ട്. | This call is open on another screen. | **OK** |
| `callLinkEnded` | `ml-IN` | ഈ കോൾ ലിങ്ക് അവസാനിച്ചു. | This call link has expired. | **OK** |
| `noAnswerYet` | `ml-IN` | ഇതുവരെ മറുപടിയില്ല. ലിങ്ക് വീണ്ടും അയക്കണോ? | There is no reply yet. Do you want to resend the link? | **OK** |
| `sendLinkAgain` | `ml-IN` | ലിങ്ക് വീണ്ടും അയക്കുക | Resend link | **OK** |
| `waitingForJoin` | `ml-IN` | അവർ ചേരാൻ കാത്തിരിക്കുന്നു… | Waiting for them to join… | **OK** |
| `sayAgain` | `mr-IN` | ↻ पुन्हा सांगा | Say it again | **OK** |
| `sayAgainAria` | `mr-IN` | पुन्हा ऐका | Listen again | **OK** |
| `waitTurn` | `mr-IN` | थांबा — ते बोलत आहेत | Wait — they are speaking | **OK** |
| `tapToResume` | `mr-IN` | 🔊 कॉल ऐकण्यासाठी येथे दाबा | Press here to listen to the call | **OK** |
| `lang_en` | `mr-IN` | इंग्रजी | English | **OK** |
| `movedToAnotherScreen` | `mr-IN` | हा कॉल दुसऱ्या स्क्रीनवर सुरू आहे. | This call is running on another screen. | **OK** |
| `callLinkEnded` | `mr-IN` | ही कॉल लिंक संपली आहे. | This call link has expired. | **OK** |
| `noAnswerYet` | `mr-IN` | अजून उत्तर नाही. लिंक पुन्हा पाठवायची का? | No answer yet. Should the link be sent again? | **OK** |
| `sendLinkAgain` | `mr-IN` | लिंक पुन्हा पाठवा | Resend link | **OK** |
| `waitingForJoin` | `mr-IN` | ते सामील होण्याची प्रतीक्षा आहे… | Waiting for them to join… | **OK** |
| `sayAgain` | `bn-IN` | ↻ আবার বলুন | Say it again | **OK** |
| `sayAgainAria` | `bn-IN` | আবার শুনুন | Listen again | **OK** |
| `waitTurn` | `bn-IN` | থামুন — উনি কথা বলছেন | Stop — he's speaking | **OK** |
| `tapToResume` | `bn-IN` | 🔊 কল শুনতে এখানে চাপুন | Press here to listen to the call | **OK** |
| `lang_en` | `bn-IN` | ইংরেজি | English | **OK** |
| `movedToAnotherScreen` | `bn-IN` | এই কলটি অন্য স্ক্রিনে খোলা আছে। | This call is open on another screen. | **OK** |
| `callLinkEnded` | `bn-IN` | এই কলের লিংক শেষ হয়েছে। | The link for this call has expired. | **OK** |
| `noAnswerYet` | `bn-IN` | এখনো কোনো উত্তর নেই। আবার লিংক পাঠাবেন? | There's still no answer. Should we send the link again? | **OK** |
| `sendLinkAgain` | `bn-IN` | আবার লিংক পাঠান | Send the link again | **OK** |
| `waitingForJoin` | `bn-IN` | উনি যোগ দেওয়ার অপেক্ষায়… | Waiting for him to join… | **OK** |
| `sayAgain` | `gu-IN` | ↻ ફરીથી કહો | Say it again | **OK** |
| `sayAgainAria` | `gu-IN` | ફરીથી સાંભળો | Listen again | **OK** |
| `waitTurn` | `gu-IN` | થોભો — તેઓ બોલી રહ્યા છે | Stop — they are speaking | **OK** |
| `tapToResume` | `gu-IN` | 🔊 કોલ સાંભળવા અહીં દબાવો | Press here to listen to the call | **OK** |
| `lang_en` | `gu-IN` | અંગ્રેજી | English | **OK** |
| `movedToAnotherScreen` | `gu-IN` | આ કોલ બીજી સ્ક્રીન પર ખુલ્લો છે. | This call is open on another screen. | **OK** |
| `callLinkEnded` | `gu-IN` | આ કોલ લિંક સમાપ્ત થઈ ગઈ છે. | This call link has expired. | **OK** |
| `noAnswerYet` | `gu-IN` | હજુ સુધી જવાબ મળ્યો નથી. લિંક ફરી મોકલવી છે? | No reply has been received yet. Do you want to send the link again? | **OK** |
| `sendLinkAgain` | `gu-IN` | લિંક ફરી મોકલો | Send the link again | **OK** |
| `waitingForJoin` | `gu-IN` | તેઓ જોડાય તેની રાહ જોવાઈ રહી છે… | Waiting for them to join… | **OK** |
| `sayAgain` | `pa-IN` | ↻ ਦੁਬਾਰਾ ਕਹੋ | Say it again | **OK** |
| `sayAgainAria` | `pa-IN` | ਦੁਬਾਰਾ ਸੁਣੋ | Listen again | **OK** |
| `waitTurn` | `pa-IN` | ਰੁਕੋ — ਉਹ ਬੋਲ ਰਹੇ ਹਨ | Stop — they are speaking | **OK** |
| `tapToResume` | `pa-IN` | 🔊 ਕਾਲ ਸੁਣਨ ਲਈ ਇੱਥੇ ਦਬਾਓ | Press here to listen to the call | **OK** |
| `lang_en` | `pa-IN` | ਅੰਗਰੇਜ਼ੀ | English | **OK** |
| `movedToAnotherScreen` | `pa-IN` | ਇਹ ਕਾਲ ਦੂਜੀ ਸਕ੍ਰੀਨ ’ਤੇ ਖੁੱਲ੍ਹੀ ਹੈ। | This call has opened on a second screen. | **OK** |
| `callLinkEnded` | `pa-IN` | ਇਹ ਕਾਲ ਲਿੰਕ ਖਤਮ ਹੋ ਗਿਆ ਹੈ। | This call link has expired. | **OK** |
| `noAnswerYet` | `pa-IN` | ਅਜੇ ਤੱਕ ਕੋਈ ਜਵਾਬ ਨਹੀਂ। ਕੀ ਲਿੰਕ ਦੁਬਾਰਾ ਭੇਜੀਏ? | There is no response yet. Should we send the link again? | **OK** |
| `sendLinkAgain` | `pa-IN` | ਲਿੰਕ ਦੁਬਾਰਾ ਭੇਜੋ | Send the link again | **OK** |
| `waitingForJoin` | `pa-IN` | ਉਨ੍ਹਾਂ ਦੇ ਜੁੜਨ ਦੀ ਉਡੀਕ ਹੈ… | Waiting for them to join… | **OK** |
| `sayAgain` | `od-IN` | ↻ ପୁଣି କୁହନ୍ତୁ | Say it again | **OK** |
| `sayAgainAria` | `od-IN` | ପୁଣି ଶୁଣନ୍ତୁ | Listen again | **OK** |
| `waitTurn` | `od-IN` | ଅପେକ୍ଷା କରନ୍ତୁ — ସେ କହୁଛନ୍ତି | Wait — he is saying | **OK** |
| `tapToResume` | `od-IN` | 🔊 କଲ୍ ଶୁଣିବାକୁ ଏଠାରେ ଦବାନ୍ତୁ | Press here to listen to the call | **OK** |
| `lang_en` | `od-IN` | ଇଂରାଜୀ | English | **OK** |
| `movedToAnotherScreen` | `od-IN` | ଏହି କଲ୍ ଅନ୍ୟ ଏକ ସ୍କ୍ରିନ୍‌ରେ ଖୋଲା ଅଛି। | This call is open on another screen. | **OK** |
| `callLinkEnded` | `od-IN` | ଏହି କଲ୍ ଲିଙ୍କ୍ ଶେଷ ହୋଇଛି। | This call link has expired. | **OK** |
| `noAnswerYet` | `od-IN` | ଏପର୍ଯ୍ୟନ୍ତ ଉତ୍ତର ମିଳିନାହିଁ। ପୁଣି ଲିଙ୍କ୍ ପଠାଇବେ କି? | No answer yet. Will you send the link again? | **OK** |
| `sendLinkAgain` | `od-IN` | ପੁଣି ଲିଙ୍କ୍ ପଠାନ୍ତୁ | Send the link again | **OK** |
| `waitingForJoin` | `od-IN` | ସେମାନେ ଯୋଗ ଦେବାକୁ ଅପେକ୍ଷା କରିଛି… | Waiting for them to join… | **OK** |
- (Claude, 01:30 IST) `ta-IN` `waitingForJoin` fixed → `அவர்கள் சேரும் வரை காத்திருக்கிறோம்…` ("we are waiting until they join").
