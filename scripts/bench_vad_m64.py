"""M64: Settle vad_silence_ms (200 / 160 / 120 ms) across 6 clips (en/kn/hi/ta + pause).

Reuses M36 helpers (`trim_trailing_sil`, `run_latency_turn` pattern) via Settings
overrides ONLY (never edits calls_translator/*.py). Hard cap: 6.0 cr (stop at 5.50 cr).

Outputs:
  - app/evals/m64_vad.json
  - app/evals/M64_VAD.md
"""

from __future__ import annotations

import asyncio
import json
from pathlib import Path
import sys
import time
import wave
from typing import Any, Dict, List

from aiohttp.test_utils import TestClient, TestServer

APP_DIR = Path(__file__).resolve().parent.parent
if str(APP_DIR) not in sys.path:
    sys.path.insert(0, str(APP_DIR))

from calls_translator import config, server, usage  # noqa: E402
from scripts.bench_vad_m36 import (  # noqa: E402
    BPS,
    FRAME_BYTES,
    RATE,
    SILENCE_FRAME,
    drain,
    med,
    pct,
    trim_trailing_sil,
)

EVALS_DIR = APP_DIR / "evals"
OUT_JSON = EVALS_DIR / "m64_vad.json"
OUT_MD = EVALS_DIR / "M64_VAD.md"

VAD_SETTINGS = [200, 160, 120]
HARD_CAP_CREDITS = 5.50


def _read_wav_trimmed(path: Path) -> bytes:
    with wave.open(str(path), "rb") as wf:
        pcm = wf.readframes(wf.getnframes())
    trimmed, _ = trim_trailing_sil(pcm)
    return trimmed


def load_clips() -> List[Dict[str, Any]]:
    fx = APP_DIR / "caches" / "fixtures"
    p1 = (fx / "pause_1_ajji.raw").read_bytes()
    p2 = (fx / "pause_2_did_you_take.raw").read_bytes()
    p3 = (fx / "pause_3_bp_tablet.raw").read_bytes()
    pause_clip = p1 + (b"\x00" * int(RATE * BPS * 0.5)) + p2 + (b"\x00" * int(RATE * BPS * 0.8)) + p3
    pause_clip, _ = trim_trailing_sil(pause_clip)

    return [
        {"id": "en_dolo", "src_lang": "en-IN", "tgt_lang": "kn-IN", "pcm": _read_wav_trimmed(APP_DIR / "demo_assets" / "demo_02_caller_en.wav"), "is_pause": False},
        {"id": "en_metformin", "src_lang": "en-IN", "tgt_lang": "kn-IN", "pcm": _read_wav_trimmed(APP_DIR / "demo_assets" / "demo_03_caller_en.wav"), "is_pause": False},
        {"id": "kn_eat", "src_lang": "kn-IN", "tgt_lang": "en-IN", "pcm": _read_wav_trimmed(APP_DIR / "demo_assets" / "demo_01_callee_kn.wav"), "is_pause": False},
        {"id": "hi_med", "src_lang": "hi-IN", "tgt_lang": "ta-IN", "pcm": _read_wav_trimmed(APP_DIR / "caches" / "noise_eval" / "hi_med.wav"), "is_pause": False},
        {"id": "ta_med", "src_lang": "ta-IN", "tgt_lang": "hi-IN", "pcm": _read_wav_trimmed(APP_DIR / "caches" / "noise_eval" / "ta_med.wav"), "is_pause": False},
        {"id": "en_pause_elder", "src_lang": "en-IN", "tgt_lang": "kn-IN", "pcm": pause_clip, "is_pause": True},
    ]


async def run_turn_and_check_splits(send_ws, recv_ws, pcm: bytes, *, trailing_frames: int = 60, extra_wait_s: float = 0.8, timeout_s: float = 12.0) -> dict:
    audio_bytes = 0
    captions: List[dict] = []
    hud = None
    first_audio_at = None

    async def reader():
        nonlocal audio_bytes, hud, first_audio_at
        got_first = False
        first_done_at = None
        while True:
            wait = 0.15 if not got_first else max(0.05, extra_wait_s - (time.perf_counter() - (first_done_at or time.perf_counter())))
            if got_first and (time.perf_counter() - (first_done_at or 0.0)) >= extra_wait_s:
                return
            try:
                msg = await asyncio.wait_for(recv_ws.receive(), timeout=wait)
            except asyncio.TimeoutError:
                if got_first:
                    return
                continue
            if msg.type == 2:  # BINARY
                if first_audio_at is None:
                    first_audio_at = time.perf_counter()
                audio_bytes += len(msg.data)
            elif msg.type == 1:  # TEXT
                data = json.loads(msg.data)
                mt = data.get("type")
                if mt == "caption":
                    captions.append(data)
                elif mt == "latency":
                    hud = data["hud"]
                elif mt == "error":
                    raise RuntimeError(f"WS error: {data}")
                if captions and audio_bytes > 0 and hud is not None and not got_first:
                    got_first = True
                    first_done_at = time.perf_counter()

    rt = asyncio.create_task(reader())
    for i in range(0, len(pcm), FRAME_BYTES):
        chunk = pcm[i : i + FRAME_BYTES]
        if len(chunk) < FRAME_BYTES:
            chunk += b"\x00" * (FRAME_BYTES - len(chunk))
        await send_ws.send_bytes(chunk)
        await asyncio.sleep(0.02)
    clip_eos_at = time.perf_counter()
    for _ in range(trailing_frames):
        if first_audio_at is not None and len(captions) > 0:
            break
        await send_ws.send_bytes(SILENCE_FRAME)
        await asyncio.sleep(0.02)
    await asyncio.wait_for(rt, timeout=timeout_s)
    last = (hud or {}).get("last") or {}
    clip_ms = round((first_audio_at - clip_eos_at) * 1000.0, 1) if first_audio_at else -1.0
    vad_ms = float(last.get("eos_to_first_audio_ms", 0.0))
    return {
        "clip_eos_ms": clip_ms,
        "vad_end_ms": round(vad_ms, 1),
        "n_turns": len(captions),
        "src_texts": [c.get("src_text", "") for c in captions],
        "tgt_texts": [c.get("tgt_text", "") for c in captions],
        "audio_bytes": audio_bytes,
    }


