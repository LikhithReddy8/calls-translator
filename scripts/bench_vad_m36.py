"""M36: Sweep vad_silence_ms (120 / 160 / 200 ms) on latency + elderly mid-sentence pauses.

Uses Settings overrides ONLY (never edits calls_translator/*.py).
Trims trailing silence to 0 ms on all 3 latency clips (`en`, `kn`, `hi`) so VAD lag is
compared strictly apples-to-apples, and also runs the cached elderly-pause clip
(`Grandma,` [500ms] `did you take` [800ms] `your BP tablet?`) at every setting to verify
fragmentation does not worsen.

Credit cap: 1.50 cr (hard pre-turn stop at 1.38 cr so closing STT WS stays <= 1.50 cr).

Outputs:
  - app/evals/m36_vad_sweep.json
  - app/evals/M36_VAD_SWEEP.md

Usage (from workspace root):
    set -a && . spikes/.env && set +a && python3 -u app/scripts/bench_vad_m36.py
"""

from __future__ import annotations

import asyncio
import json
from pathlib import Path
import statistics
import struct
import sys
import time
import wave
from typing import Any, Dict, List

from aiohttp import web
from aiohttp.test_utils import TestClient, TestServer

APP_DIR = Path(__file__).resolve().parent.parent
if str(APP_DIR) not in sys.path:
    sys.path.insert(0, str(APP_DIR))

from calls_translator import config, server, usage  # noqa: E402

EVALS_DIR = APP_DIR / "evals"
OUT_JSON = EVALS_DIR / "m36_vad_sweep.json"
OUT_MD = EVALS_DIR / "M36_VAD_SWEEP.md"

RATE = 16000
BPS = 2
FRAME_BYTES = 320 * BPS  # 20 ms
SILENCE_FRAME = b"\x00" * FRAME_BYTES
VAD_SETTINGS = [200, 160, 120]
RUNS_PER_DIR = 2
HARD_CAP_CREDITS = 1.38


def trim_trailing_sil(pcm: bytes, thresh_rms: float = 300.0) -> tuple[bytes, int]:
    win = 320
    last_voiced = len(pcm)
    for off in range(0, len(pcm) - win * 2 + 1, win * 2):
        seg = struct.unpack(f"<{win}h", pcm[off : off + win * 2])
        if (sum(v * v for v in seg) / win) ** 0.5 >= thresh_rms:
            last_voiced = off + win * 2
    removed_ms = round((len(pcm) - last_voiced) * 1000.0 / (RATE * BPS))
    return pcm[:last_voiced], removed_ms


def load_clips() -> tuple[Dict[str, bytes], bytes, Dict[str, int]]:
    sp = APP_DIR.parent / "spikes" / "full_duplex" / "out"
    en_raw = (sp / "en_v3.raw").read_bytes()
    kn_raw = (sp / "kn_v3.raw").read_bytes()
    with wave.open(str(APP_DIR / "caches" / "demo_v4" / "s2_dil_hears_hi_f.wav"), "rb") as wf:
        hi_raw = wf.readframes(wf.getnframes())[: int(1.72 * RATE) * BPS]

    en_trim, en_rem = trim_trailing_sil(en_raw)
    kn_trim, kn_rem = trim_trailing_sil(kn_raw)
    hi_trim, hi_rem = trim_trailing_sil(hi_raw)

    fx = APP_DIR / "caches" / "fixtures"
    p1 = (fx / "pause_1_ajji.raw").read_bytes()
    p2 = (fx / "pause_2_did_you_take.raw").read_bytes()
    p3 = (fx / "pause_3_bp_tablet.raw").read_bytes()
    pause_clip = p1 + (b"\x00" * int(RATE * BPS * 0.5)) + p2 + (b"\x00" * int(RATE * BPS * 0.8)) + p3
    return (
        {"en-IN": en_trim, "kn-IN": kn_trim, "hi-IN": hi_trim},
        pause_clip,
        {"en_removed_ms": en_rem, "kn_removed_ms": kn_rem, "hi_removed_ms": hi_rem},
    )


def pct(vals: List[float], p: float) -> float:
    if not vals:
        return 0.0
    s = sorted(vals)
    return round(s[min(len(s) - 1, int(round((p / 100.0) * (len(s) - 1))))], 1)


def med(vals: List[float]) -> float:
    return round(statistics.median(vals), 1) if vals else 0.0


async def drain(ws) -> None:
    while True:
        try:
            msg = await asyncio.wait_for(ws.receive(), timeout=0.05)
            if msg.type != web.WSMsgType.TEXT:
                break
        except asyncio.TimeoutError:
            break


