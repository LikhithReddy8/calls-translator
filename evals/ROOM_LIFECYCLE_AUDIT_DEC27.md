# Room Lifecycle Audit (`evals/ROOM_LIFECYCLE_AUDIT_DEC27.md`)

**Date:** Dec 27, 2026 (M297, report only — no code edits)
**Scope:** `calls_translator/server.py` (`api_create_room`, `ws_call`, `_guard`), `calls_translator/room.py` (`CallRoom.close`, `handle_participant`, `RoomManager`), `calls_translator/pipeline.py` (`JudgeLimiter`).

## Findings

1. **LEAK — `ws_call` / `handle_participant` accepts connections to an already-ended room (`server.py:424-435`, `room.py:350, 370-430`)**
   - **What breaks:** Neither `ws_call` nor `handle_participant` checks `room.ended`. After a room ends (`self.ended = True`, kept in `manager.rooms` for `ENDED_ROOM_TTL_S = 600 s`), a client connecting to `/ws/call/{room_id}/{role}` is accepted: `handle_participant` calls `ensure_tts()` (opening a new `PersistentTTSStream`), sends `ready`, and inserts `ws` into `self.sockets[role]`. Because `self.ended` is already `True`, `speak_stream_to_peer` drops all turns (`line 464`), and when the client disconnects `self.close()` returns early at `line 350` (`if self.ended: return`), leaving the new TTS stream unclosed.
   - **How to reproduce:** Create a room, join and hang up so `room.ended == True` (before `600 s` TTL), then open a new WebSocket to `/ws/call/{room_id}/caller` — it receives `ready` instead of `4404`, opens a TTS stream in `room.tts_streams`, and `room.close()` on disconnect returns early without closing it.

2. **LEAK — Idle WebSocket with zero messages bypasses `max_call_seconds` (`room.py:951`)**
   - **What breaks:** `max_call_seconds` (`180 s`) is only checked inside `async for ws_msg in ws:` (`room.py:951`). Normal browser clients send `ping` every `15 s` (`app.js`), so they hit the check within `+15 s`. A raw WebSocket client that connects and sends no frames stays in `self.sockets` indefinitely, holding a `MAX_CONCURRENT_ROOMS` (`4`) slot forever.
   - **How to reproduce:** Connect a WebSocket to `/ws/call/{room_id}/caller` and send zero messages; wait `> 180 s` — `handle_participant` remains blocked on `async for ws_msg in ws:` and `manager.active_count()` still counts the room.

3. **LEAK (edge case) — Exception in `handle_participant` setup before `try:` leaves `ws` in `self.sockets` (`room.py:378-430`)**
   - **What breaks:** `self.sockets[role] = ws` is set at `line 378`, before `broadcast_json({"type": "participants", ...})` at `line 430` and `try: ... finally:` at `line 446`. An unexpected exception between `378` and `445` skips `finally:`, leaving a dead `ws` in `self.sockets[role]` holding a `MAX_CONCURRENT_ROOMS` slot.
   - **How to reproduce:** Raise an unexpected error in `send_json` / `broadcast_json` during `handle_participant` setup (`lines 408-430`); `self.sockets[role]` is never popped.

## Clean Lifecycle Areas
- **`MAX_CONCURRENT_ROOMS` & un-joined room slots (`room.py:1208-1220`, `server.py:348`):** `active_count()` only counts rooms with `not r.ended` and (`r.sockets` or age `< PENDING_JOIN_GRACE_S = 180 s`). Un-joined rooms free their slot after 3 minutes; `ended` rooms are pruned after `ENDED_ROOM_TTL_S = 600 s`. **OK**.
- **Daily / per-IP counters (`pipeline.py:720`, `server.py:358, 441`):** `JudgeLimiter` resets on IST date rollover; `MAX_DAILY_CALLS=20`, `MAX_CALLS_PER_IP_DAY=10`, and `api_ip_rpm=60` are enforced server-side. **OK**.
- **Both people leaving (`room.py:1113-1128`, `349-367`):** When the last socket leaves, `room.close()` sets `self.ended = True`, cancels all `_tasks` (bounded `2.0 s`), closes all `tts_streams`, and clears `voice_refs` and `voice_samples`. **OK**.
- **Room ID reuse (`room.py:1187`):** `secrets.token_urlsafe(12)` generates 96-bit random IDs, never reused by `create_room`. **OK**.
