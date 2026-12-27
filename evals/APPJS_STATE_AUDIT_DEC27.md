# `web/app.js` Top-Level `let` State Audit (`evals/APPJS_STATE_AUDIT_DEC27.md`)

**Date:** Dec 27, 2026 (M294, report only — no code edits)
**Scope:** All `46` top-level `let` declarations in `web/app.js:14-59` (after M293 fix `d27c233`).

| Line | Variable | Where set | `startCall()` / `endCall()` / reconnect | Status & reason |
|---|---|---|---|---|
| `14` | `ws` | `openSocket:761`, `endCall:1153,1161` | `openSocket` closes/replaces; `endCall` closes & nulls | **OK** — socket lifecycle managed cleanly |
| `15` | `stream` | `startCall:999`, `endCall:1166` | `startCall` acquires; `endCall` stops tracks & nulls; kept across WS reconnect | **OK** — mic stream intentionally reused on WS reconnect |
| `16` | `capCtx` | `startCapture:925`, `endCall:1165` | Created on `ready` if null; `endCall` closes & nulls | **OK** — capture `AudioContext` reused on WS reconnect |
| `17` | `processor` | `startCapture:928`, `endCall:1163` | Created in `startCapture`; `endCall` disconnects & nulls | **OK** — guarded by `if (processor) return` |
| `18` | `source` | `startCapture:927`, `endCall:1164` | Created in `startCapture`; `endCall` disconnects & nulls | **OK** — paired with `processor` |
| `19` | `playCtx` | `ensurePlayCtx:432,434` | Lazy singleton for page lifetime | **OK** — reused across reconnects/replays |
| `20` | `ringCtx` | `startRingtone:223`, `stopRingtone:264` | `stopRingtone` closes & nulls (called in `startCall`/`answerIncomingCall`) | **OK** — cleaned up on answer/start/decline |
| `21` | `ringTimer` | `startRingtone:253`, `stopRingtone:260` | Cleared in `stopRingtone` | **OK** — no timer leak |
| `22` | `ringActive` | `startRingtone:251`, `stopRingtone:257` | Cleared in `stopRingtone` | **OK** — single-shot incoming ringtone flag |
| `23` | `greetingPlayed` | `playCachedGreetingOnce:270` | Intentional once-per-page-load flag | **OK** — prevents re-playing greeting on reconnect |
| `24` | `calleeLangCode` | `applyLocale:80` | Set once on locale init | **OK** — immutable locale for page |
| `25` | `wakeLock` | `requestWakeLock:459,461`, `releaseWakeLock:464,471` | Released in `endCall`/`declineCall` | **OK** — wake lock released on call end |
| `26` | `callActive` | `startCall:1007`, `declineCall:1024`, `endCall:1138` | `true` on `startCall`; `false` on `endCall`/`declineCall` | **OK** — tracks active call state |
| `27` | `peerEverJoined` | `state:858`, `participants:874` | Intentionally persists across `startCall`/reconnect | **OK** — prevents re-firing 45 s `noAnswerNudge` after peer already joined once (M293) |
| `28` | `peerPresentKnown` | `state:859`, `participants:869`, `startCall:986` | Reset to `false` in `startCall` (M293) | **OK** — reset on rejoin |
| `29` | `peerPresent` | `state:860`, `participants:870`, `startCall:987` | Reset to `false` in `startCall` (M293) | **OK** — reset on rejoin |
| `30` | `ownVoiceAnswered` | `sendOwnVoice:767` | Intentional once-per-page-load flag | **OK** — avoids re-prompting own-voice consent on reconnect |
| `31` | `roomLangs` | `ready:794` | Refreshed on `ready` | **OK** — room languages are immutable |
| `32` | `nextPlayTime` | `playCachedGreetingOnce:284`, `enqueuePcm16:528`, `cancelAudio:568` | Reset in `cancelAudio` (`endCall`/`declineCall`/`cancel_audio`) | **OK** — playback cursor reset on stop |
| `33` | `activeSources` | `playCachedGreetingOnce:286`, `enqueuePcm16:535`, `cancelAudio:567` | Stopped & emptied in `cancelAudio` | **OK** — all audio nodes stopped on cancel/end |
| `34` | `currentLineChunks` | `ws.onmessage:782`, `cancel_audio:846`, `state:862`, `declineCall:1027`, `endCall:1148` | Cleared on `translating`, `cancel_audio`, `declineCall`, `endCall` | **OK** — per-line replay buffer |
| `35` | `lastLineChunks` | `ws.onmessage:783`, `cancel_audio:847`, `declineCall:1028`, `endCall:1149` | Cleared on `cancel_audio`, `declineCall`, `endCall`; kept across WS reconnect | **OK** — allows replay after transient drop |
| `36` | `replaying` | `replayLastLine:576,582`, `enqueuePcm16:552`, `cancelAudio:565` | Reset in `cancelAudio` and timer end | **OK** — mic unpauses after replay/cancel |
| `37` | `replayResumeTimer` | `enqueuePcm16:550,551`, `cancelAudio:562`, `replayLastLine:575` | Cleared in `cancelAudio` (`endCall`/`declineCall`/`cancel_audio`) | **OK** — no timer leak |
| `38` | `gateMode` | `ready:804`, `gate_mode:853`, `gateToggle:1251` | Synced from server `ready` and `gate_mode` | **OK** — server is source of truth |
| `39` | `inTurnHangover` | `enqueuePcm16:531,538,542`, `cancelAudio:564` | Reset in `cancelAudio` | **OK** — hangover flag cleared on stop |
| `40` | `turnCueTimer` | `enqueuePcm16:530,540,541`, `cancelAudio:563` | Cleared in `cancelAudio` | **OK** — no timer leak |
| `41` | `lastServerState` | `state:863`, `startCall:985` | Reset to `null` in `startCall` (M293) | **OK** — no stale turn cue on rejoin |
| `42` | `resumeCheckTimer` | `checkPlayCtxSuspended:421,422`, `endCall:1142`, `resumeAudioBtn:1260` | Cleared in `endCall` and button tap | **OK** — no timer leak |
| `43` | `muted` | `muteBtn:1233` | Intentional user toggle across reconnects | **OK** — `#muteBtn`/`#muteLabel` and `ready` check stay in sync |
| `44` | `pcmRemainder` | `pushPcmFrames:401` | Rolling <20 ms partial-frame buffer (<320 Int16 samples) | **OK** — harmless <20 ms frame remainder |
| `45` | `timerId` | `startTimer:345`, `stopTimer:354` | `stopTimer` clears on `ws.onclose` and `endCall` | **OK** — no interval leak |
| `46` | `pingId` | `ws.onopen:919`, `ws.onclose:940`, `endCall:1145` | Cleared on `ws.onclose` and `endCall` | **OK** — no interval leak |
| `47` | `callStartedAt` | `startTimer:343` | Overwritten when `startTimer` starts | **OK** — only read while `timerId` is active |
| `48` | `intentionalClose` | `ready/decline/startCall/endCall` (`897,983,1023,1137`) | Reset `false` in `startCall`; set `true` in `endCall`/`declineCall` | **OK** — controls reconnect behavior |
| `49` | `reconnectAttempts` | `ready:790`, `ws.onclose:951`, `startCall:984` | Reset `0` on `ready` and `startCall`; capped at `5` on terminal close | **OK** — prevents `visibilitychange` loop after terminal close |
| `50` | `reconnectTimer` | `ws.onclose:948`, `endCall:1141`, `visibilitychange:1202,1211` | Cleared in `endCall` | **OK** — no timer leak |
| `51` | `connectTimer` | `openSocket:752,763`, `ws.onopen:908`, `ws.onclose:939`, `endCall:1140` | Cleared on `onopen`, `onclose`, `openSocket`, `endCall` | **OK** — no timer leak |
| `52` | `noAnswerTimer` | `hideNoAnswerNudge:1037`, `scheduleNoAnswerNudge:1042,1047` | Cleared in `hideNoAnswerNudge` (`participants`, `declined`, `ws.onclose`, `endCall`) | **OK** — no timer leak |
| `53` | `targets` | `ready:791` | Refreshed from server on `ready` | **OK** — latency thresholds |
| `54` | `slowVoiceEnabled` | `loadSavedPrefs:670`, `slowVoiceToggle:682` | Intentional `localStorage` preference | **OK** — persisted user preference |
| `55` | `peerOwnVoiceActive` | `own_voice:746` | Updated by server `own_voice` events | **OK** — controls AI-voice label text |
| `56` | `myOwnVoiceMsg` | `own_voice:717` | Updated by server `own_voice` events | **OK** — status text |
| `57` | `peerOwnVoiceMsg` | `own_voice:718` | Updated by server `own_voice` events | **OK** — status text |
| `58` | `ui` | `applyLocale:78` | Set once on locale init | **OK** — immutable locale dict |
| `59` | `peerDisplayName` | `applyLocale:66` | Set once on locale init | **OK** — immutable peer label |
