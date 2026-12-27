# Caller Call Flow Walk (`en-IN`, `390×844`)

**Date:** Dec 27, 2026 (M309, report only — no code edits)  
**Setup:** Playwright Chromium at `390×844`, `role=caller`, `en-IN` → `kn-IN`, `clone_voice=true`, `sarvam_api_key="dummy"` with mocked STT/TTS (`_FakeSTT`, `_fake_tts_factory`). Dev drawer closed. Screenshots saved to `/tmp/m309/` (not committed).

## Summary Table

| State | Screenshot | Overflow / Clipped | Contradictions / Dead Hints / Clutter |
|---|---|---|---|
| 1. Pre-join | `/tmp/m309/01_prejoin.png` | `390/390`, `0` clipped | `#replayBtn` (disabled), `.caption-toggles`, and `#gateToggleRow` are already visible below `Start speaking` before the call has started. |
| 2. Waiting + no-answer nudge | `/tmp/m309/02_waiting_no_answer.png` | `390/390`, `0` clipped | **Dead hint:** `#stateText` says `Waiting for them to answer…` and `#noAnswerNudge` says `No answer yet. Send them the link again?`, while `#captions` still says `Tap Start speaking below to connect your live translated call.` even though `#joinBtn` is already gone. |
| 3. Voice consent ask | `/tmp/m309/03_voice_consent.png` | `390/390`, `0` clipped | `#ownVoiceAsk` (`Yes, use my voice` / `No, use a standard voice`) renders cleanly below `Mute` / `End`; `#emptyHint` still shows the stale `Tap Start speaking below…` text. |
| 4. Peer talking | `/tmp/m309/04_peer_talking.png` | `390/390`, `0` clipped | Shows `Translating…`; `#emptyHint` (`Tap Start speaking below…`) stays visible until the first caption bubble arrives. |
| 5. Peer left | `/tmp/m309/05_peer_left.png` | `390/390`, `0` clipped | `#stateText` and `#peerLeftBanner` both say `The other person left the call.` (non-contradictory, slightly repetitive); `Mute`/`End`, `#ownVoiceAsk`, and stale `#emptyHint` stay visible alongside `End call`. |
| 6. Call ended | `/tmp/m309/06_call_ended.png` | `390/390`, `0` clipped | Clean (M308 fix): `#emptyHint`, `#replayBtn`, `.caption-toggles`, and `#gateToggleRow` are hidden; shows `Call ended`, `Save memory & view reminders →`, and `← Back to home`. |
| 7. Link ended (`4404`) | `/tmp/m309/07_link_ended.png` | `390/390`, `0` clipped | Clean (M308 fix): `#emptyHint`, `#replayBtn`, `.caption-toggles`, and `#gateToggleRow` are hidden; `This call link has ended.` appears in both `#stateText` and `#toast`. |
| 8. Mic blocked | `/tmp/m309/08_mic_blocked.png` | `390/390`, `0` clipped | Shows `Try microphone again` inside `#micHelpCard`, while `Start speaking` (`#joinBtn`) and call-only controls remain visible below it. |
| 9. Reconnecting | `/tmp/m309/09_reconnecting.png` | `390/390`, `0` clipped | `#stateText` shows `Reconnecting…`, while `#emptyHint` still says `Tap Start speaking below to connect your live translated call.` |

*(Note: in states 2–6 and 9, `#toast` showed `TTS warmup error: object MagicMock can't be used in 'await' expression` from the dummy-key test harness mock, not production.)*
