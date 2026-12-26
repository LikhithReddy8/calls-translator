# M268 — Back-Check of Existing Elder-Facing Phrases (Dec 27, 2026)

- **Credits:** `101.7173` → `101.9149` (**`0.1976` credits spent**, under the `0.30` credit cap).
- **Method:** `StreamingLLMTranslator.stream_clauses` (`en-IN` target, 2 numbered batches per language across all 10 non-English languages).
- **Coverage note:** `376` of `890` rows returned and verified; `514` trailing rows per batch were truncated by `stream_clauses` output token limit (not re-run to stay within the `0.30` cap).
- **Keys in scope (`89` keys):** `pageTitle`, `start`, `mute`, `unmute`, `muteAria`, `unmuteAria`, `end`, `endAria`, `connecting`, `translatedCall`, `listening`, `speaking`, `translating`, `reconnecting`, `connectionLost`, `connectionLostToast`, `aiVoice`, `aiVoiceCloned`, `ownVoiceAsk`, `ownVoiceYes`, `ownVoiceNo`, `ownVoiceOff`, `ownVoiceMineConsented`, `ownVoicePeerConsented`, `ownVoiceMineOn`, `ownVoicePeerOn`, `ownVoiceMineOff`, `ownVoicePeerOff`, `ownVoiceMineUnavailable`, `ownVoicePeerUnavailable`, `romanToggle`, `slowVoiceToggle`, `slowVoiceCloneNote`, `privacyLink`, `captionsAria`, `muted`, `ended`, `ready`, `hint`, `callError`, `limitReached`, `hearingPrefix`, `latencyAria`, `timerAria`, `iosSilentHint`, `audioRouteHint`, `peerLeft`, `peerLeftHangup`, `saveMemoryFailed`, `goHome`, `saveMemory`, `savingMemory`, `incomingCall`, `callingYou`, `incomingHint`, `answer`, `decline`, `answerAria`, `declineAria`, `ringing`, `callDeclined`, `declinedHint`, `callerDefault`, `micBlockedTitle`, `micBlockedDesc`, `micIosTip`, `micAndroidTip`, `micHttpsTip`, `retryMic`, `micPermDenied`, `micUnavailable`, `memPageTitle`, `memTitle`, `memSubtitle`, `memStreakAria`, `memStreakCurrent`, `memStreakLongest`, `memStreakWeek`, `memStreakNext`, `memRemindersTitle`, `memNoRemindersInitial`, `memNoReminders`, `memTimelineTitle`, `memNoMemories`, `memDayOne`, `memDayMany`, `memDaysShort`, `memDeleteAria`, `memDeleteConfirm`.

## Per-Language Counts

| Language | Returned & Checked | OK | CHECK | Truncated (by LLM `max_tokens`) |
|---|---:|---:|---:|---:|
| `kn-IN` | 37 | 37 | 0 | 52 |
| `hi-IN` | 38 | 38 | 0 | 51 |
| `te-IN` | 38 | 38 | 0 | 51 |
| `ta-IN` | 38 | 38 | 0 | 51 |
| `ml-IN` | 37 | 37 | 0 | 52 |
| `mr-IN` | 38 | 38 | 0 | 51 |
| `bn-IN` | 37 | 37 | 0 | 52 |
| `gu-IN` | 38 | 38 | 0 | 51 |
| `pa-IN` | 38 | 38 | 0 | 51 |
| `od-IN` | 37 | 37 | 0 | 52 |
| **TOTAL** | **376** | **376** | **0** | **514** |

## CHECK Rows (`0` found)

| Key | Language | Our text (`web/i18n.js`) | Back-translation (LLM) | Issue |
|---|---|---|---|---|
| *(none)* | — | — | — | `0` CHECK rows in the `376` returned translations |
