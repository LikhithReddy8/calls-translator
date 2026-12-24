"""Serial language-matrix E2E (M8): en<->hi, en<->te, en<->ta (1 turn each way).

Reuses cached clips from spikes/lang_and_quality/out/ and app/demo_assets/ so
credit spend stays tiny (~₹0.5). Asserts valid transcripts & target scripts.

Usage (from workspace root):
    set -a && . spikes/.env && set +a && python3 app/tests/test_lang_matrix_live.py
"""

from __future__ import annotations

import asyncio
import json
from pathlib import Path
import sys
import time
import wave
from aiohttp import web
from aiohttp.test_utils import TestClient, TestServer

APP_DIR = Path(__file__).resolve().parent.parent
if str(APP_DIR) not in sys.path:
    sys.path.insert(0, str(APP_DIR))

from calls_translator import config, server, usage  # noqa: E402

LANG_DIR = APP_DIR.parent / "spikes" / "lang_and_quality" / "out"
EN_WAV = APP_DIR / "demo_assets" / "demo_02_caller_en.wav"
FRAME_BYTES = 640
SILENCE = b"\x00" * FRAME_BYTES


def _read_wav_pcm(path: Path) -> bytes:
    with wave.open(str(path), "rb") as wf:
        return wf.readframes(wf.getnframes())


def _has_range(text: str, lo: str, hi: str) -> bool:
    return any(lo <= ch <= hi for ch in text)


async def play_one(send_ws, recv_ws, pcm: bytes) -> dict:
    first_audio_at = None
    audio_bytes = 0
    caption = None

    async def reader():
        nonlocal first_audio_at, audio_bytes, caption
        async for msg in recv_ws:
            if msg.type == web.WSMsgType.BINARY:
                if first_audio_at is None:
                    first_audio_at = time.perf_counter()
                audio_bytes += len(msg.data)
            elif msg.type == web.WSMsgType.TEXT:
                d = json.loads(msg.data)
                if d.get("type") == "caption":
                    caption = d
                elif d.get("type") == "error":
                    raise RuntimeError(d)
                if caption is not None and audio_bytes > 0:
                    return

    rt = asyncio.create_task(reader())
    for i in range(0, len(pcm), FRAME_BYTES):
        c = pcm[i : i + FRAME_BYTES]
        if len(c) < FRAME_BYTES:
            c += b"\x00" * (FRAME_BYTES - len(c))
        await send_ws.send_bytes(c)
        await asyncio.sleep(0.02)
    eos_at = time.perf_counter()
    for _ in range(70):
        if rt.done():
            break
        await send_ws.send_bytes(SILENCE)
        await asyncio.sleep(0.02)
    await asyncio.wait_for(rt, timeout=15.0)
    ms = round((first_audio_at - eos_at) * 1000) if first_audio_at else -1
    return {"ms": ms, "audio_bytes": audio_bytes, "src": caption.get("src_text", ""), "tgt": caption.get("tgt_text", "")}


async def main() -> int:
    cfg = config.Settings.from_env()
    en_pcm = _read_wav_pcm(EN_WAV)
    pairs = [
        ("hi-IN", LANG_DIR / "hi-IN.raw", "\u0900", "\u097F"),
        ("te-IN", LANG_DIR / "te-IN.raw", "\u0C00", "\u0C7F"),
        ("ta-IN", LANG_DIR / "ta-IN.raw", "\u0B80", "\u0BFF"),
    ]
    app = server.create_app(cfg)
    async with TestClient(TestServer(app)) as client:
        for lang_b, clip_path, lo, hi in pairs:
            r = await client.post("/api/rooms", json={"lang_a": "en-IN", "lang_b": lang_b})
            rid = (await r.json())["room_id"]
            ws_a = await client.ws_connect(f"/ws/call/{rid}/caller")
            await ws_a.receive()
            await asyncio.sleep(0.35)
            ws_b = await client.ws_connect(f"/ws/call/{rid}/callee")
            await ws_b.receive()
            await asyncio.sleep(0.2)

            # 1. X -> en
            res_in = await play_one(ws_b, ws_a, clip_path.read_bytes())
            print(f"[{lang_b}->en] {res_in['ms']:4d}ms src={res_in['src']!r} -> tgt={res_in['tgt']!r}")
            assert res_in["tgt"] and res_in["audio_bytes"] > 0
            await asyncio.sleep(res_in["audio_bytes"] / 32000.0 + 0.5)

            # 2. en -> X
            res_out = await play_one(ws_a, ws_b, en_pcm)
            print(f"[en->{lang_b}] {res_out['ms']:4d}ms src={res_out['src']!r} -> tgt={res_out['tgt']!r}")
            assert res_out["tgt"] and res_out["audio_bytes"] > 0
            assert _has_range(res_out["tgt"], lo, hi), f"Missing target script for {lang_b}: {res_out['tgt']!r}"

            await ws_a.send_json({"type": "hangup"})
            await ws_b.send_json({"type": "hangup"})
            await ws_a.close()
            await ws_b.close()
            await asyncio.sleep(0.5)

    print("[USAGE]", usage.summarize_usage(cfg.usage_path).format_line())
    print("LANG_MATRIX_LIVE PASS")
    return 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
