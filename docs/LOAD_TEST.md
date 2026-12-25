# M22 Load Test & Concurrency Safety

Verified **2026-12-25** against live Sarvam APIs using `app/tests/eval_load_3rooms_live.py` (raw report: `app/evals/load_test_report.json`).

## Summary

- **Scenario:** **3 simultaneous rooms (6 headless WebSocket participants)** streaming real demo WAVs (`en→kn` and `kn→en`) concurrently inside one aiohttp process.
- **Wall time:** `15.03 s`
- **Live API calls:** **`18`** (`6` STT, `6` LLM, `6` TTS) — budget cap was `60`.
- **WS `1003` / HTTP `429` / other errors:** **`0`** (`errors_1003_429_other: []`)
- **Concurrent-room cap check (`MAX_CONCURRENT_ROOMS=4`):** Room 4 → HTTP **`201`**, Room 5 → HTTP **`503`** (`"All 4 live call slots are busy right now. Please try again in a minute."`).
- **Accuracy across all 3 rooms:** every `en→kn` turn kept `Dolo 650`; every `kn→en` turn returned `"Yes child, I just ate, BP is good."`

## Per-Room Latency

| Room | `room_id` | `en→kn` `vad_end` | `en→kn` `clip_eos` | `en→kn` TTS TTFA | `kn→en` `vad_end` | `kn→en` `clip_eos` | `kn→en` TTS TTFA | Errors |
| :--- | :--- | ---: | ---: | ---: | ---: | ---: | ---: | :---: |
| Room 1 | `6NhP1FdS` | `377 ms` | `665 ms` | `85 ms` | `189 ms` | `518 ms` | `104 ms` | `0` |
| Room 2 | `l9CQQF67` | `473 ms` | `761 ms` | `99 ms` | `170 ms` | `499 ms` | `96 ms` | `0` |
| Room 3 | `--qmKJ1y` | `393 ms` | `699 ms` | `103 ms` | `173 ms` | `504 ms` | `97 ms` | `0` |

### Aggregate p50 / p95 (ms)

| Direction | `vad_end` p50 | `vad_end` p95 | `clip_eos` p50 | `clip_eos` p95 |
| :--- | ---: | ---: | ---: | ---: |
| `en→kn` | `393` | `473` | `699` | `761` |
| `kn→en` | `173` | `189` | `504` | `518` |

Both directions stay well inside the hackathon latency targets (`kn→en ≤ 500 ms`, `en→kn ≤ 800 ms`, TTS TTFA `≤ 120 ms`).

## Rate-Limit Headroom (3 Concurrent Rooms)

Extrapolated from `6` calls per service over `15.03 s` wall time:

| Service | Calls in Test | Est. Peak RPM | Account Limit (RPM) | Utilization |
| :--- | ---: | ---: | ---: | ---: |
| STT (streaming) | `6` | `24.0` | `150` | `16%` |
| TTS (`bulbul:v4-flash` WS) | `6` | `24.0` | `150` | `16%` |
| LLM (`sarvam-105b-conversations`) | `6` | `24.0` | `50` | `48%` |
| Translate (fallback/hedge) | `0` | `0.0` | `60` | `0%` |

LLM is the tightest rate limit during peak concurrent turns; capping each process at **`4` concurrent rooms** leaves comfortable headroom even during burst turn-taking.

## Process Memory & CPU per Room

| Metric | Before | After | Delta Total | Per Room (÷3) |
| :--- | ---: | ---: | ---: | ---: |
| RSS memory | `53.34 MB` | `74.33 MB` | `+20.99 MB` | **`7.00 MB/room`** |
| CPU time | — | — | `1.622 s` | **`0.541 s/room`** |

## Hardening Implemented in M22

1. **Outbound Sarvam WS open pacer (`calls_translator/sarvam_client.py`):**
   - Loop-keyed `_WsOpenPacer` (`asyncio.Semaphore(1)` + `WS_OPEN_MIN_SPACING_S = 0.150`) called via `acquire_ws_open_slot()` in both `PersistentTTSStream.connect()` and `PersistentSTTStream.connect()`.
   - Serializes and spaces outbound WS handshakes by at least `150 ms` so simultaneous room joins never trigger burst close code `1003`.
2. **Per-process concurrent-room cap (`calls_translator/config.py`, `room.py`, `server.py`):**
   - `MAX_CONCURRENT_ROOMS` env var (default `4`).
   - `RoomManager.active_count()` / `can_accept_room()` checks live rooms before consuming daily/IP quota.
   - Over-capacity `POST /api/rooms` requests receive HTTP `503` with a friendly retry message (`"All 4 live call slots are busy right now. Please try again in a minute."`), and `/api/status` exposes `active_rooms` and `max_concurrent_rooms`.
3. **Tests:** `tests/test_m22_concurrency.py` verifies both the `150 ms` WS open spacing and the `503` cap without burning daily quota. Full suite: **`89/89` PASS**.
