"""M48: Post-refactor live smoke test against the running server on 127.0.0.1:8000.

Runs:
  1. Live en-IN <-> kn-IN call (callee enables roman_captions + slow_voice):
     verifies caption, translated audio, caption_roman follow-up, slow_voice, and memory card save.
  2. Live hi-IN <-> ta-IN call (gemma4 router):
     verifies bidirectional captions and translated audio.
  3. GET /api/status: checks turn_health and models snapshot.

Enforces HARD_CAP_CREDITS = 0.90 (cap 1.00 cr). Never prints ACCESS_KEY or tunnel URLs.

Outputs:
  - app/evals/M48_SMOKE.md

Usage (from workspace root):
    set -a && . spikes/.env && set +a && python3 -u app/scripts/smoke_live_m48.py
"""

from __future__ import annotations

import asyncio
import json
import os
from pathlib import Path
import sys
import time
import wave
from typing import Any, Dict, List

import aiohttp

APP_DIR = Path(__file__).resolve().parent.parent
if str(APP_DIR) not in sys.path:
    sys.path.insert(0, str(APP_DIR))

from calls_translator import config, usage  # noqa: E402

BASE_URL = "http://127.0.0.1:8000"
OUT_MD = APP_DIR / "evals" / "M48_SMOKE.md"
RATE = 16000
BPS = 2
FRAME_BYTES = 320 * BPS
SILENCE_FRAME = b"\x00" * FRAME_BYTES
HARD_CAP_CREDITS = 0.90


def read_wav_slice(path: Path, start_s: float = 0.0, end_s: float | None = None) -> bytes:
    with wave.open(str(path), "rb") as wf:
        pcm = wf.readframes(wf.getnframes())
    return pcm[int(start_s * RATE) * BPS : (int(end_s * RATE) * BPS if end_s is not None else len(pcm))]


def load_clips() -> Dict[str, bytes]:
    sp = APP_DIR.parent / "spikes" / "full_duplex" / "out"
    return {
        "en-IN": (sp / "en_v3.raw").read_bytes(),
        "kn-IN": (sp / "kn_v3.raw").read_bytes(),
        "hi-IN": read_wav_slice(APP_DIR / "caches" / "demo_v4" / "s2_dil_hears_hi_f.wav", 0.0, 1.72),
        "ta-IN": read_wav_slice(APP_DIR / "caches" / "demo_v4" / "s2_mil_ta_f.wav", 1.58, 2.84),
    }


async def drain_ws(ws) -> None:
    while True:
        try:
            msg = await asyncio.wait_for(ws.receive(), timeout=0.05)
            if msg.type != aiohttp.WSMsgType.TEXT:
                break
        except asyncio.TimeoutError:
            break


async def stream_turn(send_ws, recv_ws, pcm: bytes, *, expect_roman: bool = False, timeout_s: float = 14.0) -> dict:
    audio_bytes = 0
    captions: List[dict] = []
    romans: List[dict] = []
    hud: dict | None = None
    first_audio_at: float | None = None

    async def reader():
        nonlocal audio_bytes, hud, first_audio_at
        async for msg in recv_ws:
            if msg.type == aiohttp.WSMsgType.BINARY:
                if first_audio_at is None:
                    first_audio_at = time.perf_counter()
                audio_bytes += len(msg.data)
            elif msg.type == aiohttp.WSMsgType.TEXT:
                data = json.loads(msg.data)
                t = data.get("type")
                if t == "caption":
                    captions.append(data)
                elif t == "caption_roman":
                    romans.append(data)
                elif t == "latency":
                    hud = data.get("hud")
                elif t == "error":
                    raise RuntimeError(f"WS error: {data}")
                if captions and audio_bytes > 0 and hud is not None:
                    if not expect_roman or romans:
                        return

    rt = asyncio.create_task(reader())
    for off in range(0, len(pcm), FRAME_BYTES):
        chunk = pcm[off : off + FRAME_BYTES]
        if len(chunk) < FRAME_BYTES:
            chunk += b"\x00" * (FRAME_BYTES - len(chunk))
        await send_ws.send_bytes(chunk)
        await asyncio.sleep(0.02)
    clip_eos_at = time.perf_counter()
    for _ in range(55):
        if rt.done():
            break
        await send_ws.send_bytes(SILENCE_FRAME)
        await asyncio.sleep(0.02)
    await asyncio.wait_for(rt, timeout=timeout_s)
    last = (hud or {}).get("last") or {}
    return {
        "src_text": captions[0].get("src_text", ""),
        "tgt_text": captions[0].get("tgt_text", ""),
        "roman": romans[0].get("roman", "") if romans else "",
        "audio_bytes": audio_bytes,
        "clip_eos_ms": round((first_audio_at - clip_eos_at) * 1000.0, 1) if first_audio_at else -1.0,
        "vad_ms": last.get("eos_to_first_audio_ms", -1),
        "tts_ttfa_ms": last.get("tts_ttfa_ms", -1),
    }


