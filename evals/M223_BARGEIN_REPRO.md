# M223 — Offline Barge-In & First-Word Loss Reproduction

Reproduced offline (`0` API calls, no changes to `calls_translator/`) by running `scripts/repro_bargein_m223.py` on `demo_assets/demo_01_callee_kn.wav` (`130` frames = `2,600 ms` at `16 kHz` / `20 ms` per frame) through `EchoGate`, `PreRollBuffer`, and `BargeInGuard` (`calls_translator/pipeline.py`).

## Reproduction Results

| Simulated TTS `N` (ms) | Frames dropped | Frames flushed (pre-roll) | Total frames forwarded | First frame forwarded (ms) |
|---:|---:|---:|---:|---:|
| `0` | `0` | `0` | `130` (`2,600 ms`) | `0` |
| `1000` | `53` | `3` | `80` (`1,600 ms`) | `1000` |
| `2000` | `103` | `3` | `30` (`600 ms`) | `2000` |
| `3000` | `130` | `0` | `0` (`0 ms`) | `None` |

## M227 Update: `BARGEIN_DURING_PLAYBACK=1` vs `0` (Default OFF)

| Mode | `N` (ms) | Dropped | Flushed (pre-roll) | Forwarded | First frame (ms) |
|---|---:|---:|---:|---:|---:|
| `OFF` (default) | `2000` | `103` | `3` | `30` (`600 ms`) | `2000` |
| `ON` (`BARGEIN_DURING_PLAYBACK=1`) | `2000` | `23` | `22` | `129` (`2,580 ms`) | `20` |
| `OFF` (default) | `3000` | `130` | `0` | `0` (`0 ms`) | `None` |
| `ON` (`BARGEIN_DURING_PLAYBACK=1`) | `3000` | `23` | `22` | `129` (`2,580 ms`) | `20` |

## Why M219 Lost `"ಹೌದು ಮಗೂ, ಈಗ ತಿಂದೆ. BP"` and Kept Only `"ಚೆನ್ನಾಗಿದೆ"`

1. In `room.py` (`CallRoom.handle_participant`), when `gate.allow()` is `False` (`now < gate_until`), the loop calls `preroll.push_gated_frame(ws_msg.data, in_hangover=gate.is_in_hangover())` and `continue`s — so `BargeInGuard.should_barge_in_on_audio()` (further down in the same loop) is **never reached** while `EchoGate` is closed.
2. In `PreRollBuffer.push_gated_frame` (`calls_translator/pipeline.py`), whenever `in_hangover=False` (`now < playback_until`), it executes `self._frames.clear()` and returns `False`.
3. Only during the `hangover_ms` tail (`playback_until <= now < gate_until`) does `PreRollBuffer` buffer non-echo frames (`rms >= speech_rms`) and trigger an early flush after `min_hangover_speech_frames` (`3` frames = `60 ms`).
4. As a result, at `N = 2000 ms`, the first `103` frames (`2,060 ms`) are dropped/cleared and only the final `30` frames (`600 ms`, `"ಚೆನ್ನಾಗಿದೆ"` → `"The fee is good."`) reach STT.

## Thresholds & Constants Involved

- `EchoGate` (`calls_translator/pipeline.py`, `config.py`): `hangover_ms = 250` (`ECHO_HANGOVER_MS`).
- `PreRollBuffer` (`calls_translator/pipeline.py`): `max_ms = 600`, `frame_ms = 20`, `speech_rms = 350.0`, `min_hangover_speech_frames = 3` (`60 ms`), `echo_corr_threshold = 0.72` (checked only when `mic_rms >= speech_rms * 0.45` against TTS reference frames with `frame_rms >= 250.0`).
- `BargeInGuard` (`calls_translator/pipeline.py`): `grace_ms = 300`, `min_speech_ms = 400`, `min_partial_words = 2`.

## Candidate Fixes & Trade-Offs

1. **Sustained-speech barge-in + pre-roll flush during playback:** After `BargeInGuard.grace_ms` (`300 ms`), allow `PreRollBuffer` to buffer non-echo frames (`rms >= speech_rms` and not `_looks_like_echo`) even when `in_hangover=False`; once sustained non-echo speech reaches `BargeInGuard.min_speech_ms` (`400 ms` = `20` frames), call `barge_in(role)` (`gate.clear_playback_gate()` + cancel TTS) and flush `PreRollBuffer` (`max_ms = 600`) into STT.
   - *Echo risk:* On loud speakerphones where acoustic echo is non-linear (missed by `echo_corr_threshold = 0.72` and browser AEC), lowering the gate during playback can cause false barge-in or feed TTS echo into STT.
2. **Headphone-only `aec_only` / UI playback-lock (no speakerphone change):** Keep `aec+gate` strict on speakerphone (`EchoGate` drops during playback), keep `/try` playback-locked (M220), and offer a one-tap *"Using headphones"* toggle (`gate_mode="aec_only"`) for instant barge-in.
   - *Echo risk:* Zero false barge-in on speakerphone, at the cost of speakerphone users still losing opening words if they talk over incoming TTS.
