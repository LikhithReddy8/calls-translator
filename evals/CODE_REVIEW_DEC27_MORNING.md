# Code Review — Dec 27 Morning (`b4ff4c3..HEAD`)

**Date:** Dec 27, 2026 (M306, report only — no code edits)  
**Scope:** `git diff b4ff4c3..HEAD -- calls_translator scripts`

## Findings (Real Bugs)

1. **One-sided `End` + peer tab-close leaves the room open for 60 s (`calls_translator/room.py:1100-1103, 1175-1180`)**
   - **What happens:** `hung_up` is a per-participant local variable inside `handle_participant`, not a room-level flag. When Caller taps **End** (`{"type": "hangup"}`), Caller's `finally` sees `self.sockets` still contains Callee, so `self.close()` is deferred (to let Callee receive `peerLeft` and hear the last sentence). If Callee then closes their browser tab or locks their phone instead of tapping **End**, Callee's `finally` runs with `hung_up = False`, `not self.sockets` is `True`, and `self._empty_close_task` is scheduled for `RECONNECT_GRACE_S = 60.0` s. During those 60 s `room.ended` stays `False`, so reopening either link does not return `4404`.
   - **How to reproduce:** Connect Caller and Callee; Caller sends `{"type": "hangup"}` and disconnects; Callee closes its WebSocket without sending `hangup`. `room.ended` remains `False` for `60.0 s`, and reconnecting to `/ws/call/{room_id}/callee` receives `ready` instead of `4404`.

2. **Un-joined rooms never get `close()`d or pruned (`calls_translator/room.py:1220-1226, 1262-1269`)**
   - **What happens:** If a room is created (`POST /api/rooms`) and nobody ever opens `/ws/call/{room_id}/...`, `handle_participant` never runs, so `room.close()` is never called and `room.ended` stays `False`. `RoomManager.active_count()` stops counting it after `PENDING_JOIN_GRACE_S = 180.0` s, but `RoomManager.prune_ended_rooms()` only removes rooms where `r.ended` is `True`, so un-joined `CallRoom` entries stay in `RoomManager.rooms` for the lifetime of the process.
   - **How to reproduce:** Create a room via `manager.create_room("en-IN", "kn-IN")`, wait `> 600 s` without connecting any WebSocket, and call `manager.prune_ended_rooms()` — it returns `0` and the room remains in `manager.rooms`.

## Checked & Clean

- **Grace task vs. rejoin race (`calls_translator/room.py:352-358, 360-366, 397-399`):** `handle_participant` inserts `self.sockets[role] = ws` and cancels `self._empty_close_task` synchronously before any `await`, `_close_if_still_empty` re-checks `if not self.sockets:`, and `close()` sets `self.ended = True` synchronously before any `await` (so a rejoin after `close()` hits `if self.ended:` -> `4404`).
- **Grace task vs. `prune_ended_rooms` (`calls_translator/room.py:1223`):** `prune_ended_rooms()` only removes rooms where `r.ended` is `True`, so a sleeping `_empty_close_task` is never orphaned by pruning.
- **`enforce_call_limit` timer after End (`calls_translator/room.py:976-995, 1132-1133`):** `limit_task` is created immediately before `try:`, cancelled in `finally:`, and checks `if not self.ended and not ws.closed:` before broadcasting `limit_reached` or closing `ws`.
- **`BudgetExceeded` propagation (`calls_translator/sarvam_client.py:831, 1063`, `scripts/mt_harness.py:252`, `scripts/mt_route_table.py:269`, `scripts/mt_strategy_ab.py:89`):** `check_budget(...)` is called outside the retry/`except Exception` blocks in all five places, so `BudgetExceeded` (`RuntimeError`) is not swallowed.
