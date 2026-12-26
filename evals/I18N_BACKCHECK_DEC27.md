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
