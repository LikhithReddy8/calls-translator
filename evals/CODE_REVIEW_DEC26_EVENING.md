# Bug Review of Dec 26 Evening Code (`7d89587^..44d16ed^`)

**Date:** Dec 27, 2026 (M292, report only — no fixes made)
**Scope:** `git diff 7d89587^..44d16ed^ -- calls_translator web` (`languages.py`, `room.py`, `sarvam_client.py`, `server.py`, `web/app.js`, `web/call.html`, `web/i18n.js`, `web/style.css`)

## Findings

1. **`web/app.js:981-1007` (`startCall()` does not reset `lastServerState`, `peerEverJoined`, `peerPresentKnown`, or `peerPresent` on rejoin)**
   - **What breaks:** When a call drops after reconnects (`ws.onclose` sets `reconnectAttempts = 5` and re-enables `#joinBtn` at lines `948-973`) and the user taps `#joinBtn` (`startCall()`), `lastServerState`, `peerEverJoined`, `peerPresentKnown`, and `peerPresent` still hold their values from before the drop. If `lastServerState` was `{ speaker: peer, status: 'playing' }`, `refreshTurnStatus()` immediately shows `"Wait — they're talking"` (`waitTurn`) on rejoin even when the peer is silent or has left, and `pushPcmFrames()` skips the `peerPresentKnown && !peerPresent` guard until a fresh `participants` message arrives.
   - **How to reproduce:** Join a call, receive `{"type": "state", "speaker": "caller", "status": "playing"}`, drop the WebSocket through 5 failed reconnects (`#joinBtn` re-enabled), then tap `#joinBtn` (`startCall()`) — `lastServerState` remains `{ speaker: "caller", status: "playing" }` and `peerEverJoined` remains `true`.

## Clean Areas Checked
- `calls_translator/room.py` (`_prewarm_clone` peer check, `speak_stream_to_peer` peer check, `handle_participant` alone-in-room binary drop, disconnect TTS cancel): **no bug**.
- `calls_translator/sarvam_client.py:577-595` (`StreamingLLMTranslator.translate` `try ... finally` hedge task cleanup): **no bug**.
- `calls_translator/server.py` (`OWNER_KEY`, `Cache-Control: no-store` on `/api/*` errors and responses, `call_page` `..`/`/`/`\\` guard, `_callee_url` with `access_key`, `4404` on missing room): **no bug**.
- `calls_translator/languages.py:86-90` (`normalize_lang` non-string type guard): **no bug**.
- `web/i18n.js` (all `11` locales × `131` keys present, `0` missing keys): **no bug**.
- `web/call.html` & `web/style.css`: **no bug**.
