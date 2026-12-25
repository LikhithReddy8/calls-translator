"""Demo Mode (M5): repeatable scripted two-party call using cached Bulbul clips.

Runs the full live pipeline (CallRoom -> saaras:v4 -> sarvam-105b-conversations
-> bulbul:v4-flash -> Call Memory + Care reminders + streak) for judge video
recording and CI-safe verification. Clips are cached under `app/caches/demo/`
so re-runs never re-bill TTS synthesis.

CLI (from workspace root):
    set -a && . spikes/.env && set +a && python3 -m app.calls_translator.demo
"""

from __future__ import annotations

import asyncio
from dataclasses import asdict, dataclass
import json
from pathlib import Path
import time
from typing import List
import wave
from aiohttp import web
from aiohttp.test_utils import TestClient, TestServer

from .config import APP_ROOT, Settings
from .memory import MemoryService
from .sarvam_client import PersistentTTSStream, PremiumTTSClient

FRAME_BYTES = 640
SILENCE = b"\x00" * FRAME_BYTES


@dataclass(frozen=True)
class DemoTurn:
    clip_id: str
    role: str       # "caller" | "callee"
    lang: str       # "en-IN" | "kn-IN"
    text: str


DEFAULT_DEMO_SCRIPT: tuple[DemoTurn, ...] = (
    DemoTurn("demo_01_callee_kn", "callee", "kn-IN", "ಹೌದು ಮಗೂ, ಈಗ ತಿಂದೆ. BP ಚೆನ್ನಾಗಿದೆ."),
    DemoTurn("demo_02_caller_en", "caller", "en-IN", "Did you take your Dolo 650 after lunch?"),
    DemoTurn("demo_03_caller_en", "caller", "en-IN", "Thatha, Amma said she will bring Metformin tomorrow morning."),
    DemoTurn("demo_04_callee_kn", "callee", "kn-IN", "ಸರಿ ಮಗೂ, ಭಾನುವಾರ ಮತ್ತೆ phone ಮಾಡು."),
)


DEMO_ASSETS_DIR = APP_ROOT / "demo_assets"


def demo_cache_dir(settings: Settings) -> Path:
    return settings.cache_dir / "demo"


def _read_wav_pcm(path: Path) -> bytes:
    with wave.open(str(path), "rb") as wf:
        return wf.readframes(wf.getnframes())


def _find_clip_path(settings: Settings, clip_id: str) -> tuple[Path | None, bool]:
    """Return (path, is_wav) checking committed demo_assets first, then cache_dir."""
    asset = DEMO_ASSETS_DIR / f"{clip_id}.wav"
    if asset.is_file():
        return asset, True
    cached = demo_cache_dir(settings) / f"{clip_id}.raw"
    if cached.is_file():
        return cached, False
    return None, False


def clip_cache_status(settings: Settings, script: tuple[DemoTurn, ...] = DEFAULT_DEMO_SCRIPT) -> List[dict]:
    items = []
    for t in script:
        path, _is_wav = _find_clip_path(settings, t.clip_id)
        items.append({**asdict(t), "cached": path is not None})
    return items


async def ensure_demo_clips(
    settings: Settings,
    script: tuple[DemoTurn, ...] = DEFAULT_DEMO_SCRIPT,
    *,
    premium_tts: PremiumTTSClient | None = None,
) -> dict[str, tuple[bytes, bool]]:
    """Return {clip_id: (pcm_bytes, was_cached)}; prefers committed demo_assets/*.wav."""
    cdir = demo_cache_dir(settings)
    cdir.mkdir(parents=True, exist_ok=True)
    result: dict[str, tuple[bytes, bool]] = {}
    tts_cache: dict[str, PersistentTTSStream] = {}
    owns_premium = premium_tts is None
    premium = premium_tts or PremiumTTSClient(settings)
    try:
        for turn in script:
            found, is_wav = _find_clip_path(settings, turn.clip_id)
            if found is not None:
                data = _read_wav_pcm(found) if is_wav else found.read_bytes()
                result[turn.clip_id] = (data, True)
                continue
            path = cdir / f"{turn.clip_id}.raw"
            # Prefer Sarvam's latest TTS model (non-live REST) for uncached demo narration.
            prem = await premium.synthesize_pcm(turn.text, turn.lang, note=f"demo_clip:{turn.clip_id}")
            if prem is not None:
                data, _rate = prem
                path.write_bytes(data)
                result[turn.clip_id] = (data, False)
                continue
            tts = tts_cache.get(turn.lang)
            if tts is None:
                tts = PersistentTTSStream(settings, turn.lang)
                await tts.connect()
                tts_cache[turn.lang] = tts
            buf = bytearray()

            async def collect(chunk: bytes, _ttfa) -> None:
                buf.extend(chunk)

            await tts.stream_text(turn.text, collect, note=f"demo_clip:{turn.clip_id}")
            data = bytes(buf)
            path.write_bytes(data)
            result[turn.clip_id] = (data, False)
    finally:
        if owns_premium:
            await premium.close()
        for tts in tts_cache.values():
            await tts.close()
    return result