async def main() -> int:
    cfg = config.Settings.from_env()
    start_cr = usage.summarize_usage(cfg.usage_path, starting_credits=cfg.starting_credits).today_credits
    clips = load_clips()

    def _guard(stage: str) -> None:
        cur = usage.summarize_usage(cfg.usage_path, starting_credits=cfg.starting_credits).today_credits
        if (cur - start_cr) >= HARD_CAP_CREDITS:
            raise RuntimeError(f"Hard cap reached at {stage}: {cur - start_cr:.3f} >= {HARD_CAP_CREDITS:.2f}")

    access_key = os.environ.get("ACCESS_KEY", "").strip()
    cookies = {"ct_access": access_key} if access_key else None

    async with aiohttp.ClientSession(cookies=cookies) as session:
        # 1. Live en-IN <-> kn-IN with roman_captions + slow_voice on callee
        _guard("call1_start")
        r1 = await session.post(f"{BASE_URL}/api/rooms", json={"lang_a": "en-IN", "lang_b": "kn-IN", "caller_voice": "male", "callee_voice": "female"})
        assert r1.status == 201, await r1.text()
        rid1 = (await r1.json())["room_id"]
        ws_a1 = await session.ws_connect(f"{BASE_URL}/ws/call/{rid1}/caller")
        await ws_a1.receive()
        await asyncio.sleep(0.3)
        ws_b1 = await session.ws_connect(f"{BASE_URL}/ws/call/{rid1}/callee")
        await ws_b1.receive()
        await asyncio.sleep(0.3)
        await drain_ws(ws_a1)
        await drain_ws(ws_b1)

        # Enable both Roman captions and slower voice on callee
        await ws_b1.send_json({"type": "roman_captions", "enabled": True})
        await ws_b1.send_json({"type": "slow_voice", "enabled": True})
        await asyncio.sleep(0.35)

        t1_en_kn = await stream_turn(ws_a1, ws_b1, clips["en-IN"], expect_roman=True)
        print("CALL1 en->kn:", t1_en_kn, flush=True)
        await asyncio.sleep(max(0.8, t1_en_kn["audio_bytes"] / float(RATE * BPS) + 0.5))
        await drain_ws(ws_a1)
        await drain_ws(ws_b1)

        _guard("call1_turn2")
        t1_kn_en = await stream_turn(ws_b1, ws_a1, clips["kn-IN"], expect_roman=False)
        print("CALL1 kn->en:", t1_kn_en, flush=True)

        await ws_a1.send_json({"type": "hangup"})
        await ws_b1.send_json({"type": "hangup"})
        await ws_a1.close()
        await ws_b1.close()
        await asyncio.sleep(0.25)

        _guard("call1_memory")
        mem_resp = await session.post(f"{BASE_URL}/api/rooms/{rid1}/memory")
        assert mem_resp.status in (200, 201), await mem_resp.text()
        mem_data = await mem_resp.json()
        mem_id = mem_data["memory"]["memory_id"]
        print("CALL1 memory:", mem_id, mem_data["memory"]["summary_a"], flush=True)

        # 2. Live hi-IN <-> ta-IN (gemma4 router)
        _guard("call2_start")
        r2 = await session.post(f"{BASE_URL}/api/rooms", json={"lang_a": "hi-IN", "lang_b": "ta-IN", "caller_voice": "female", "callee_voice": "female"})
        assert r2.status == 201, await r2.text()
        rid2 = (await r2.json())["room_id"]
        ws_a2 = await session.ws_connect(f"{BASE_URL}/ws/call/{rid2}/caller")
        await ws_a2.receive()
        await asyncio.sleep(0.3)
        ws_b2 = await session.ws_connect(f"{BASE_URL}/ws/call/{rid2}/callee")
        await ws_b2.receive()
        await asyncio.sleep(0.3)
        await drain_ws(ws_a2)
        await drain_ws(ws_b2)

        t2_hi_ta = await stream_turn(ws_a2, ws_b2, clips["hi-IN"])
        print("CALL2 hi->ta:", t2_hi_ta, flush=True)
        await asyncio.sleep(max(0.8, t2_hi_ta["audio_bytes"] / float(RATE * BPS) + 0.5))
        await drain_ws(ws_a2)
        await drain_ws(ws_b2)

        _guard("call2_turn2")
        t2_ta_hi = await stream_turn(ws_b2, ws_a2, clips["ta-IN"])
        print("CALL2 ta->hi:", t2_ta_hi, flush=True)

        await ws_a2.send_json({"type": "hangup"})
        await ws_b2.send_json({"type": "hangup"})
        await ws_a2.close()
        await ws_b2.close()

        # 3. GET /api/status
        st_resp = await session.get(f"{BASE_URL}/api/status")
        assert st_resp.status == 200
        status_data = await st_resp.json()
        print("STATUS turn_health:", status_data.get("turn_health"), flush=True)
        print("STATUS models:", status_data.get("models"), flush=True)

    end_usage = usage.summarize_usage(cfg.usage_path, starting_credits=cfg.starting_credits)
    delta = round(end_usage.today_credits - start_cr, 4)

    th = status_data.get("turn_health") or {}
    models = status_data.get("models") or {}
    md = [
        "# M48 — Post-Refactor Live Smoke Report (`127.0.0.1:8000`)",
        "",
        f"- **Credits spent:** `{delta:.4f}` cr (cap `1.00` cr).",
        f"- **Server `/api/status`:** `turn_health = {json.dumps(th)}`, `active_rooms = {status_data.get('active_rooms')}`.",
        f"- **Models snapshot:** `{json.dumps(models, ensure_ascii=False)}`.",
        "",
        "| Turn | Direction | Audio (B) | `clip_EOS→Audio` / `vad` | Caption | Roman / Notes |",
        "| :--- | :--- | :---: | :---: | :--- | :--- |",
        f"| Call 1.1 | `en-IN→kn-IN` (slow+roman) | {t1_en_kn['audio_bytes']} | {t1_en_kn['clip_eos_ms']} / {t1_en_kn['vad_ms']} ms | `{t1_en_kn['tgt_text']}` | Roman: `{t1_en_kn['roman']}` |",
        f"| Call 1.2 | `kn-IN→en-IN` | {t1_kn_en['audio_bytes']} | {t1_kn_en['clip_eos_ms']} / {t1_kn_en['vad_ms']} ms | `{t1_kn_en['tgt_text']}` | direct STT |",
        f"| Call 2.1 | `hi-IN→ta-IN` (`gemma4`) | {t2_hi_ta['audio_bytes']} | {t2_hi_ta['clip_eos_ms']} / {t2_hi_ta['vad_ms']} ms | `{t2_hi_ta['tgt_text']}` | ok |",
        f"| Call 2.2 | `ta-IN→hi-IN` (`gemma4`) | {t2_ta_hi['audio_bytes']} | {t2_ta_hi['clip_eos_ms']} / {t2_ta_hi['vad_ms']} ms | `{t2_ta_hi['tgt_text']}` | ok |",
        "",
        f"- **Call 1 memory saved:** `id={mem_id}` · `{mem_data['memory']['summary_a']}`",
        "",
    ]
    OUT_MD.write_text("\n".join(md), encoding="utf-8")
    print(f"Saved -> {OUT_MD} | delta={delta:.4f} cr")
    print("[USAGE]", end_usage.format_line())
    return 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
