"""M69: A/B whether a tiny 1-word throwaway warm-up eliminates first-turn CloneTTSStream penalty.

Compares 3 fresh CloneTTSStream connections (kn-IN, hi-IN, ta-IN):
  - Arm A (`cold`): connect + ref_audio config -> time 1st sentence directly.
  - Arm B (`warmed`): connect + ref_audio config -> 1-word throwaway synthesis (discarded) -> time 1st sentence.

Credit cap: 1.00 cr (hard pre-turn stop at 0.90 cr). Never prints keys.
"""

from __future__ import annotations

import asyncio
import json
from pathlib import Path
import statistics
import sys
from typing import Any, Dict, List

APP_DIR = Path(__file__).resolve().parent.parent
if str(APP_DIR) not in sys.path:
    sys.path.insert(0, str(APP_DIR))

from calls_translator import config, usage  # noqa: E402
from calls_translator.sarvam_client import CloneTTSStream  # noqa: E402
from scripts.bench_clone_m68 import load_ref_wav  # noqa: E402

EVALS_DIR = APP_DIR / "evals"
OUT_JSON = EVALS_DIR / "m69_clone_warmup.json"
HARD_CAP_CREDITS = 0.90

ITEMS = [
    ("kn", "kn-IN", "ಹೌದು", "ಊಟ ಆದ್ಮೇಲೆ Dolo 650 ತಗೊಂಡ್ರಾ?"),
    ("hi", "hi-IN", "हाँ", "क्या आपने खाना खा लिया?"),
    ("ta", "ta-IN", "ஆம்", "அத்தை, நீங்க சாப்பிட்டீங்களா?"),
]


def med(vals: List[float]) -> float:
    return round(statistics.median(vals), 1) if vals else 0.0


async def run_one(cfg: config.Settings, lang: str, ref_wav: bytes, warmup_word: str, text: str, *, warm: bool, tag: str) -> Dict[str, Any]:
    st = CloneTTSStream(cfg, lang, ref_wav)
    await st.connect()
    warmup_ms = 0.0
    try:
        async def _discard(_c: bytes, _t: float) -> None:
            return None

        if warm:
            _, warmup_ms = await st.stream_text(warmup_word, _discard, clause_streaming=False, note=f"m69:warmup:{tag}")
        nbytes, ttfa_ms = await st.stream_text(text, _discard, clause_streaming=False, note=f"m69:{'warmed' if warm else 'cold'}:{tag}")
        return {
            "ttfa_ms": round(ttfa_ms, 1),
            "warmup_ms": round(warmup_ms, 1),
            "warmup_chars": len(warmup_word) if warm else 0,
            "audio_bytes": nbytes,
        }
    finally:
        await st.close()


async def main() -> int:
    cfg = config.Settings.from_env()
    assert cfg.sarvam_api_key, "SARVAM_API_KEY not set"
    start_cr = usage.summarize_usage(cfg.usage_path, starting_credits=cfg.starting_credits).today_credits
    ref_wav = load_ref_wav()

    rows: List[Dict[str, Any]] = []
    print("=== M69 Clone Warm-up A/B (kn / hi / ta) ===", flush=True)
    for cid, lang, warm_word, text in ITEMS:
        cur_cr = usage.summarize_usage(cfg.usage_path, starting_credits=cfg.starting_credits).today_credits
        if (cur_cr - start_cr) >= HARD_CAP_CREDITS:
            print(f"[STOP] Hard cap reached ({cur_cr - start_cr:.3f} >= {HARD_CAP_CREDITS})", flush=True)
            break
        cold = await run_one(cfg, lang, ref_wav, warm_word, text, warm=False, tag=cid)
        cur_cr = usage.summarize_usage(cfg.usage_path, starting_credits=cfg.starting_credits).today_credits
        if (cur_cr - start_cr) >= HARD_CAP_CREDITS:
            print(f"[STOP] Hard cap reached ({cur_cr - start_cr:.3f} >= {HARD_CAP_CREDITS})", flush=True)
            break
        warmed = await run_one(cfg, lang, ref_wav, warm_word, text, warm=True, tag=cid)
        saved = round(cold["ttfa_ms"] - warmed["ttfa_ms"], 1)
        row = {
            "id": cid,
            "lang": lang,
            "cold_ms": cold["ttfa_ms"],
            "warmed_ms": warmed["ttfa_ms"],
            "saved_ms": saved,
            "warmup_chars": warmed["warmup_chars"],
            "warmup_ms": warmed["warmup_ms"],
        }
        rows.append(row)
        print(f"  [{cid}] cold={row['cold_ms']} ms | warmed={row['warmed_ms']} ms | saved={saved:+.1f} ms (warmup={warmed['warmup_chars']} chars)", flush=True)

    end_usage = usage.summarize_usage(cfg.usage_path, starting_credits=cfg.starting_credits)
    delta = round(end_usage.today_credits - start_cr, 4)
    p50_cold = med([r["cold_ms"] for r in rows])
    p50_warmed = med([r["warmed_ms"] for r in rows])
    out = {
        "credits_delta": delta,
        "p50_cold_ms": p50_cold,
        "p50_warmed_ms": p50_warmed,
        "p50_saved_ms": round(p50_cold - p50_warmed, 1),
        "rows": rows,
        "usage_line": end_usage.format_line(),
    }
    OUT_JSON.write_text(json.dumps(out, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"\nCold p50={p50_cold} ms | Warmed p50={p50_warmed} ms | Saved={out['p50_saved_ms']:+.1f} ms")
    print(f"Saved -> {OUT_JSON} | Credits: {delta:.4f}")
    print("[USAGE]", end_usage.format_line())
    return 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