async def _play_turn(send_ws, recv_ws, pcm: bytes) -> dict:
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
                if mt == "caption":
                    caption = data
                elif mt == "latency":
                    hud = data["hud"]["last"]
                elif mt == "error":
                    raise RuntimeError(data)
                if caption is not None and hud is not None and audio_bytes > 0:
                    return

    rt = asyncio.create_task(reader())
    for i in range(0, len(pcm), FRAME_BYTES):
        chunk = pcm[i : i + FRAME_BYTES]
        if len(chunk) < FRAME_BYTES:
            chunk += b"\x00" * (FRAME_BYTES - len(chunk))
        await send_ws.send_bytes(chunk)
        await asyncio.sleep(0.02)
    eos_at = time.perf_counter()
    for _ in range(70):
        if rt.done():
            break
        await send_ws.send_bytes(SILENCE)
        await asyncio.sleep(0.02)
    await asyncio.wait_for(rt, timeout=15.0)
    return {
        "src_text": caption.get("src_text", ""),
        "tgt_text": caption.get("tgt_text", ""),
        "audio_bytes": audio_bytes,
        "clip_eos_ms": round((first_audio_at - eos_at) * 1000) if first_audio_at else -1,
        "vad_end_ms": hud["eos_to_first_audio_ms"],
        "tts_ttfa_ms": hud["tts_ttfa_ms"],
    }


async def run_scripted_demo(
    app: web.Application,
    settings: Settings,
    memory_svc: MemoryService,
    *,
    script: tuple[DemoTurn, ...] = DEFAULT_DEMO_SCRIPT,
    owner: str = "",
) -> dict:
    """Replay the scripted 4-turn call through a real CallRoom and save a Call Memory."""
    clips = await ensure_demo_clips(settings, script)
    tts_generated = sum(1 for _b, cached in clips.values() if not cached)
    turns_out = []

    async with TestClient(TestServer(app)) as client:
        r = await client.post("/api/rooms", json={"lang_a": "en-IN", "lang_b": "kn-IN", "caller_voice": "male", "callee_voice": "female"})
        room_info = await r.json()
        rid = room_info["room_id"]
        ws_caller = await client.ws_connect(f"/ws/call/{rid}/caller")
        await ws_caller.receive()
        await asyncio.sleep(0.35)
        ws_callee = await client.ws_connect(f"/ws/call/{rid}/callee")
        await ws_callee.receive()
        await asyncio.sleep(0.25)

        async def drain(ws):
            while True:
                try:
                    msg = await asyncio.wait_for(ws.receive(), timeout=0.05)
                    if msg.type != web.WSMsgType.TEXT:
                        break
                except asyncio.TimeoutError:
                    break

        for turn in script:
            await drain(ws_caller)
            await drain(ws_callee)
            send_ws, recv_ws = (ws_caller, ws_callee) if turn.role == "caller" else (ws_callee, ws_caller)
            pcm, was_cached = clips[turn.clip_id]
            res = await _play_turn(send_ws, recv_ws, pcm)
            res["clip_id"] = turn.clip_id
            res["role"] = turn.role
            res["expected_text"] = turn.text
            res["clip_cached"] = was_cached
            turns_out.append(res)
            await asyncio.sleep(res["audio_bytes"] / 32000.0 + 0.6)

        await ws_caller.send_json({"type": "hangup"})
        await ws_callee.send_json({"type": "hangup"})
        await ws_caller.close()
        await ws_callee.close()

    transcript = [
        {
            "role": t["role"],
            "src_text": t["src_text"] or t["expected_text"],
            "tgt_text": t["tgt_text"],
        }
        for t in turns_out
    ]
    mem, reminders = await memory_svc.create_memory(
        room_id=rid,
        lang_a="en-IN",
        lang_b="kn-IN",
        transcript=transcript,
        source="demo",
        owner=owner,
    )
    return {
        "room_id": rid,
        "tts_clips_generated": tts_generated,
        "turns": turns_out,
        "memory": mem.to_dict(),
        "reminders": [rm.to_dict() for rm in reminders],
        "streak": memory_svc.store.streak(owner=owner or None),
    }


async def _cli_main() -> int:
    from . import server, usage

    cfg = Settings.from_env()
    app = server.create_app(cfg)
    report = await run_scripted_demo(app, cfg, app[server.MEMORY_KEY])
    print(f"=== SCRIPTED DEMO COMPLETE (room={report['room_id']}, tts_generated={report['tts_clips_generated']}) ===")
    for t in report["turns"]:
        print(f"  [{t['role']:6s}] {t['clip_eos_ms']:4d}ms (cached={t['clip_cached']}) -> {t['tgt_text']!r}")
    print(f"Memory  : {report['memory']['summary_a']}")
    print(f"Memory_B: {report['memory']['summary_b']}")
    print(f"Reminders ({len(report['reminders'])}): {[r['text'] for r in report['reminders']]}")
    print(f"Streak  : {report['streak']}")
    print("USAGE   :", usage.summarize_usage(cfg.usage_path).format_line())
    return 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(_cli_main()))