async def run_for_vad(base_cfg: config.Settings, vad_ms: int, clips: List[Dict[str, Any]], start_cr: float) -> dict:
    cfg = config.Settings(**{**base_cfg.__dict__, "vad_silence_ms": vad_ms})
    app = server.create_app(cfg)
    rows: List[dict] = []
    async with TestClient(TestServer(app)) as client:
        for c in clips:
            cur_cr = usage.summarize_usage(cfg.usage_path, starting_credits=cfg.starting_credits).today_credits
            if (cur_cr - start_cr) >= HARD_CAP_CREDITS:
                print(f"[STOP] Credit cap reached ({cur_cr - start_cr:.3f} >= {HARD_CAP_CREDITS})", flush=True)
                break
            r = await client.post("/api/rooms", json={"lang_a": c["src_lang"], "lang_b": c["tgt_lang"]})
            room_id = (await r.json())["room_id"]
            async with client.ws_connect(f"/ws/call/{room_id}/caller") as ws_a, \
                       client.ws_connect(f"/ws/call/{room_id}/callee") as ws_b:
                await drain(ws_a)
                await drain(ws_b)
                res = await run_turn_and_check_splits(
                    ws_a, ws_b, c["pcm"],
                    extra_wait_s=1.4 if c["is_pause"] else 0.7,
                )
                row = {"id": c["id"], "dir": f"{c['src_lang']}->{c['tgt_lang']}", "is_pause": c["is_pause"], **res}
                rows.append(row)
                print(
                    f"  [vad={vad_ms}] {c['id']:15s} clip={row['clip_eos_ms']:6.1f}ms "
                    f"vad={row['vad_end_ms']:5.1f}ms turns={row['n_turns']} | {row['tgt_texts']}",
                    flush=True,
                )
    clip_vals = [r["clip_eos_ms"] for r in rows if r["clip_eos_ms"] > 0]
    cutoffs = sum(max(0, r["n_turns"] - 1) for r in rows)
    return {
        "vad_silence_ms": vad_ms,
        "n_clips": len(rows),
        "clip_p50_ms": med(clip_vals),
        "clip_p95_ms": pct(clip_vals, 95),
        "extra_cutoffs": cutoffs,
        "rows": rows,
    }


async def main() -> int:
    cfg = config.Settings.from_env()
    assert cfg.sarvam_api_key, "SARVAM_API_KEY not set"
    start_cr = usage.summarize_usage(cfg.usage_path, starting_credits=cfg.starting_credits).today_credits
    clips = load_clips()

    results = []
    for vad_ms in VAD_SETTINGS:
        print(f"\n=== VAD {vad_ms} ms ({len(clips)} clips) ===", flush=True)
        results.append(await run_for_vad(cfg, vad_ms, clips, start_cr))

    end_usage = usage.summarize_usage(cfg.usage_path, starting_credits=cfg.starting_credits)
    delta = round(end_usage.today_credits - start_cr, 4)

    base_200 = next(r for r in results if r["vad_silence_ms"] == 200)
    eligible = [r for r in results if r["extra_cutoffs"] <= base_200["extra_cutoffs"]]
    rec = min(eligible, key=lambda r: r["clip_p50_ms"]) if eligible else base_200

    OUT_JSON.write_text(json.dumps({"credits_delta": delta, "recommended_vad_ms": rec["vad_silence_ms"], "results": results, "usage_line": end_usage.format_line()}, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    md = [
        "# M64 — VAD End-of-Speech Sweep (`200 / 160 / 120 ms`)",
        "",
        "- **Clips:** `6` cached clips across `en`, `kn`, `hi`, `ta` (incl. `en_pause_elder` with `500 ms` + `800 ms` mid-sentence pauses), trailing silence trimmed.",
        f"- **Credits spent:** `{delta:.4f}` cr (cap `6.00` cr).",
        f"- **Recommendation:** **`{rec['vad_silence_ms']} ms`** (fastest setting with `0` extra cut-offs vs `200 ms`; code default NOT changed yet).",
        "",
        "| `vad_silence_ms` | Clips | `clip_EOS→1stAudio` p50 | `clip_EOS→1stAudio` p95 | False Cut-offs (extra turns) |",
        "|---:|---:|---:|---:|---:|",
    ]
    for r in results:
        md.append(f"| **{r['vad_silence_ms']} ms** | {r['n_clips']} | **{r['clip_p50_ms']} ms** | {r['clip_p95_ms']} ms | **{r['extra_cutoffs']}** |")
    md.extend(["", "## Per-Clip Details", ""])
    for r in results:
        md.append(f"### `vad_silence_ms = {r['vad_silence_ms']} ms`")
        for row in r["rows"]:
            md.append(f"- `{row['id']}` (`{row['dir']}`): `clip={row['clip_eos_ms']} ms`, `turns={row['n_turns']}` → `{row['tgt_texts']}`")
        md.append("")
    OUT_MD.write_text("\n".join(md), encoding="utf-8")
    print(f"\nSaved -> {OUT_JSON} & {OUT_MD}")
    print(f"Recommended: {rec['vad_silence_ms']} ms | Credits: {delta:.4f}")
    print("[USAGE]", end_usage.format_line())
    return 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
