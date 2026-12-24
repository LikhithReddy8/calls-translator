"""Serial live e2e test for Calls Translator M1 (reuses cached clips from spikes/).

Runs caller (en-IN -> kn-IN) and callee (kn-IN -> en-IN) SEQUENTIALLY over a real
CallRoom to avoid burst WS opens (close code 1003) and keep credit spend tiny (~₹0.3).

Usage (from app/):
    set -a; . ../spikes/.env; set +a; python3 tests/test_e2e_live.py
"""

from __future__ import annotations

import asyncio
import json
import os
from pathlib import Path
import sys
import time
from aiohttp import web
from aiohttp.test_utils import TestClient, TestServer

APP_DIR = Path(__file__).resolve().parent.parent
if str(APP_DIR) not in sys.path:
    sys.path.insert(0, str(APP_DIR))

from calls_translator import config, server, usage  # noqa: E402

SPIKE_AUDIO = APP_DIR.parent / "spikes" / "full_duplex" / "out"
KN_CLIP = SPIKE_AUDIO / "kn_v4flash.raw"
EN_CLIP = SPIKE_AUDIO / "en_v4flash.raw"
FRAME_BYTES = 320 * 2  # 20 ms at 16 kHz linear16
SILENCE_FRAME = b"\x00" * FRAME_BYTES


async def stream_clip_and_wait(
    send_ws,
    recv_ws,
    pcm: bytes,
    *,
    trailing_frames: int = 55,
    timeout_s: float = 12.0,
) -> dict:
    audio_bytes = 0
    captions = []
    hearing = []
    hud = None
    gate_seen = False
    clip_eos_at = None
    first_audio_at = None

    async def reader():
        nonlocal audio_bytes, hud, gate_seen, first_audio_at
        async for msg in recv_ws:
            if msg.type == web.WSMsgType.BINARY:
                if first_audio_at is None:
                    first_audio_at = time.perf_counter()
                audio_bytes += len(msg.data)
            elif msg.type == web.WSMsgType.TEXT:
                data = json.loads(msg.data)
                mt = data.get("type")
                if mt == "caption":
                    captions.append(data)
                elif mt == "hearing":
                    hearing.append(data)
                elif mt == "latency":
                    hud = data["hud"]
                elif mt == "gate":
                    gate_seen = True
                elif mt == "error":
                    raise RuntimeError(f"WS error: {data}")
                if captions and audio_bytes > 0 and hud is not None:
                    await asyncio.sleep(0.25)
                    return

    read_task = asyncio.create_task(reader())

    # Send 20 ms frames in real time (just like the browser PWA)
    for i in range(0, len(pcm), FRAME_BYTES):
        chunk = pcm[i : i + FRAME_BYTES]
        if len(chunk) < FRAME_BYTES:
            chunk += b"\x00" * (FRAME_BYTES - len(chunk))
        await send_ws.send_bytes(chunk)
        await asyncio.sleep(0.02)

    clip_eos_at = time.perf_counter()

    # Trailing silence to trigger VAD speech_end
    for _ in range(trailing_frames):
        if read_task.done():
            break
        await send_ws.send_bytes(SILENCE_FRAME)
        await asyncio.sleep(0.02)

    await asyncio.wait_for(read_task, timeout=timeout_s)
    true_eos_ms = round((first_audio_at - clip_eos_at) * 1000) if (first_audio_at and clip_eos_at) else -1
    return {
        "captions": captions,
        "hearing": hearing,
        "audio_bytes": audio_bytes,
        "hud": hud,
        "gate_seen": gate_seen,
        "clip_eos_to_first_audio_ms": true_eos_ms,
    }


