"""M35: End-to-end live latency audit across 5 directions x 5 runs (real audio, real CallRoom).

Measures BOTH user-perceived clip_EOS -> first translated audio AND every internal stage
reported by CallRoom (`TurnMetric`):
  - vad_detect_lag_ms   = clip_eos_to_first_audio_ms - vad_end_to_first_audio_ms
  - stt_final_ms        = vad_end -> transcript.final
  - translate_ms        = translate start -> first clause emitted (0 on direct X->en)
  - tts_ttfa_ms         = TTS send -> first PCM16 byte
  - residual_ms         = vad_end_to_first_audio_ms - (stt_final_ms + translate_ms + tts_ttfa_ms)
  - clip_eos_to_audio   = real end of speech -> first PCM16 audio byte at listener WS

Uses ultra-short real cached clips (0 source TTS spend) + 1 warmed WS session per direction
so 25 real turns fit comfortably inside the 1.50 cr hard cap (hard stop at 1.45 cr).

Does NOT modify calls_translator/*.py.

Outputs:
  - app/evals/m35_latency.json
  - app/evals/M35_LATENCY.md

Usage (from workspace root):
    set -a && . spikes/.env && set +a && python3 -u app/scripts/bench_latency_m35.py
"""

from __future__ import annotations

import asyncio
import json
from pathlib import Path
import statistics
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
OUT_JSON = EVALS_DIR / "m35_latency.json"
OUT_MD = EVALS_DIR / "M35_LATENCY.md"

RATE = 16000
BPS = 2
FRAME_BYTES = 320 * BPS  # 20 ms
SILENCE_FRAME = b"\x00" * FRAME_BYTES
RUNS_PER_DIR = 5
HARD_CAP_CREDITS = 1.45


def read_wav_slice(path: Path, start_s: float = 0.0, end_s: float | None = None) -> bytes:
    with wave.open(str(path), "rb") as wf:
        pcm = wf.readframes(wf.getnframes())
    s0 = int(start_s * RATE) * BPS
    s1 = int(end_s * RATE) * BPS if end_s is not None else len(pcm)
    return pcm[s0:s1]


def load_clips() -> Dict[str, bytes]:
    spike_dir = APP_DIR.parent / "spikes" / "full_duplex" / "out"
    return {
        "en-IN": (spike_dir / "en_v3.raw").read_bytes(),  # 1.17 s real English
        "kn-IN": (spike_dir / "kn_v3.raw").read_bytes(),  # 1.51 s real Kannada
        # "बहू, आपने खा लिया?" (1.72 s single sentence)
        "hi-IN": read_wav_slice(APP_DIR / "caches" / "demo_v4" / "s2_dil_hears_hi_f.wav", 0.0, 1.72),
        # "நீங்க சாப்பிட்டீங்களா?" (1.26 s single crisp sentence, avoids 420 ms internal pause)
        "ta-IN": read_wav_slice(APP_DIR / "caches" / "demo_v4" / "s2_mil_ta_f.wav", 1.58, 2.84),
    }


def pct(vals: List[float], p: float) -> float:
    if not vals:
        return 0.0
    s = sorted(vals)
    idx = min(len(s) - 1, int(round((p / 100.0) * (len(s) - 1))))
    return round(s[idx], 1)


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


async def run_turn(send_ws, recv_ws, pcm: bytes, *, trailing_frames: int = 55, timeout_s: float = 10.0) -> dict:
    audio_bytes = 0
    captions = []
    hud = None
    first_audio_at = None
    clip_eos_at = None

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

    read_task = asyncio.create_task(reader())

    # Send 20 ms frames in real time (identical to browser PWA)
    for i in range(0, len(pcm), FRAME_BYTES):
        chunk = pcm[i : i + FRAME_BYTES]
        if len(chunk) < FRAME_BYTES:
            chunk += b"\x00" * (FRAME_BYTES - len(chunk))
        await send_ws.send_bytes(chunk)
        await asyncio.sleep(0.02)

    clip_eos_at = time.perf_counter()

    for _ in range(trailing_frames):
        if read_task.done():
            break
        await send_ws.send_bytes(SILENCE_FRAME)
        await asyncio.sleep(0.02)

    await asyncio.wait_for(read_task, timeout=timeout_s)
    last = (hud or {}).get("last") or {}
    clip_eos_ms = round((first_audio_at - clip_eos_at) * 1000.0, 1) if (first_audio_at and clip_eos_at) else -1.0
    vad_ms = float(last.get("eos_to_first_audio_ms", 0.0))
    stt_ms = float(last.get("stt_final_ms", 0.0))
    tr_ms = float(last.get("translate_ms", 0.0))
    tts_ms = float(last.get("tts_ttfa_ms", 0.0))
    return {
        "clip_eos_to_first_audio_ms": clip_eos_ms,
        "vad_end_to_first_audio_ms": vad_ms,
        "vad_detect_lag_ms": round(max(0.0, clip_eos_ms - vad_ms), 1),
        "stt_final_ms": stt_ms,
        "translate_ms": tr_ms,
        "tts_ttfa_ms": tts_ms,
        "residual_ms": round(vad_ms - (stt_ms + tr_ms + tts_ms), 1),
        "speculative_hit": bool(last.get("speculative_hit", False)),
        "direction_mode": last.get("direction", ""),
        "audio_bytes": audio_bytes,
        "tgt_text": captions[0].get("tgt_text", "") if captions else "",
        "src_text": captions[0].get("src_text", "") if captions else "",
    }


