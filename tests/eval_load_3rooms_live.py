"""M22 live 3-simultaneous-room (6-participant) load test.

Opens 3 concurrent CallRooms (6 headless WS clients) at the same time using
committed demo WAVs, checks for any 1003/429 errors, measures per-room p50/p95
latency, checks rate usage vs Sarvam limits (STT/TTS 150/min, LLM 50/min),
verifies the concurrent-room cap (default 4 -> 5th returns 503), and records
process RSS memory & CPU time delta per room.

Run from workspace root:
    python3 app/tests/eval_load_3rooms_live.py
"""

from __future__ import annotations

import asyncio
import json
from pathlib import Path
import resource
import statistics
import sys
import time
import wave
from aiohttp import web
from aiohttp.test_utils import TestClient, TestServer

APP_DIR = Path(__file__).resolve().parent.parent
if str(APP_DIR) not in sys.path:
    sys.path.insert(0, str(APP_DIR))

from calls_translator import config, server, usage  # noqa: E402

EN_WAV = APP_DIR / "demo_assets" / "demo_02_caller_en.wav"
KN_WAV = APP_DIR / "demo_assets" / "demo_01_callee_kn.wav"
REPORT_PATH = APP_DIR / "evals" / "load_test_report.json"
FRAME_BYTES = 640
SILENCE = b"\x00" * FRAME_BYTES


def _read_pcm(path: Path) -> bytes:
    with wave.open(str(path), "rb") as wf:
        return wf.readframes(wf.getnframes())


def _pct(vals: list[float], p: float) -> float:
    if not vals:
        return 0.0
    s = sorted(vals)
    idx = min(len(s) - 1, max(0, round((p / 100.0) * (len(s) - 1))))
    return round(s[idx], 1)


def _rss_mb() -> float:
    ru = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    # macOS returns bytes; Linux returns KB
    return round(ru / (1024.0 * 1024.0) if sys.platform == "darwin" else ru / 1024.0, 2)


def _cpu_s() -> float:
    r = resource.getrusage(resource.RUSAGE_SELF)
    return round(r.ru_utime + r.ru_stime, 4)


def _count_usage_by_api(path: Path, skip_lines: int) -> dict[str, int]:
    counts: dict[str, int] = {}
    if not path.is_file():
        return counts
    lines = [ln for ln in path.read_text(encoding="utf-8").splitlines() if ln.strip()]
    for ln in lines[skip_lines:]:
        try:
            api = json.loads(ln).get("api", "unknown")
            counts[api] = counts.get(api, 0) + 1
        except Exception:
            pass
    return counts


async def _play_turn(send_ws, recv_ws, pcm: bytes) -> dict:
    first_audio_at = None
    audio_bytes = 0
    caption = None
    hud = None
    errors: list[str] = []

    async def reader():
        nonlocal first_audio_at, audio_bytes, caption, hud
        async for msg in recv_ws:
            if msg.type == web.WSMsgType.BINARY:
                if first_audio_at is None:
                    first_audio_at = time.perf_counter()
                audio_bytes += len(msg.data)
            elif msg.type == web.WSMsgType.TEXT:
                d = json.loads(msg.data)
                mt = d.get("type")
                if mt == "caption":
                    caption = d
                elif mt == "latency":
                    hud = (d.get("hud") or {}).get("last")
                elif mt == "error":
                    errors.append(str(d.get("message", d)))
                    return
                if caption is not None and audio_bytes > 0:
                    return
            elif msg.type in (web.WSMsgType.CLOSE, web.WSMsgType.ERROR):
                errors.append(f"ws_close:{msg.data}")
                return

    rt = asyncio.create_task(reader())
    for off in range(0, len(pcm), FRAME_BYTES):
        seg = pcm[off : off + FRAME_BYTES]
        if len(seg) < FRAME_BYTES:
            seg += b"\x00" * (FRAME_BYTES - len(seg))
        await send_ws.send_bytes(seg)
        await asyncio.sleep(0.02)
    eos_at = time.perf_counter()
    for _ in range(75):
        if rt.done():
            break
        await send_ws.send_bytes(SILENCE)
        await asyncio.sleep(0.02)
    await asyncio.wait_for(rt, timeout=20.0)
    return {
        "clip_eos_ms": round((first_audio_at - eos_at) * 1000) if first_audio_at else -1,
        "vad_end_ms": (hud or {}).get("eos_to_first_audio_ms", -1),
        "tts_ttfa_ms": (hud or {}).get("tts_ttfa_ms", -1),
        "audio_bytes": audio_bytes,
        "tgt": (caption or {}).get("tgt_text", ""),
        "errors": errors,
    }


async def run_one_room(client: TestClient, idx: int, en_pcm: bytes, kn_pcm: bytes, start_barrier: asyncio.Event) -> dict:
    r = await client.post("/api/rooms", json={"lang_a": "en-IN", "lang_b": "kn-IN"})
    assert r.status == 201, f"room {idx} create failed: {r.status}"
    rid = (await r.json())["room_id"]
    ws_a = await client.ws_connect(f"/ws/call/{rid}/caller")
    await ws_a.receive()
    ws_b = await client.ws_connect(f"/ws/call/{rid}/callee")
    await ws_b.receive()
    await start_barrier.wait()

    # Simultaneous turn 1 (caller en->kn) + turn 2 (callee kn->en)
    t_en = await _play_turn(ws_a, ws_b, en_pcm)
    await asyncio.sleep(max(0.4, t_en["audio_bytes"] / 32000.0 + 0.5))
    t_kn = await _play_turn(ws_b, ws_a, kn_pcm)

    await ws_a.send_json({"type": "hangup"})
    await ws_b.send_json({"type": "hangup"})
    await ws_a.close()
    await ws_b.close()
    return {"room": idx, "room_id": rid, "en_to_kn": t_en, "kn_to_en": t_kn}


