"""M68: Measure own-voice CloneTTSStream vs standard bulbul:v4-flash first-audio ms.

Uses committed demo_assets WAVs as the ~6 s reference voice sample, runs 5 short
sentences across kn-IN / hi-IN / ta-IN through both CloneTTSStream and warm
PersistentTTSStream (bulbul:v4-flash), and saves app/evals/m68_clone_ttfa.json.

Credit cap: 1.50 cr (hard pre-turn stop at 1.40 cr). Never prints keys.
"""

from __future__ import annotations

import asyncio
import io
import json
from pathlib import Path
import statistics
import sys
import wave
from typing import Any, Dict, List

APP_DIR = Path(__file__).resolve().parent.parent
if str(APP_DIR) not in sys.path:
    sys.path.insert(0, str(APP_DIR))

from calls_translator import config, usage  # noqa: E402
from calls_translator.languages import voice_for  # noqa: E402
from calls_translator.sarvam_client import CloneTTSStream, PersistentTTSStream  # noqa: E402

EVALS_DIR = APP_DIR / "evals"
OUT_JSON = EVALS_DIR / "m68_clone_ttfa.json"
HARD_CAP_CREDITS = 1.40

ITEMS = [
    ("kn_1", "kn-IN", "ಊಟ ಆದ್ಮೇಲೆ Dolo 650 ತಗೊಂಡ್ರಾ?"),
    ("kn_2", "kn-IN", "ಅಜ್ಜಿ, ನೀವು ಬಿಪಿ ಮಾತ್ರೆ ತಗೊಂಡ್ರಾ?"),
    ("hi_1", "hi-IN", "क्या आपने खाना खा लिया?"),
    ("hi_2", "hi-IN", "रात को एक गोली डोलो 650 ले लेना।"),
    ("ta_1", "ta-IN", "அத்தை, நீங்க சாப்பிட்டீங்களா?"),
]


def load_ref_wav() -> bytes:
    """Build a ~6 s 16 kHz mono WAV reference sample from committed demo_assets."""
    pcm_parts: List[bytes] = []
    for name in ("demo_02_caller_en.wav", "demo_03_caller_en.wav"):
        with wave.open(str(APP_DIR / "demo_assets" / name), "rb") as wf:
            pcm_parts.append(wf.readframes(wf.getnframes()))
    pcm = b"".join(pcm_parts)[: 16000 * 2 * 6]
    buf = io.BytesIO()
    with wave.open(buf, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(16000)
        wf.writeframes(pcm)
    return buf.getvalue()


def pct(vals: List[float], p: float) -> float:
    if not vals:
        return 0.0
    s = sorted(vals)
    return round(s[min(len(s) - 1, int(round((p / 100.0) * (len(s) - 1))))], 1)


def med(vals: List[float]) -> float:
    return round(statistics.median(vals), 1) if vals else 0.0


async def bench_arm(cfg: config.Settings, arm: str, ref_wav: bytes, start_cr: float) -> List[Dict[str, Any]]:
    rows: List[Dict[str, Any]] = []
    streams: Dict[str, PersistentTTSStream] = {}
    try:
        for cid, lang, text in ITEMS:
            cur_cr = usage.summarize_usage(cfg.usage_path, starting_credits=cfg.starting_credits).today_credits
            if (cur_cr - start_cr) >= HARD_CAP_CREDITS:
                print(f"[STOP] Hard cap reached ({cur_cr - start_cr:.3f} >= {HARD_CAP_CREDITS})", flush=True)
                break
            if lang not in streams:
                if arm == "clone":
                    st: PersistentTTSStream = CloneTTSStream(cfg, lang, ref_wav)
                else:
                    model, spk = voice_for(lang, "male")
                    st = PersistentTTSStream(cfg, lang, speaker=spk, model=model)
                await st.connect()
                streams[lang] = st
            st = streams[lang]
            chunks: List[bytes] = []

            async def _on_chunk(chunk: bytes, _ttfa: float) -> None:
                chunks.append(chunk)

            nbytes, ttfa_ms = await st.stream_text(text, _on_chunk, clause_streaming=False, note=f"m68:{arm}:{cid}")
            row = {
                "id": cid,
                "lang": lang,
                "model": st.model,
                "ttfa_ms": round(ttfa_ms, 1),
                "audio_bytes": nbytes,
            }
            rows.append(row)
            print(f"  [{arm:5s}] {cid} ({lang}, {st.model}): ttfa={row['ttfa_ms']} ms, bytes={nbytes}", flush=True)
    finally:
        for st in streams.values():
            await st.close()
    return rows


async def main() -> int:
    cfg = config.Settings.from_env()
    assert cfg.sarvam_api_key, "SARVAM_API_KEY not set"
    start_cr = usage.summarize_usage(cfg.usage_path, starting_credits=cfg.starting_credits).today_credits
    ref_wav = load_ref_wav()

    print(f"=== M68 Clone vs Standard TTS (ref_wav={len(ref_wav)} B) ===", flush=True)
    clone_rows = await bench_arm(cfg, "clone", ref_wav, start_cr)
    std_rows = await bench_arm(cfg, "flash", ref_wav, start_cr)

    end_usage = usage.summarize_usage(cfg.usage_path, starting_credits=cfg.starting_credits)
    delta = round(end_usage.today_credits - start_cr, 4)

    c_vals = [r["ttfa_ms"] for r in clone_rows if r["ttfa_ms"] > 0]
    s_vals = [r["ttfa_ms"] for r in std_rows if r["ttfa_ms"] > 0]
    out = {
        "credits_delta": delta,
        "usage_line": end_usage.format_line(),
        "clone": {"p50_ms": med(c_vals), "p95_ms": pct(c_vals, 95), "rows": clone_rows},
        "flash": {"p50_ms": med(s_vals), "p95_ms": pct(s_vals, 95), "rows": std_rows},
    }
    OUT_JSON.write_text(json.dumps(out, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"\nClone p50/p95: {out['clone']['p50_ms']} / {out['clone']['p95_ms']} ms")
    print(f"Flash p50/p95: {out['flash']['p50_ms']} / {out['flash']['p95_ms']} ms")
    print(f"Saved -> {OUT_JSON} | Credits: {delta:.4f}")
    print("[USAGE]", end_usage.format_line())
    return 0


if __name__ == "__main__":
    from calls_translator.budget import credit_cap
    with credit_cap(HARD_CAP_CREDITS, "bench_clone_m68"):
        raise SystemExit(asyncio.run(main()))