def write_report(data: Dict[str, Any], out_md: Path) -> None:
    lines = [
        "# M35 — End-to-End Live Latency Audit (Current Code, Real Audio)",
        "",
        f"- **Runs:** `{RUNS_PER_DIR}` real-time turns per direction inside 1 warmed `CallRoom` WebSocket session per direction.",
        f"- **Credits spent:** `{data['credits_delta']:.4f}` cr (hard cap `1.50` cr).",
        "- **Config:** `vad_silence_ms=200`, `echo_hangover_ms=250`, `enable_speculative=True`, `enable_clause_tts=True`.",
        "- **No `calls_translator/*.py` edits made.**",
        "",
        "## Per-Stage Latency Table (p50 / p95 ms)",
        "",
        "| Direction | Path | `clip_EOS→Audio` | `vad_end→Audio` | VAD lag (`clip−vad`) | STT final | Translate 1st clause | TTS TTFA | Residual | Spec hits |",
        "| :--- | :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |",
    ]
    for d in data["directions"]:
        s = d["summary"]
        lines.append(
            f"| `{d['label']}` | {d['path']} | **{s['clip_eos_p50']} / {s['clip_eos_p95']}** | "
            f"{s['vad_p50']} / {s['vad_p95']} | {s['vad_lag_p50']} / {s['vad_lag_p95']} | "
            f"{s['stt_p50']} / {s['stt_p95']} | {s['tr_p50']} / {s['tr_p95']} | "
            f"{s['tts_p50']} / {s['tts_p95']} | {s['res_p50']} / {s['res_p95']} | {s['spec_hits']}/{s['n']} |"
        )
    ov = data["overall"]
    lines.append(
        f"| **ALL ({ov['n']} turns)** | mixed | **{ov['clip_eos_p50']} / {ov['clip_eos_p95']}** | "
        f"{ov['vad_p50']} / {ov['vad_p95']} | {ov['vad_lag_p50']} / {ov['vad_lag_p95']} | "
        f"{ov['stt_p50']} / {ov['stt_p95']} | {ov['tr_p50']} / {ov['tr_p95']} | "
        f"{ov['tts_p50']} / {ov['tts_p95']} | {ov['res_p50']} / {ov['res_p95']} | {ov['spec_hits']}/{ov['n']} |"
    )

    lines.extend([
        "",
        "## Single Biggest Stage to Attack",
        "",
        data["biggest_stage_note"],
        "",
        "## Top 3 Ranked Optimization Ideas (Not Implemented Yet)",
        "",
        data["ideas_md"],
        "",
    ])
    out_md.write_text("\n".join(lines), encoding="utf-8")