async def run_latency_turn(send_ws, recv_ws, pcm: bytes, *, trailing_frames: int = 55, timeout_s: float = 10.0) -> dict:
    audio_bytes = 0
    captions = []
    hud = None
    first_audio_at = None

    async def reader():
        nonlocal audio_bytes, hud, first_audio_at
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
                elif mt == "latency":
                    hud = data["hud"]
                elif mt == "error":
                    raise RuntimeError(f"WS error: {data}")
                if captions and audio_bytes > 0 and hud is not None:
                    return

    rt = asyncio.create_task(reader())
    for i in range(0, len(pcm), FRAME_BYTES):
        chunk = pcm[i : i + FRAME_BYTES]
        if len(chunk) < FRAME_BYTES:
            chunk += b"\x00" * (FRAME_BYTES - len(chunk))
        await send_ws.send_bytes(chunk)
        await asyncio.sleep(0.02)
    clip_eos_at = time.perf_counter()
    for _ in range(trailing_frames):
        if rt.done():
            break
        await send_ws.send_bytes(SILENCE_FRAME)
        await asyncio.sleep(0.02)
    await asyncio.wait_for(rt, timeout=timeout_s)
    last = (hud or {}).get("last") or {}
    clip_ms = round((first_audio_at - clip_eos_at) * 1000.0, 1) if first_audio_at else -1.0
    vad_ms = float(last.get("eos_to_first_audio_ms", 0.0))
    return {
        "clip_eos_to_first_audio_ms": clip_ms,
        "vad_end_to_first_audio_ms": vad_ms,
        "vad_detect_lag_ms": round(max(0.0, clip_ms - vad_ms), 1),
        "stt_final_ms": float(last.get("stt_final_ms", 0.0)),
        "translate_ms": float(last.get("translate_ms", 0.0)),
        "tts_ttfa_ms": float(last.get("tts_ttfa_ms", 0.0)),
        "speculative_hit": bool(last.get("speculative_hit", False)),
        "audio_bytes": audio_bytes,
        "tgt_text": captions[0].get("tgt_text", "") if captions else "",
    }


async def run_elderly_pause(send_ws, recv_ws, pause_clip: bytes, wait_after_s: float = 1.6) -> dict:
    captions = []
    audio_bytes = 0

    async def reader():
        nonlocal audio_bytes
        async for msg in recv_ws:
            if msg.type == web.WSMsgType.BINARY:
                audio_bytes += len(msg.data)
            elif msg.type == web.WSMsgType.TEXT:
                data = json.loads(msg.data)
                if data.get("type") == "caption":
                    captions.append({"src": data.get("src_text", ""), "tgt": data.get("tgt_text", "")})

    rt = asyncio.create_task(reader())
    for i in range(0, len(pause_clip), FRAME_BYTES):
        chunk = pause_clip[i : i + FRAME_BYTES]
        if len(chunk) < FRAME_BYTES:
            chunk += b"\x00" * (FRAME_BYTES - len(chunk))
        await send_ws.send_bytes(chunk)
        await asyncio.sleep(0.02)
    end_t = time.monotonic() + wait_after_s
    while time.monotonic() < end_t:
        await send_ws.send_bytes(SILENCE_FRAME)
        await asyncio.sleep(0.02)
    await asyncio.sleep(0.5)
    rt.cancel()
    try:
        await rt
    except asyncio.CancelledError:
        pass
    return {"fragments": len(captions), "captions": captions, "audio_bytes": audio_bytes}