async def main() -> int:
    env_file = APP_DIR.parent / "spikes" / ".env"
    config.load_dotenv(env_file)
    cfg = config.Settings.from_env(env_file)
    assert cfg.sarvam_api_key, "SARVAM_API_KEY not set"

    en_pcm = _read_pcm(EN_WAV)
    kn_pcm = _read_pcm(KN_WAV)
    before_lines = sum(1 for ln in cfg.usage_path.read_text(encoding="utf-8").splitlines() if ln.strip()) if cfg.usage_path.is_file() else 0
    rss_before = _rss_mb()
    cpu_before = _cpu_s()
    t0 = time.perf_counter()

    app = server.create_app(cfg)
    async with TestClient(TestServer(app)) as client:
        barrier = asyncio.Event()
        tasks = [
            asyncio.create_task(run_one_room(client, i + 1, en_pcm, kn_pcm, barrier))
            for i in range(3)
        ]
        # Give all 6 WS legs a moment to connect simultaneously (testing WsOpenPacer!)
        await asyncio.sleep(2.4)
        # Verify room-cap behavior while 3 rooms are active (4th allowed, 5th rejected 503!)
        r4 = await client.post("/api/rooms", json={"lang_a": "en-IN", "lang_b": "kn-IN"})
        r5 = await client.post("/api/rooms", json={"lang_a": "en-IN", "lang_b": "kn-IN"})
        cap_check = {"room_4_status": r4.status, "room_5_status": r5.status}
        if r4.status == 201:
            rid4 = (await r4.json())["room_id"]
            await app[server.MANAGER_KEY].get(rid4).close()

        barrier.set()
        room_results = await asyncio.gather(*tasks)

    wall_s = round(time.perf_counter() - t0, 2)
    rss_after = _rss_mb()
    cpu_after = _cpu_s()
    api_counts = _count_usage_by_api(cfg.usage_path, before_lines)
    total_calls = sum(api_counts.values())
    all_errors = [
        err
        for rr in room_results
        for leg in (rr["en_to_kn"], rr["kn_to_en"])
        for err in leg["errors"]
    ]
    en_clip_ms = [rr["en_to_kn"]["clip_eos_ms"] for rr in room_results if rr["en_to_kn"]["clip_eos_ms"] > 0]
    kn_clip_ms = [rr["kn_to_en"]["clip_eos_ms"] for rr in room_results if rr["kn_to_en"]["clip_eos_ms"] > 0]
    en_vad_ms = [rr["en_to_kn"]["vad_end_ms"] for rr in room_results if rr["en_to_kn"]["vad_end_ms"] > 0]
    kn_vad_ms = [rr["kn_to_en"]["vad_end_ms"] for rr in room_results if rr["kn_to_en"]["vad_end_ms"] > 0]

    rpm_est = {k: round(v * (60.0 / max(wall_s, 1.0)), 1) for k, v in api_counts.items()}
    summary = {
        "rooms": 3,
        "participants": 6,
        "wall_s": wall_s,
        "live_api_calls": total_calls,
        "api_counts": api_counts,
        "est_rpm_at_peak": rpm_est,
        "limits_rpm": {"stt": 150, "tts": 150, "llm": 50, "translate": 60},
        "errors_1003_429_other": all_errors,
        "cap_check": cap_check,
        "en_to_kn_clip_p50_p95_ms": [_pct(en_clip_ms, 50), _pct(en_clip_ms, 95)],
        "kn_to_en_clip_p50_p95_ms": [_pct(kn_clip_ms, 50), _pct(kn_clip_ms, 95)],
        "en_to_kn_vad_p50_p95_ms": [_pct(en_vad_ms, 50), _pct(en_vad_ms, 95)],
        "kn_to_en_vad_p50_p95_ms": [_pct(kn_vad_ms, 50), _pct(kn_vad_ms, 95)],
        "rss_before_mb": rss_before,
        "rss_after_mb": rss_after,
        "rss_delta_mb_per_room": round((rss_after - rss_before) / 3.0, 2),
        "cpu_delta_s_total": round(cpu_after - cpu_before, 3),
        "cpu_s_per_room": round((cpu_after - cpu_before) / 3.0, 3),
        "usage": usage.summarize_usage(cfg.usage_path).format_line(),
    }
    for rr in room_results:
        print(
            f"[Room {rr['room']}] en->kn vad={rr['en_to_kn']['vad_end_ms']}ms clip={rr['en_to_kn']['clip_eos_ms']}ms | "
            f"kn->en vad={rr['kn_to_en']['vad_end_ms']}ms clip={rr['kn_to_en']['clip_eos_ms']}ms | "
            f"errs={rr['en_to_kn']['errors'] + rr['kn_to_en']['errors']}"
        )
    print("\n=== M22 LOAD TEST SUMMARY ===")
    print(json.dumps(summary, indent=2, ensure_ascii=False))
    REPORT_PATH.write_text(json.dumps({"summary": summary, "rooms": room_results}, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return 0 if (not all_errors and cap_check["room_5_status"] == 503) else 1


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