async def main() -> int:
    cfg_base = config.Settings.from_env()
    assert cfg_base.sarvam_api_key, "SARVAM_API_KEY not set"
    cfg = config.Settings(**{**cfg_base.__dict__, "max_concurrent_rooms": 10, "max_daily_calls": 50, "max_calls_per_ip_day": 50})
    clips = load_clips()
    print("Clip durations:", {k: round(len(v) / (RATE * BPS), 2) for k, v in clips.items()}, flush=True)

    directions = [
        ("en-IN->kn-IN", "en-IN", "kn-IN", "105b stream"),
        ("kn-IN->en-IN", "kn-IN", "en-IN", "direct STT"),
        ("hi-IN->ta-IN", "hi-IN", "ta-IN", "gemma4 /v2"),
        ("ta-IN->hi-IN", "ta-IN", "hi-IN", "gemma4 /v2"),
        ("en-IN->hi-IN", "en-IN", "hi-IN", "105b stream"),
    ]

    start_cr = usage.summarize_usage(cfg.usage_path, starting_credits=cfg.starting_credits).today_credits
    app = server.create_app(cfg)
    dir_results: List[Dict[str, Any]] = []
    all_runs: List[dict] = []

    async with TestClient(TestServer(app)) as client:
        for label, src_lang, tgt_lang, path_note in directions:
            cur_cr = usage.summarize_usage(cfg.usage_path, starting_credits=cfg.starting_credits).today_credits
            if (cur_cr - start_cr) >= HARD_CAP_CREDITS:
                print(f"[STOP] Hard cap reached before {label} ({cur_cr - start_cr:.3f} >= {HARD_CAP_CREDITS})", flush=True)
                break
            r = await client.post("/api/rooms", json={"lang_a": src_lang, "lang_b": tgt_lang, "clone_voice": False})
            assert r.status == 201, await r.text()
            room = await r.json()
            rid = room["room_id"]

            ws_a = await client.ws_connect(f"/ws/call/{rid}/caller")
            json.loads((await ws_a.receive()).data)
            await asyncio.sleep(0.35)
            ws_b = await client.ws_connect(f"/ws/call/{rid}/callee")
            json.loads((await ws_b.receive()).data)
            await asyncio.sleep(0.35)
            await drain(ws_a)
            await drain(ws_b)

            pcm = clips[src_lang]
            runs: List[dict] = []
            for ri in range(RUNS_PER_DIR):
                cur_cr = usage.summarize_usage(cfg.usage_path, starting_credits=cfg.starting_credits).today_credits
                if (cur_cr - start_cr) >= HARD_CAP_CREDITS:
                    print(f"[STOP] Hard cap reached at {label} r{ri+1} ({cur_cr - start_cr:.3f} >= {HARD_CAP_CREDITS})", flush=True)
                    break
                try:
                    res = await run_turn(ws_a, ws_b, pcm)
                    res["run"] = ri + 1
                    res["direction"] = label
                    runs.append(res)
                    all_runs.append(res)
                    print(
                        f"  [{label} r{ri+1}] clip={res['clip_eos_to_first_audio_ms']:.0f}ms "
                        f"vad={res['vad_end_to_first_audio_ms']:.0f}ms "
                        f"(lag={res['vad_detect_lag_ms']:.0f} stt={res['stt_final_ms']:.0f} "
                        f"tr={res['translate_ms']:.0f} tts={res['tts_ttfa_ms']:.0f} "
                        f"res={res['residual_ms']:.0f} spec={res['speculative_hit']}) "
                        f"| {res['tgt_text']!r}",
                        flush=True,
                    )
                    # Wait for peer playback + gate to clear cleanly before next turn on same WS
                    play_s = res["audio_bytes"] / float(RATE * BPS)
                    await asyncio.sleep(max(0.8, play_s + 0.55))
                    await drain(ws_a)
                    await drain(ws_b)
                except Exception as exc:
                    print(f"  [{label} r{ri+1}] ERROR: {exc}", flush=True)
                    await drain(ws_a)
                    await drain(ws_b)
                    await asyncio.sleep(1.0)

            await ws_a.close()
            await ws_b.close()
            await asyncio.sleep(0.3)

            if runs:
                dir_results.append({
                    "label": label,
                    "path": path_note,
                    "summary": {
                        "n": len(runs),
                        "clip_eos_p50": med([x["clip_eos_to_first_audio_ms"] for x in runs]),
                        "clip_eos_p95": pct([x["clip_eos_to_first_audio_ms"] for x in runs], 95),
                        "vad_p50": med([x["vad_end_to_first_audio_ms"] for x in runs]),
                        "vad_p95": pct([x["vad_end_to_first_audio_ms"] for x in runs], 95),
                        "vad_lag_p50": med([x["vad_detect_lag_ms"] for x in runs]),
                        "vad_lag_p95": pct([x["vad_detect_lag_ms"] for x in runs], 95),
                        "stt_p50": med([x["stt_final_ms"] for x in runs]),
                        "stt_p95": pct([x["stt_final_ms"] for x in runs], 95),
                        "tr_p50": med([x["translate_ms"] for x in runs]),
                        "tr_p95": pct([x["translate_ms"] for x in runs], 95),
                        "tts_p50": med([x["tts_ttfa_ms"] for x in runs]),
                        "tts_p95": pct([x["tts_ttfa_ms"] for x in runs], 95),
                        "res_p50": med([x["residual_ms"] for x in runs]),
                        "res_p95": pct([x["residual_ms"] for x in runs], 95),
                        "spec_hits": sum(1 for x in runs if x["speculative_hit"]),
                    },
                    "runs": runs,
                })

    end_usage = usage.summarize_usage(cfg.usage_path, starting_credits=cfg.starting_credits)
    credits_delta = round(end_usage.today_credits - start_cr, 4)

    ov = {
        "n": len(all_runs),
        "clip_eos_p50": med([x["clip_eos_to_first_audio_ms"] for x in all_runs]),
        "clip_eos_p95": pct([x["clip_eos_to_first_audio_ms"] for x in all_runs], 95),
        "vad_p50": med([x["vad_end_to_first_audio_ms"] for x in all_runs]),
        "vad_p95": pct([x["vad_end_to_first_audio_ms"] for x in all_runs], 95),
        "vad_lag_p50": med([x["vad_detect_lag_ms"] for x in all_runs]),
        "vad_lag_p95": pct([x["vad_detect_lag_ms"] for x in all_runs], 95),
        "stt_p50": med([x["stt_final_ms"] for x in all_runs]),
        "stt_p95": pct([x["stt_final_ms"] for x in all_runs], 95),
        "tr_p50": med([x["translate_ms"] for x in all_runs]),
        "tr_p95": pct([x["translate_ms"] for x in all_runs], 95),
        "tts_p50": med([x["tts_ttfa_ms"] for x in all_runs]),
        "tts_p95": pct([x["tts_ttfa_ms"] for x in all_runs], 95),
        "res_p50": med([x["residual_ms"] for x in all_runs]),
        "res_p95": pct([x["residual_ms"] for x in all_runs], 95),
        "spec_hits": sum(1 for x in all_runs if x["speculative_hit"]),
    }

    stage_p50s = {
        "VAD endpointing lag (clip_EOS -> vad_end)": ov["vad_lag_p50"],
        "Translate 1st clause (LLM)": ov["tr_p50"],
        "TTS TTFA (first PCM16 byte)": ov["tts_p50"],
        "STT finalization (vad_end -> transcript.final)": ov["stt_p50"],
        "Residual (network / ensure_tts / hold / event loop)": ov["res_p50"],
    }
    biggest_name, biggest_ms = max(stage_p50s.items(), key=lambda kv: kv[1])
    biggest_note = (
        f"**`{biggest_name}`** — p50 **`{biggest_ms} ms`** out of **`{ov['clip_eos_p50']} ms`** total "
        f"`clip_EOS -> first_audio` (**`{round(100.0 * biggest_ms / max(1.0, ov['clip_eos_p50']))}%`** of perceived turn delay). "
        f"Non-direct LLM translate paths (`en->kn`, `hi->ta`, `ta->hi`, `en->hi`) also pay **`{ov['tr_p50']} ms`** p50 on translation."
    )

    ideas_md = (
        "1. **Overlap STT endpointing & speculative translate (estimated `−180 to −300 ms` on translated turns):** "
        "`spec_hits` above shows how often `SpeculativeTracker` (`room.py:542-557`) actually fires before `transcript.final`. "
        "Lower `speculative_min_stable` from `2` to `1` for short clauses (>=3 words) and start streaming translated clauses as soon as a partial stabilizes during the trailing silence window (`vad_detect_lag`), instead of waiting for `transcript.final`.\n"
        "2. **Trim `vad_silence_ms` / adaptive endpointing (estimated `−60 to −120 ms` across ALL turns, incl. `kn->en`):** "
        "Current default `VAD_SILENCE_MS=200` (`config.py:86`) plus server-side STT flush creates the `clip_EOS -> vad_end` gap measured above. "
        "Drop `vad_silence_ms` to `140–160 ms` for snappy turns (keeping `is_likely_incomplete` hold guard in `room.py:617` so mid-sentence pauses don't clip).\n"
        "3. **Pre-warm TTS & avoid cold `ensure_tts()` / HTTP round-trips on turn 1 (estimated `−150 to −400 ms` on first turn, `−20 to −60 ms` steady-state):** "
        "In `room.py:396`, `await self.ensure_tts(tgt_lang, role)` runs on the critical path AFTER STT final. Opening TTS + calling `llm_translator.warm_route(src_lang, tgt_lang)` (`sarvam_client.py:349`) concurrently when the call leg connects removes cold TLS/WS handshake overhead from Turn 1 and removes residual jitter."
    )

    payload = {
        "runs_per_dir": RUNS_PER_DIR,
        "credits_delta": credits_delta,
        "usage_line": end_usage.format_line(),
        "overall": ov,
        "directions": dir_results,
        "biggest_stage_note": biggest_note,
        "ideas_md": ideas_md,
    }
    OUT_JSON.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    write_report(payload, OUT_MD)
    print(f"\n=== OVERALL ({ov['n']} turns) ===")
    print(json.dumps(ov, indent=2))
    print(f"Credits delta: {credits_delta:.4f} (cap 1.50)")
    print("[USAGE]", end_usage.format_line())
    return 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