async def main() -> int:
    cfg = config.Settings.from_env()
    if not cfg.sarvam_api_key:
        print("FAIL: SARVAM_API_KEY not set")
        return 1
    assert KN_CLIP.is_file() and EN_CLIP.is_file(), "Cached clips missing in spikes/full_duplex/out/"

    app = server.create_app(cfg)
    async with TestClient(TestServer(app)) as client:
        r = await client.post("/api/rooms", json={"lang_a": "en-IN", "lang_b": "kn-IN"})
        assert r.status == 201, await r.text()
        room = await r.json()
        rid = room["room_id"]

        # Open sequentially with tiny pause to avoid WS burst close code 1003.
        ws_caller = await client.ws_connect(f"/ws/call/{rid}/caller")
        ready_caller = json.loads((await ws_caller.receive()).data)
        assert ready_caller["type"] == "ready", ready_caller
        await asyncio.sleep(0.35)

        ws_callee = await client.ws_connect(f"/ws/call/{rid}/callee")
        ready_callee = json.loads((await ws_callee.receive()).data)
        assert ready_callee["type"] == "ready", ready_callee
        # Drain initial participants notifications
        await asyncio.sleep(0.2)

        # Drain any queued JSON before leg 1
        async def drain(ws):
            while True:
                try:
                    msg = await asyncio.wait_for(ws.receive(), timeout=0.05)
                    if msg.type != web.WSMsgType.TEXT:
                        break
                except asyncio.TimeoutError:
                    break

        await drain(ws_caller)
        await drain(ws_callee)

        # Leg 1: callee (kn-IN) -> caller (en-IN) via direct STT translate mode
        kn_pcm = KN_CLIP.read_bytes()
        res_kn = await stream_clip_and_wait(ws_callee, ws_caller, kn_pcm)
        kn_last = res_kn["hud"]["last"]
        kn_cap = res_kn["captions"][0]["tgt_text"]
        print(f"[LEG A kn->en] caption={kn_cap!r} audio={res_kn['audio_bytes']}B "
              f"clip_EOS->1stAudio={res_kn['clip_eos_to_first_audio_ms']}ms "
              f"vad_end->1stAudio={kn_last['eos_to_first_audio_ms']}ms ttfa={kn_last['tts_ttfa_ms']}ms "
              f"spec={kn_last['speculative_hit']} hearing_count={len(res_kn['hearing'])}")

        # Wait for caller's playback + 250ms echo gate to clear before starting Leg 2
        leg1_dur_s = res_kn["audio_bytes"] / float(cfg.sample_rate * 2)
        await asyncio.sleep(leg1_dur_s + 0.55)
        await drain(ws_caller)
        await drain(ws_callee)

        # Leg 2: caller (en-IN) -> callee (kn-IN) via STT + mayura:v1 + clause TTS
        en_pcm = EN_CLIP.read_bytes()
        res_en = await stream_clip_and_wait(ws_caller, ws_callee, en_pcm)
        en_last = res_en["hud"]["last"]
        en_cap = res_en["captions"][0]["tgt_text"]
        en_src = res_en["captions"][0].get("src_text", "")
        print(f"[LEG B en->kn] src={en_src!r} caption={en_cap!r} audio={res_en['audio_bytes']}B "
              f"clip_EOS->1stAudio={res_en['clip_eos_to_first_audio_ms']}ms "
              f"vad_end->1stAudio={en_last['eos_to_first_audio_ms']}ms tr={en_last['translate_ms']}ms "
              f"ttfa={en_last['tts_ttfa_ms']}ms spec={en_last['speculative_hit']}")

        await ws_caller.send_json({"type": "hangup"})
        await ws_callee.send_json({"type": "hangup"})
        await ws_caller.close()
        await ws_callee.close()

    # Assertions (honest end-to-end clip_EOS -> 1st audio + full source survival!)
    assert kn_cap and res_kn["audio_bytes"] > 0
    assert en_cap and res_en["audio_bytes"] > 0
    en_src_low = en_src.lower()
    assert "eat" in en_src_low and "lunch" in en_src_low, f"Source utterance truncated: {en_src!r}"
    kn_ms = res_kn["clip_eos_to_first_audio_ms"]
    en_ms = res_en["clip_eos_to_first_audio_ms"]
    assert kn_ms <= 1000, f"kn->en regression: {kn_ms}ms > 1000ms"
    assert en_ms <= 1600, f"en->kn regression: {en_ms}ms > 1600ms"

    if kn_ms > 500:
        print(f"[NOTE] kn->en {kn_ms}ms passed regression gate (<=1000ms); above 500ms stretch target.")
    if en_ms > 800:
        print(f"[NOTE] en->kn {en_ms}ms passed regression gate (<=1600ms); above 800ms stretch target.")

    summary = usage.summarize_usage(cfg.usage_path)
    print(f"[USAGE] {summary.format_line()}")
    print("E2E_LIVE PASS")
    return 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
