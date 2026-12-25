# M47 — Soak Test Report (Zero API Calls)

- **Workload:** Simulated 10-minute call (`200` turns @ compressed 3 s/turn) + `20` back-to-back short calls (`wall_s = 2.43 s`).
- **Leaks found & fixed in `calls_translator/room.py`:**
  1. `CallRoom._tasks` changed from unbounded `list` to `set` with `add_done_callback(discard)` + cleared on `close()`.
  2. `spec_inflight` moved onto `CallRoom.spec_inflight` and cleared on `close()`.
  3. `RoomManager.prune_ended_rooms(ttl_s=600)` called on `create_room()` so ended rooms don't accumulate indefinitely.

| Metric | Baseline | Mid 10-min Call | After Calls End |
| :--- | :---: | :---: | :---: |
| asyncio tasks | 1 | 6 | **1** |
| Active rooms | 0 | 1 | **0** |
| Stored rooms (post-TTL prune) | 0 | 1 | **0** |
| Open TTS streams | 0 | 4 | **0** |
| voice_samples (bytes) | 0 | 0 | **0** |
| voice_refs count | 0 | 0 | **0** |
| spec_inflight size | 0 | 0 | **0** |
| RSS memory (MB) | 61.02 | 60.38 | **56.02** |
