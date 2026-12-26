"""M223 (0 API calls): Reproduce barge-in first-word loss offline using EchoGate, GatedPreRollBuffer, and BargeInGuard."""

from __future__ import annotations

from pathlib import Path
import sys
import wave

APP_DIR = Path(__file__).resolve().parent.parent
if str(APP_DIR) not in sys.path:
    sys.path.insert(0, str(APP_DIR))

from calls_translator.pipeline import BargeInGuard, EchoGate, PreRollBuffer  # noqa: E402

CLIP_PATH = APP_DIR / "demo_assets" / "demo_01_callee_kn.wav"
FRAME_MS = 20
FRAME_SAMPLES = 320
FRAME_BYTES = FRAME_SAMPLES * 2


def run_sim(pcm_bytes: bytes, tts_ms: int, *, bargein_on: bool = False) -> dict[str, int | float | None]:
    gate = EchoGate(hangover_ms=250)
    preroll = PreRollBuffer(
        max_ms=2000 if bargein_on else 600,
        frame_ms=FRAME_MS,
        speech_rms=350.0,
        min_hangover_speech_frames=3,
    )
    guard = BargeInGuard(grace_ms=300, min_speech_ms=400, min_partial_words=2)

    t0 = 0.0
    if tts_ms > 0:
        gate.trigger_playback(tts_ms / 1000.0, now=t0)
        guard.on_tts_start(now=t0)

    first_forwarded_ms: int | None = None
    total_frames = len(pcm_bytes) // FRAME_BYTES
    forwarded_direct = 0

    for idx in range(total_frames):
        now = t0 + (idx * FRAME_MS) / 1000.0
        frame = pcm_bytes[idx * FRAME_BYTES : (idx + 1) * FRAME_BYTES]

        # Mirror room.py:949-975
        if not gate.allow(now=now):
            if gate.muted:
                preroll.clear()
            else:
                in_hangover = gate.is_in_hangover(now=now)
                allow_pb = bargein_on and not in_hangover
                flush_early = preroll.push_gated_frame(
                    frame,
                    in_hangover=in_hangover,
                    allow_during_playback=allow_pb,
                )
                if allow_pb:
                    if preroll.recent_speech_ms() >= FRAME_MS:
                        guard.on_speech_start(now=now)
                    else:
                        guard.on_speech_end()
                    if guard.should_barge_in_on_audio(now=now):
                        guard.on_tts_end()
                        gate.clear_playback_gate()
                        flush_early = True
                if flush_early:
                    gate.clear_playback_gate()
                    flushed = preroll.drain_for_flush()
                    if flushed and first_forwarded_ms is None:
                        first_forwarded_ms = max(0, (idx - (len(flushed) - 1)) * FRAME_MS)
            continue

        if first_forwarded_ms is None:
            first_forwarded_ms = idx * FRAME_MS
        forwarded_direct += 1

    return {
        "tts_ms": tts_ms,
        "total_frames": total_frames,
        "clip_ms": total_frames * FRAME_MS,
        "frames_dropped": gate.dropped_frames,
        "frames_flushed_preroll": preroll.flushed_preroll_frames,
        "frames_forwarded_total": forwarded_direct + preroll.flushed_preroll_frames,
        "first_frame_forwarded_ms": first_forwarded_ms,
    }


def main() -> None:
    with wave.open(str(CLIP_PATH), "rb") as wf:
        assert wf.getframerate() == 16000 and wf.getnchannels() == 1 and wf.getsampwidth() == 2
        pcm = wf.readframes(wf.getnframes())

    print(f"Clip: {CLIP_PATH.name} ({len(pcm) // FRAME_BYTES} frames, {len(pcm) // FRAME_BYTES * FRAME_MS} ms)")
    for label, flag in (("OFF (default)", False), ("ON (BARGEIN_DURING_PLAYBACK=1)", True)):
        print(f"\n[{label}]")
        print(f"{'N (ms)':>8} | {'dropped':>7} | {'flushed':>7} | {'forwarded':>9} | {'first_ms':>8}")
        print("-" * 52)
        for n in (0, 1000, 2000, 3000):
            r = run_sim(pcm, n, bargein_on=flag)
            print(
                f"{r['tts_ms']:>8} | {r['frames_dropped']:>7} | {r['frames_flushed_preroll']:>7} | "
                f"{r['frames_forwarded_total']:>9} | {str(r['first_frame_forwarded_ms']):>8}"
            )


if __name__ == "__main__":
    main()
