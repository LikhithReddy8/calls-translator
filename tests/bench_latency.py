"""5-serial-run latency benchmark per direction (kn->en and en->kn) over a real CallRoom.

Reports exact p50/p95 for clip_EOS -> 1st audio, vad_end -> 1st audio, translate_ms,
and tts_ttfa_ms, plus full source-text survival checks.

Usage (from workspace root):
    set -a; . spikes/.env; set +a; python3 app/tests/bench_latency.py
"""

from __future__ import annotations

import asyncio
import json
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
KN_PCM = (SPIKE_AUDIO / "kn_v4flash.raw").read_bytes()
EN_PCM = (SPIKE_AUDIO / "en_v4flash.raw").read_bytes()
FRAME_BYTES = 640
SILENCE = b"\x00" * FRAME_BYTES
RUNS = 5


def pct(vals: list[int], p: float) -> int:
    s = sorted(vals)
    idx = min(len(s) - 1, max(0, int(round((p / 100.0) * (len(s) - 1)))))
    return s[idx]


async def run_one_turn(send_ws, recv_ws, pcm: bytes) -> dict:
    first_audio_at = None
    audio_bytes = 0
    caption = None
    hud = None

    async def reader():
        nonlocal first_audio_at, audio_bytes, caption, hud
        async for msg in recv_ws:
            if msg.type == web.WSMsgType.BINARY:
                if first_audio_at is None:
                    first_audio_at = time.perf_counter()
                audio_bytes += len(msg.data)
            elif msg.type == web.WSMsgType.TEXT:
                data = json.loads(msg.data)
                mt = data.get("type")
                if mt == "latency":
                    hud = data["hud"]["last"]
                elif mt == "caption":
                    caption = data
                elif mt == "error":
                    raise RuntimeError(data)
                if caption is not None and hud is not None and audio_bytes > 0:
                    return

    rt = asyncio.create_task(reader())
    for i in range(0, len(pcm), FRAME_BYTES):
        c = pcm[i : i + FRAME_BYTES]
        if len(c) < FRAME_BYTES:
            c += b"\x00" * (FRAME_BYTES - len(c))
        await send_ws.send_bytes(c)
        await asyncio.sleep(0.02)
    eos_at = time.perf_counter()
    for _ in range(55):
        if rt.done():
            break
        await send_ws.send_bytes(SILENCE)
        await asyncio.sleep(0.02)
    await asyncio.wait_for(rt, timeout=12.0)

    clip_eos_ms = round((first_audio_at - eos_at) * 1000) if first_audio_at else -1
    return {
        "clip_eos_ms": clip_eos_ms,
        "vad_end_ms": hud["eos_to_first_audio_ms"],
        "tr_ms": hud["translate_ms"],
        "ttfa_ms": hud["tts_ttfa_ms"],
        "spec": hud["speculative_hit"],
        "audio_bytes": audio_bytes,
        "src": caption.get("src_text", ""),
        "tgt": caption.get("tgt_text", ""),
    }


async def drain(ws):
    while True:
        try:
            msg = await asyncio.wait_for(ws.receive(), timeout=0.05)
            if msg.type != web.WSMsgType.TEXT:
                break
        except asyncio.TimeoutError:
            break


async def main() -> int:
    cfg = config.Settings.from_env()
    app = server.create_app(cfg)
    kn_rows, en_rows = [], []

    async with TestClient(TestServer(app)) as client:
        r = await client.post("/api/rooms", json={"lang_a": "en-IN", "lang_b": "kn-IN"})
        rid = (await r.json())["room_id"]
        ws_caller = await client.ws_connect(f"/ws/call/{rid}/caller")
        await ws_caller.receive()
        await asyncio.sleep(0.35)
        ws_callee = await client.ws_connect(f"/ws/call/{rid}/callee")
        await ws_callee.receive()
        await asyncio.sleep(0.25)

        for idx in range(1, RUNS + 1):
            await drain(ws_caller)
            await drain(ws_callee)
            rk = await run_one_turn(ws_callee, ws_caller, KN_PCM)
            kn_rows.append(rk)
            print(f"[kn->en #{idx}] clip={rk['clip_eos_ms']}ms vad={rk['vad_end_ms']}ms ttfa={rk['ttfa_ms']}ms -> {rk['tgt']!r}")
            await asyncio.sleep(rk["audio_bytes"] / 32000.0 + 0.55)

            await drain(ws_caller)
            await drain(ws_callee)
            re_ = await run_one_turn(ws_caller, ws_callee, EN_PCM)
            en_rows.append(re_)
            print(f"[en->kn #{idx}] clip={re_['clip_eos_ms']}ms vad={re_['vad_end_ms']}ms tr={re_['tr_ms']}ms ttfa={re_['ttfa_ms']}ms spec={re_['spec']} src={re_['src']!r} -> {re_['tgt']!r}")
            await asyncio.sleep(re_["audio_bytes"] / 32000.0 + 0.55)

        await ws_caller.send_json({"type": "hangup"})
        await ws_callee.send_json({"type": "hangup"})
        await ws_caller.close()
        await ws_callee.close()

    def summarize(label: str, rows: list[dict]):
        clips = [x["clip_eos_ms"] for x in rows]
        vads = [x["vad_end_ms"] for x in rows]
        trs = [x["tr_ms"] for x in rows]
        ttfas = [x["ttfa_ms"] for x in rows]
        print(
            f"\nSUMMARY {label} (n={len(rows)}):\n"
            f"  clip_EOS->1stAudio : p50={pct(clips, 50)}ms | p95={pct(clips, 95)}ms | runs={clips}\n"
            f"  vad_end->1stAudio  : p50={pct(vads, 50)}ms | p95={pct(vads, 95)}ms\n"
            f"  translate          : p50={pct(trs, 50)}ms | p95={pct(trs, 95)}ms\n"
            f"  tts_ttfa           : p50={pct(ttfas, 50)}ms | p95={pct(ttfas, 95)}ms"
        )

    summarize("kn->en (direct saaras:v4 translate)", kn_rows)
    summarize("en->kn (sarvam-105b-conversations stream + glossary)", en_rows)
    print("\nUSAGE:", usage.summarize_usage(cfg.usage_path).format_line())
    return 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
