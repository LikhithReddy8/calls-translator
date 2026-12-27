# Known Limitations

## 1. Mid-sentence pauses `> 200 ms` can split a slow speaker's sentence (`M71`–`M73`)
- **What happens:** `saaras:v4` uses `vad_silence_ms=200` (`evals/M64_VAD.md` showed `160/120 ms` cut off vocative comma pauses). If an elder pauses `> 200 ms` mid-sentence (like the `400 ms` gap after `"तुम्ही सकाळी"` in `IL18_src.wav`, `evals/M72_MR_CLIP.md`), STT emits a `transcript.final` for the first fragment. Even when held for `utterance_merge_ms` (`600 ms`), the second clause's `transcript.final` only arrives *after* the speaker finishes speaking it (~`1.5–2.5 s` later), so the hold expires first (`tests/test_fragment_merge.py`, `xfail`).
- **Why not blindly hold all unpunctuated finals?** `saaras:v4` frequently omits terminal punctuation on *complete* Indic sentences (e.g. `kn-IN` `"ಹೌದು ಮಗು ಈಗ ತಿಂದೆ ಬಿ ಪಿ ಚೆನ್ನಾಗಿದೆ"` in `evals/M71_SMOKE.md`), so holding every unpunctuated final would add `+600 ms` to normal replies.

### Status & options
1. **Hold only while new speech partials are arriving (prototyped, default OFF):** Implemented behind `FRAGMENT_HOLD_ON_RESUME=0` (`300 ms` probe, `4000 ms` max hold in `calls_translator/config.py` and `room.py`). Merged `IL18_src.wav` live without measured latency cost on 4 other clips (`evals/M75_FRAGMENT_HOLD_AB.md`); stays OFF by default pending owner sign-off.
2. **Per-speaker "slow speaker" VAD mode (unbuilt):** Opt-in `vad_silence_ms=350–400` for speakers who pause often (`+150–200 ms` per turn for that speaker only).
3. **Send fragment, then re-send a merged correction (unbuilt):** Translate and speak the 1st fragment immediately (`0 ms` initial delay), then emit a merged caption/clarification if a continuation arrives within `~2 s`.

## 2. Twilio PSTN keypad-phone leg awaits live credentials
- `calls_translator/twilio_bridge.py` (using pure-Python `audio_codec.py`, Python 3.13+ safe) is built and mock-tested (`tests/test_twilio_mock.py`), not yet wired to a live `+91` Twilio number.

## 3. In-memory rate limits & single-process room state
- Daily call caps (`20/day`, `10/IP/day`), per-IP `60/min` limits, `MAX_CONCURRENT_ROOMS=4`, and active `CallRoom` state (`calls_translator/pipeline.py`, `server.py`, `config.py`) live in process memory and reset on server restart.

## 4. An Indian family word inside English can come out as the wrong relative (en→mr)
- `"Thatha, Amma said …"` → Marathi gave `आई` (mother, correct) in 6 of 9 direct tries, but `आजी` (grandmother) once and copied `अम्मा` twice; live calls with this exact sentence showed `आजी` in 3 of 4 runs (`M71`, `M118`, `M120`).
- Not caused by call context or the speaker's gender (`M120`: a fresh room is correct; gender on/off changes nothing consistently). It's the model's choice varying for the same input at `temperature=0.1`.
- A general prompt rule was measured and didn't help (`evals/M119_RELATION_RULE_AB.md`). Reported to Sarvam as `docs/FEEDBACK.md` #21.

## 5. On speakerphone, words spoken while your phone is still playing the translation are dropped
- **What happens:** In the default speakerphone mode (`gate_mode="aec+gate"`), `EchoGate` drops mic audio while your phone is still playing the incoming translation (plus `250 ms` hangover) so speakerphone echo does not loop back into STT (`evals/M223_BARGEIN_REPRO.md`, `evals/SMOKE_DEC26_EVENING.md`).
- **Workaround:** If both people are wearing headphones, the caller unchecks *"Using headphones? Turn off to talk over the translation."* (`#gateToggle` → `gate_mode="aec_only"`, applies to the whole call) so either side can talk over incoming audio. The switch is hidden on the callee's screen so an elder on speakerphone cannot turn it off by accident.

## 6. M297 room-slot edge cases (both fixed)
- **Idle raw WebSocket (fixed in M302):** `CallRoom.handle_participant` now runs a per-participant `enforce_call_limit` timer until `started_at + max_call_seconds + 2.0` s so even an idle raw socket with zero frames receives `limit_reached` and closes cleanly (`tests/test_m302_idle_limit.py`).
- **Setup error before the call loop (fixed in M301):** `CallRoom.handle_participant` now wraps setup after `self.sockets[role] = ws` in `try ... except BaseException` so any setup failure pops `self.sockets[role]` (if still that socket), schedules the empty-room grace close if empty, and re-raises (`tests/test_m301_setup_error_frees_seat.py`).

## 7. Remaining measurement & caching gaps (Dec 27)
- **Unmeasured `Indic↔Indic` pairs:** `Indic↔Indic` directions other than `hi⇄ta` (`evals/M35_LATENCY.md`) and `kn⇄hi` (`docs/LANG_MATRIX.md`) use the default router order (`ModelRouter.default_order`) without their own end-to-end audio latency measurement.
- **Number accuracy in heavy noise:** Exact-number preservation is `100.0%` (`27/27`) on clean audio (`evals/fidelity_report.json`), but drops to `84.6%` at `10 dB` SNR and `76.9%` at `5 dB` SNR (`evals/noise_report.json`).
- **First-word retention (`1/3 → 3/3`):** Based on a small 3-clip live check (`M16` in `HANDOFF.md`), with no stored JSON/MD log in `evals/`.
- **Service worker scope:** `sw.js` only controls `/`, not `/call/*` or `/memories`; repeat visits on the elder's `/call/*` page rely on browser HTTP caching (`2.3 s` first load on slow 3G + 4× CPU, `0.5 s` repeat, `evals/SLOW_PHONE_LOAD_DEC27.md`).
