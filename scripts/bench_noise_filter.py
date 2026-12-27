"""Zero-API local benchmark for LiveNoiseFilter (CPU ms/frame, rumble & whistle attenuation)."""

from __future__ import annotations

import array
import json
import math
import random
import sys
import time
from pathlib import Path

APP_DIR = Path(__file__).resolve().parent.parent
if str(APP_DIR) not in sys.path:
    sys.path.insert(0, str(APP_DIR))

from calls_translator.pipeline import LiveNoiseFilter  # noqa: E402

SAMPLE_RATE = 16000
FRAME_SAMPLES = 320  # 20 ms at 16 kHz


def _sine_frames(freq_hz: float, amp: float, num_frames: int) -> list[bytes]:
    frames: list[bytes] = []
    idx = 0
    for _ in range(num_frames):
        buf = array.array("h")
        for _ in range(FRAME_SAMPLES):
            val = int(max(-32767, min(32767, amp * math.sin(2.0 * math.pi * freq_hz * idx / SAMPLE_RATE))))
            buf.append(val)
            idx += 1
        frames.append(buf.tobytes())
    return frames


def _rms(pcm: bytes) -> float:
    arr = array.array("h")
    arr.frombytes(pcm)
    if not arr:
        return 0.0
    return math.sqrt(sum(x * x for x in arr) / len(arr))


def main() -> None:
    rng = random.Random(42)
    # 1. CPU speed benchmark over 1000 noisy 20 ms frames
    noise_frames: list[bytes] = []
    for _ in range(1000):
        buf = array.array("h", (rng.randint(-12000, 12000) for _ in range(FRAME_SAMPLES)))
        noise_frames.append(buf.tobytes())

    flt_cpu = LiveNoiseFilter(sample_rate=SAMPLE_RATE)
    for f in noise_frames[:50]:
        flt_cpu.process(f)
    t0 = time.perf_counter()
    for f in noise_frames:
        flt_cpu.process(f)
    elapsed_ms = (time.perf_counter() - t0) * 1000.0
    ms_per_frame = round(elapsed_ms / len(noise_frames), 4)

    # 2. 50 Hz rumble attenuation (steady-state last 10 of 40 frames)
    flt_rumble = LiveNoiseFilter(sample_rate=SAMPLE_RATE)
    rumble_in = _sine_frames(50.0, 10000.0, 40)
    rumble_out = [flt_rumble.process(f) for f in rumble_in]
    in_r = _rms(b"".join(rumble_in[-10:]))
    out_r = max(1e-9, _rms(b"".join(rumble_out[-10:])))
    rumble_atten_db = round(20.0 * math.log10(out_r / in_r), 1)

    # 3. 2.55 kHz whistle attenuation (steady-state last 10 of 40 frames)
    flt_whistle = LiveNoiseFilter(sample_rate=SAMPLE_RATE)
    whistle_in = _sine_frames(2550.0, 10000.0, 40)
    whistle_out = [flt_whistle.process(f) for f in whistle_in]
    in_w = _rms(b"".join(whistle_in[-10:]))
    out_w = max(1e-9, _rms(b"".join(whistle_out[-10:])))
    whistle_atten_db = round(20.0 * math.log10(out_w / in_w), 1)

    out = {
        "sample_rate_hz": SAMPLE_RATE,
        "frame_ms": 20,
        "frames_benchmarked": len(noise_frames),
        "ms_per_frame": ms_per_frame,
        "rumble_50hz_atten_db": rumble_atten_db,
        "whistle_2550hz_atten_db": whistle_atten_db,
        "whistle_frames_detected": flt_whistle.whistle_frames,
    }
    out_path = APP_DIR / "evals" / "NOISE_FILTER_BENCH.json"
    out_path.write_text(json.dumps(out, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(out, indent=2))


if __name__ == "__main__":
    main()
