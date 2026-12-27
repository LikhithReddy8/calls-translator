# `CallRoom` Server-Side Per-Role State Audit (`evals/ROOM_STATE_AUDIT_DEC27.md`)

**Date:** Dec 27, 2026 (M296, report only — no code edits)
**Scope:** Every per-role field on `CallRoom` in `calls_translator/room.py:88-142` when `role` disconnects and reconnects (same-tab reload or second-device `4000` takeover) while `peer` remains connected.

| Field (`room.py`) | On disconnect / reconnect | Status | Details / Concrete Repro |
|---|---|---|---|
| `self.sockets[role]` (`115, 378, 1113`) | Replaced on connect; old WS closed (`4000`); `finally` only pops if `sockets.get(role) is ws` | **Reset** | Race-safe seat replacement |
| `self.active_tts_tasks[role]` (`122, 1116`) | Cancelled + popped in `finally` if `sockets.get(role) is ws` | **Reset** | Stops wasted TTS on leave; `4000` takeover keeps streaming to new WS |
| `self.echo_gates[role]` (`116, 958, 990`) | **Never reset** on reconnect/takeover (`muted`, `gate_until`, `dropped_frames`) | **LEAK (real bug)** | **Repro:** Caller taps Mute (`{"type": "mute", "muted": true}` → `echo_gates["caller"].muted = True`), then reloads the tab or joins from a second device. The new page starts with `muted = false` (`🎙 Mute`, unmuted), `ready` does not restore or clear mute, and `room.py:990` keeps dropping every PCM frame (`gate.dropped_frames += 1`). Peer hears **silence** until user taps Mute then Unmute. |
| `self.preroll_buffers[role]` (`129, 964, 1002`) | **Never cleared** on reconnect (`finally` only clears when peer absent at `953`) | **LEAK (minor)** | **Repro:** `role` speaks during playback hangover (`preroll_buffers[role]` buffers up to `600 ms` PCM), drops/reloads before `barge_in` or open-gate flush, then speaks 1 frame on the new WS — `room.py:1002` flushes stale pre-drop PCM into the new STT stream. |
| `self.roman_enabled` (`88, 1061`) | **Never cleared** on disconnect/takeover | **LEAK (minor / credit)** | **Repro:** `role` enables "Show in English letters" on device 1 (`roman_enabled.add(role)`), then takes over on device 2 (`localStorage` off). Server keeps calling `/transliterate` (`_send_roman_followup`) and sending `caption_roman` frames device 2 ignores. |
| `self.slow_voice` (`89, 1070`) | **Never cleared** on disconnect/takeover | **LEAK (minor / UX)** | **Repro:** `role` enables "Slower, clearer voice" on device 1, then takes over on device 2 (toggle off). Server keeps synthesizing `SLOW_VOICE_PACE` (`0.90`) for device 2 while its toggle shows off. |
| `self.voice_consent` (`94`) | Kept until `room.close()` or `own_voice: false` | **Kept on purpose** | Avoids re-prompting own-voice consent on transient WS drop/reload (`ready` sends `own_voice_consent` + `peer_own_voice`, M295) |
| `self.voice_samples` (`95`) | Kept until `voice_refs` built (`320`) or `set_own_voice(False)` / `close()` | **Kept on purpose** | Preserves partial ~6 s voice sample across transient reconnect |
| `self.voice_refs` (`96`) | Kept until `set_own_voice(False)` or `close()` | **Kept on purpose** | Preserves cloned voice reference across reload; cleared on opt-out or room close |
| `self.clone_failed` (`97`) | Kept for room lifetime | **Kept on purpose** | Prevents retrying a broken clone stream on every turn after fallback |
| `self.tts_streams` (`120`) | Kept (closed on `set_own_voice(False)` or `close()`) | **Kept on purpose** | Warm WS reuse avoids `1003` reconnect bursts |
| `self.voices` (`99`) | Kept for room lifetime | **Kept on purpose** | Immutable room speaker gender settings |
| `self.barge_in_guards[role]` (`123`) | Kept; overwritten on next `on_tts_start` / `on_speech_start` | **OK** | Self-resets on next turn; `grace_ms=300` |
| `self.noise_filters[role]` (`134`) | Kept for room lifetime | **OK** | Continuous 120 Hz HPF / notch DSP state settles in <50 ms |
