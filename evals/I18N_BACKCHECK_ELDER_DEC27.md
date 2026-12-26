# M268 — Back-Check of Existing Elder-Facing Phrases (Dec 27, 2026)

- **Credits:** M268 `101.7173` → `101.9149` (**`0.1976` cr**); M269 `101.9149` → `103.0780` (**`1.1631` cr**, stopped immediately after the first `kn-IN` batch exceeded the `0.35` cap).
- **Method:** `StreamingLLMTranslator.stream_clauses` (`en-IN` target, 2 numbered batches per language in M268; 15-line batches in M269).
- **Coverage note:** `403` of `890` rows checked (`376` in M268 + `27` `kn-IN` rows in M269); `487` rows remain unchecked (`25` in `kn-IN` + `462` in the other 9 languages) because M269 hit the `0.35` credit cap on `kn-IN`.
- **Keys in scope (`89` keys):** `pageTitle`, `start`, `mute`, `unmute`, `muteAria`, `unmuteAria`, `end`, `endAria`, `connecting`, `translatedCall`, `listening`, `speaking`, `translating`, `reconnecting`, `connectionLost`, `connectionLostToast`, `aiVoice`, `aiVoiceCloned`, `ownVoiceAsk`, `ownVoiceYes`, `ownVoiceNo`, `ownVoiceOff`, `ownVoiceMineConsented`, `ownVoicePeerConsented`, `ownVoiceMineOn`, `ownVoicePeerOn`, `ownVoiceMineOff`, `ownVoicePeerOff`, `ownVoiceMineUnavailable`, `ownVoicePeerUnavailable`, `romanToggle`, `slowVoiceToggle`, `slowVoiceCloneNote`, `privacyLink`, `captionsAria`, `muted`, `ended`, `ready`, `hint`, `callError`, `limitReached`, `hearingPrefix`, `latencyAria`, `timerAria`, `iosSilentHint`, `audioRouteHint`, `peerLeft`, `peerLeftHangup`, `saveMemoryFailed`, `goHome`, `saveMemory`, `savingMemory`, `incomingCall`, `callingYou`, `incomingHint`, `answer`, `decline`, `answerAria`, `declineAria`, `ringing`, `callDeclined`, `declinedHint`, `callerDefault`, `micBlockedTitle`, `micBlockedDesc`, `micIosTip`, `micAndroidTip`, `micHttpsTip`, `retryMic`, `micPermDenied`, `micUnavailable`, `memPageTitle`, `memTitle`, `memSubtitle`, `memStreakAria`, `memStreakCurrent`, `memStreakLongest`, `memStreakWeek`, `memStreakNext`, `memRemindersTitle`, `memNoRemindersInitial`, `memNoReminders`, `memTimelineTitle`, `memNoMemories`, `memDayOne`, `memDayMany`, `memDaysShort`, `memDeleteAria`, `memDeleteConfirm`.

## Per-Language Counts

| Language | Returned & Checked | OK | CHECK | Unchecked |
|---|---:|---:|---:|---:|
| `kn-IN` | 64 | 62 | 2 | 25 |
| `hi-IN` | 38 | 38 | 0 | 51 |
| `te-IN` | 38 | 38 | 0 | 51 |
| `ta-IN` | 38 | 38 | 0 | 51 |
| `ml-IN` | 37 | 37 | 0 | 52 |
| `mr-IN` | 38 | 38 | 0 | 51 |
| `bn-IN` | 37 | 37 | 0 | 52 |
| `gu-IN` | 38 | 38 | 0 | 51 |
| `pa-IN` | 38 | 38 | 0 | 51 |
| `od-IN` | 37 | 37 | 0 | 52 |
| **TOTAL** | **403** | **401** | **2** | **487** |

## CHECK Rows (`2` found)

| Key | Language | Our text (`web/i18n.js`) | Back-translation | Issue |
|---|---|---|---|---|
| `ownVoiceMineOn` | `kn-IN` | `ನಿಮ್ಮ ಧ್ವನಿಯ (AI ನಕಲು) ಮೂಲಕ ಇನ್ನೊಬ್ಬರಿಗೆ ಈಗ ನಿಮ್ಮ ಅನುವಾದ ಕೇಳಿಸುತ್ತದೆ.` | Now their translation is being heard in your AI voice. | **CHECK** ("their translation" instead of "your translation") |
| `micBlockedDesc` | `kn-IN` | `ಇನ್ನೊಬ್ಬರಿಗೆ ನಿಮ್ಮ ಅನುವಾದ ಕೇಳಿಸಲು ಮೈಕ್ ಅನುಮತಿ ನೀಡಿ:` | Another person, allow the mic to hear your translation: | **CHECK** (reads as addressing "Another person" instead of "so the other person can hear") |
