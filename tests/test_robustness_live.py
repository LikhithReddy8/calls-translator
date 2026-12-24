"""Real-world robustness live test (M4.5):
1. Elderly-style mid-sentence pauses: "Ajji," [500ms] "did you take" [800ms] "your BP tablet?"
   Measures how many captions/audio bursts fire and whether the full coherent utterance survives.
2. 15 dB SNR background noise (low-passed fan/traffic noise) mixed into kn_v4flash.raw.
   Verifies transcript/translation still holds cleanly.

Caches synthetic TTS fragments under app/caches/fixtures/ so re-runs stay cheap.

Usage (from workspace root):
    set -a && . spikes/.env && set +a && python3 app/tests/test_robustness_live.py
"""

from __future__ import annotations

import asyncio
import json
import math
from pathlib import Path
import random
import struct
import sys
import time
from aiohttp import web
from aiohttp.test_utils import TestClient, TestServer

APP_DIR = Path(__file__).resolve().parent.parent
if str(APP_DIR) not in sys.path:
    sys.path.insert(0, str(APP_DIR))

from calls_translator import config, sarvam_client, server, usage  # noqa: E402

FIX_DIR = APP_DIR / "caches" / "fixtures"
SPIKE_KN = APP_DIR.parent / "spikes" / "full_duplex" / "out" / "kn_v4flash.raw"
RATE = 16000
FRAME_BYTES = 640


def mix_noise_snr_db(pcm: bytes, snr_db: float = 15.0, seed: int = 42) -> bytes:
    """Mix synthetic low-passed fan/traffic noise at exact target SNR (dB)."""
    n = len(pcm) // 2
    samples = struct.unpack(f"<{n}h", pcm[: n * 2])
    sig_rms = math.sqrt(sum(s * s for s in samples) / max(1, n))
    rng = random.Random(seed)
    # 1-pole low-pass filtered noise approximates fan rumble / street traffic hum
    raw_noise = []
    y = 0.0
    for _ in range(n):
        x = rng.uniform(-1.0, 1.0)
        y = 0.85 * y + 0.15 * x
        raw_noise.append(y)
    noise_rms = math.sqrt(sum(v * v for v in raw_noise) / max(1, n))
    target_noise_rms = sig_rms / (10.0 ** (snr_db / 20.0))
    scale = target_noise_rms / max(1e-9, noise_rms)
    mixed = [max(-32768, min(32767, int(round(samples[i] + raw_noise[i] * scale)))) for i in range(n)]
    return struct.pack(f"<{n}h", *mixed)


async def get_or_synth(cfg: config.Settings, name: str, text: str, lang: str) -> bytes:
    FIX_DIR.mkdir(parents=True, exist_ok=True)
    path = FIX_DIR / f"{name}.raw"
    if path.is_file():
        return path.read_bytes()
    tts = sarvam_client.PersistentTTSStream(cfg, lang)
    buf = bytearray()

    async def collect(chunk: bytes, _ttfa):
        buf.extend(chunk)

    try:
        await tts.stream_text(text, collect, note=f"fixture:{name}")
    finally:
        await tts.close()
    data = bytes(buf)
    path.write_bytes(data)
    return data


async def stream_and_collect(send_ws, recv_ws, pcm: bytes, *, wait_after_s: float = 2.0) -> dict:
    captions = []
    audio_bytes = 0

    async def reader():
        nonlocal audio_bytes
        async for msg in recv_ws:
            if msg.type == web.WSMsgType.BINARY:
                audio_bytes += len(msg.data)
            elif msg.type == web.WSMsgType.TEXT:
                d = json.loads(msg.data)
                if d.get("type") == "caption":
                    captions.append(d)
                elif d.get("type") == "error":
                    raise RuntimeError(d)

    rt = asyncio.create_task(reader())
    for i in range(0, len(pcm), FRAME_BYTES):
        c = pcm[i : i + FRAME_BYTES]
        if len(c) < FRAME_BYTES:
            c += b"\x00" * (FRAME_BYTES - len(c))
        await send_ws.send_bytes(c)
        await asyncio.sleep(0.02)
    sil = b"\x00" * FRAME_BYTES
    end_t = time.monotonic() + wait_after_s
    while time.monotonic() < end_t:
        await send_ws.send_bytes(sil)
        await asyncio.sleep(0.02)
    await asyncio.sleep(0.6)
    rt.cancel()
    try:
        await rt
    except asyncio.CancelledError:
        pass
    return {"captions": captions, "audio_bytes": audio_bytes}


async def main() -> int:
    cfg = config.Settings.from_env()
    p1 = await get_or_synth(cfg, "pause_1_ajji", "Grandma,", "en-IN")
    p2 = await get_or_synth(cfg, "pause_2_did_you_take", "did you take", "en-IN")
    p3 = await get_or_synth(cfg, "pause_3_bp_tablet", "your BP tablet?", "en-IN")
    pause_clip = p1 + (b"\x00" * int(RATE * 2 * 0.5)) + p2 + (b"\x00" * int(RATE * 2 * 0.8)) + p3
    noisy_kn = mix_noise_snr_db(SPIKE_KN.read_bytes(), snr_db=15.0)

    app = server.create_app(cfg)
    async with TestClient(TestServer(app)) as client:
        r = await client.post("/api/rooms", json={"lang_a": "en-IN", "lang_b": "kn-IN"})
        rid = (await r.json())["room_id"]
        ws_caller = await client.ws_connect(f"/ws/call/{rid}/caller")
        await ws_caller.receive()
        await asyncio.sleep(0.35)
        ws_callee = await client.ws_connect(f"/ws/call/{rid}/callee")
        await ws_callee.receive()
        await asyncio.sleep(0.25)

        print(f"--- 1. PAUSE TEST (500ms + 800ms mid-sentence gaps, clip={len(pause_clip)/32000:.2f}s) ---")
        res_p = await stream_and_collect(ws_caller, ws_callee, pause_clip, wait_after_s=2.2)
        print(f"  captions_emitted = {len(res_p['captions'])}")
        for i, c in enumerate(res_p["captions"], 1):
            print(f"  [{i}] src={c.get('src_text')!r} -> tgt={c.get('tgt_text')!r}")

        # Wait for echo gate to clear before noise test
        await asyncio.sleep(res_p["audio_bytes"] / 32000.0 + 0.8)

        print("\n--- 2. 15 dB SNR NOISE TEST (kn_v4flash.raw + low-pass fan/traffic hum) ---")
        res_n = await stream_and_collect(ws_callee, ws_caller, noisy_kn, wait_after_s=1.8)
        print(f"  captions_emitted = {len(res_n['captions'])}")
        for i, c in enumerate(res_n["captions"], 1):
            print(f"  [{i}] tgt={c.get('tgt_text')!r}")

        await ws_caller.send_json({"type": "hangup"})
        await ws_callee.send_json({"type": "hangup"})
        await ws_caller.close()
        await ws_callee.close()

    print("\n[USAGE]", usage.summarize_usage(cfg.usage_path).format_line())
    return 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