async def main() -> int:
    cfg_base = config.Settings.from_env()
    assert cfg_base.sarvam_api_key, "SARVAM_API_KEY not set"
    clips, pause_clip, trimmed = load_clips()
    print(f"Trimmed trailing silence: {trimmed} | pause_clip={len(pause_clip)/(RATE*BPS):.2f}s", flush=True)

    start_cr = usage.summarize_usage(cfg_base.usage_path, starting_credits=cfg_base.starting_credits).today_credits
    sweep_out: List[Dict[str, Any]] = []

    dirs = [
        ("en-IN->kn-IN", "en-IN", "kn-IN"),
        ("kn-IN->en-IN", "kn-IN", "en-IN"),
        ("hi-IN->ta-IN", "hi-IN", "ta-IN"),
    ]

    for vad_ms in VAD_SETTINGS:
        cur_cr = usage.summarize_usage(cfg_base.usage_path, starting_credits=cfg_base.starting_credits).today_credits
        if (cur_cr - start_cr) >= HARD_CAP_CREDITS:
            print(f"[STOP] Hard cap before VAD={vad_ms}ms ({cur_cr - start_cr:.3f})", flush=True)
            break
        print(f"\n=== VAD silence_duration_ms = {vad_ms} ms ===", flush=True)
        cfg = config.Settings(**{
            **cfg_base.__dict__,
            "vad_silence_ms": vad_ms,
            "max_concurrent_rooms": 10,
            "max_daily_calls": 50,
            "max_calls_per_ip_day": 50,
        })
        app = server.create_app(cfg)
        dir_data: Dict[str, Any] = {}
        elderly: Dict[str, Any] = {}
        all_lat_runs: List[dict] = []

        async with TestClient(TestServer(app)) as client:
            for label, src_lang, tgt_lang in dirs:
                cur_cr = usage.summarize_usage(cfg.usage_path, starting_credits=cfg.starting_credits).today_credits
                if (cur_cr - start_cr) >= HARD_CAP_CREDITS:
                    print(f"[STOP] Hard cap before {label} ({cur_cr - start_cr:.3f})", flush=True)
                    break
                r = await client.post("/api/rooms", json={"lang_a": src_lang, "lang_b": tgt_lang, "clone_voice": False})
                rid = (await r.json())["room_id"]
                ws_a = await client.ws_connect(f"/ws/call/{rid}/caller")
                await ws_a.receive()
                await asyncio.sleep(0.35)
                ws_b = await client.ws_connect(f"/ws/call/{rid}/callee")
                await ws_b.receive()
                await asyncio.sleep(0.30)
                await drain(ws_a)
                await drain(ws_b)

                runs: List[dict] = []
                for ri in range(RUNS_PER_DIR):
                    cur_cr = usage.summarize_usage(cfg.usage_path, starting_credits=cfg.starting_credits).today_credits
                    if (cur_cr - start_cr) >= HARD_CAP_CREDITS:
                        break
                    try:
                        res = await run_latency_turn(ws_a, ws_b, clips[src_lang])
                        runs.append(res)
                        all_lat_runs.append(res)
                        print(
                            f"  [vad={vad_ms} {label} r{ri+1}] clip={res['clip_eos_to_first_audio_ms']:.0f}ms "
                            f"lag={res['vad_detect_lag_ms']:.0f}ms vad={res['vad_end_to_first_audio_ms']:.0f}ms "
                            f"spec={res['speculative_hit']} | {res['tgt_text']!r}",
                            flush=True,
                        )
                        await asyncio.sleep(max(0.7, res["audio_bytes"] / float(RATE * BPS) + 0.45))
                        await drain(ws_a)
                        await drain(ws_b)
                    except Exception as exc:
                        print(f"  [vad={vad_ms} {label} r{ri+1}] ERR: {exc}", flush=True)
                        await drain(ws_a)
                        await drain(ws_b)

                # Run elderly-pause test on the already-open en-IN->kn-IN room (0 extra WS setup!).
                if label == "en-IN->kn-IN":
                    cur_cr = usage.summarize_usage(cfg.usage_path, starting_credits=cfg.starting_credits).today_credits
                    if (cur_cr - start_cr) < HARD_CAP_CREDITS:
                        elderly = await run_elderly_pause(ws_a, ws_b, pause_clip)
                        print(
                            f"  [vad={vad_ms} ELDERLY_PAUSE] fragments={elderly['fragments']} "
                            f"caps={[c['src'] for c in elderly['captions']]}",
                            flush=True,
                        )

                await ws_a.close()
                await ws_b.close()
                await asyncio.sleep(0.25)
                if runs:
                    dir_data[label] = {
                        "n": len(runs),
                        "clip_p50": med([x["clip_eos_to_first_audio_ms"] for x in runs]),
                        "clip_p95": pct([x["clip_eos_to_first_audio_ms"] for x in runs], 95),
                        "lag_p50": med([x["vad_detect_lag_ms"] for x in runs]),
                        "lag_p95": pct([x["vad_detect_lag_ms"] for x in runs], 95),
                        "vad_p50": med([x["vad_end_to_first_audio_ms"] for x in runs]),
                        "runs": runs,
                    }

        sweep_out.append({
            "vad_silence_ms": vad_ms,
            "overall_clip_p50": med([x["clip_eos_to_first_audio_ms"] for x in all_lat_runs]),
            "overall_clip_p95": pct([x["clip_eos_to_first_audio_ms"] for x in all_lat_runs], 95),
            "overall_lag_p50": med([x["vad_detect_lag_ms"] for x in all_lat_runs]),
            "overall_lag_p95": pct([x["vad_detect_lag_ms"] for x in all_lat_runs], 95),
            "directions": dir_data,
            "elderly_pause": elderly,
        })

    end_usage = usage.summarize_usage(cfg_base.usage_path, starting_credits=cfg_base.starting_credits)
    credits_delta = round(end_usage.today_credits - start_cr, 4)

    # Decide recommendation strictly: recommend lower setting ONLY if fragments do NOT increase vs 200 ms.
    base_frags = next((s["elderly_pause"].get("fragments", 99) for s in sweep_out if s["vad_silence_ms"] == 200), 99)
    eligible = [s for s in sweep_out if s["elderly_pause"].get("fragments", 99) <= base_frags]
    best = min(eligible, key=lambda s: s["overall_clip_p50"]) if eligible else sweep_out[0]
    rec_ms = best["vad_silence_ms"]

    payload = {
        "trimmed_trailing_sil_ms": trimmed,
        "runs_per_dir": RUNS_PER_DIR,
        "credits_delta": credits_delta,
        "usage_line": end_usage.format_line(),
        "recommended_vad_silence_ms": rec_ms,
        "sweep": sweep_out,
    }
    OUT_JSON.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    # Write Markdown report.
    md = [
        "# M36 — `vad_silence_ms` Sweep (120 / 160 / 200 ms) + Elderly Pause Check",
        "",
        f"- **Credits spent:** `{credits_delta:.4f}` cr (hard cap `1.50` cr; `calls_translator/*.py` untouched).",
        f"- **Apples-to-apples trim:** Stripped built-in trailing silence before measurement (`en_v3`: `-{trimmed['en_removed_ms']} ms`, `kn_v3`: `-{trimmed['kn_removed_ms']} ms`, `hi_slice`: `-{trimmed['hi_removed_ms']} ms`).",
        f"- **Turns:** `{RUNS_PER_DIR}` real-audio turns per direction (`en→kn`, `kn→en`, `hi→ta`) + 1 elderly-pause clip (`Grandma,` `[500 ms]` `did you take` `[800 ms]` `your BP tablet?`) per setting.",
        "",
        "## Why M35 Showed `~120 ms` Extra VAD Lag on `hi`/`ta` (0-API Proof)",
        "",
        "It was **100% clip trailing silence**, NOT a slower Hindi/Tamil STT model:",
        "- `en_v3.raw` had **`149 ms`** of built-in trailing silence (`294 + 149 ≈ 443 ms` true post-speech lag).",
        "- `kn_v3.raw` had **`132 ms`** of built-in trailing silence (`291 + 132 ≈ 423 ms` true post-speech lag).",
        "- `hi_slice` (`0..1.72 s`) and `ta_slice` (`1.58..2.84 s`) had **`0 ms`** trailing silence (`407 ms` and `404 ms` true post-speech lag).",
        "- All 4 languages share the same **`~405–440 ms`** true post-speech endpointing latency at `silence_duration_ms=200`.",
        "",
        "## Sweep Results (p50 / p95 ms)",
        "",
        "| `vad_silence_ms` | Overall `clip_EOS→Audio` | Overall VAD lag | `en→kn` clip | `kn→en` clip | `hi→ta` clip | Elderly fragments | Elderly captions |",
        "| :---: | :---: | :---: | :---: | :---: | :---: | :---: | :--- |",
    ]
    for s in sweep_out:
        d = s["directions"]
        def _fmt(k):
            return f"{d[k]['clip_p50']} / {d[k]['clip_p95']}" if k in d else "—"
        ep = s["elderly_pause"]
        caps = " | ".join(f"`{c['src']}`" for c in ep.get("captions", []))
        md.append(
            f"| **`{s['vad_silence_ms']} ms`** | **{s['overall_clip_p50']} / {s['overall_clip_p95']}** | "
            f"{s['overall_lag_p50']} / {s['overall_lag_p95']} | {_fmt('en-IN->kn-IN')} | {_fmt('kn-IN->en-IN')} | "
            f"{_fmt('hi-IN->ta-IN')} | **{ep.get('fragments', '—')}** | {caps} |"
        )
    md.extend([
        "",
        "## Recommendation",
        "",
        f"- **Recommended `VAD_SILENCE_MS`: `{rec_ms} ms`** (lowest overall `clip_EOS→Audio` p50 without increasing elderly-pause fragments vs `200 ms` baseline of `{base_frags}` fragments).",
        "- Note: `VAD_SILENCE_MS` is passed to `saaras:v4` via `&silence_duration_ms={self.vad_silence_ms}` (`sarvam_client.py:1163`).",
        "",
    ])
    OUT_MD.write_text("\n".join(md), encoding="utf-8")

    print(f"\n=== M36 SUMMARY (recommended={rec_ms}ms, credits={credits_delta:.4f}) ===")
    print(f"[USAGE] {end_usage.format_line()}")
    return 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
