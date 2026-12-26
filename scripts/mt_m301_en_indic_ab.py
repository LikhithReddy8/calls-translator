"""M30.1 Part 2: A/B gemma4 (/v2) vs sarvam-105b-conversations on the 40 en<->Indic fidelity items.

Reuses sarvam-105b-conversations rows from app/evals/mt_harness_after.json (0 extra credits)
and runs gemma4 on the exact same 40 items + same strict JSON judge.
Also prints the gu->mr and kn->hi respect/relation slips from Part 1's routed report.

Pre-run cost estimate (live /v2/models gemma4 = Rs 35/1M in, Rs 90/1M out):
  40 gemma4 translates (~Rs 0.001) + 40 LLM judge calls (~Rs 0.45) = ~Rs 0.46 (HARD_CAP = 1.40).

Usage (from workspace root):
    set -a && . spikes/.env && set +a && python3 app/scripts/mt_m301_en_indic_ab.py
"""

from __future__ import annotations

import asyncio
import json
import math
from pathlib import Path
import statistics
import sys
from typing import Dict, List

import httpx

APP_DIR = Path(__file__).resolve().parent.parent
SCRIPTS_DIR = Path(__file__).resolve().parent
if str(APP_DIR) not in sys.path:
    sys.path.insert(0, str(APP_DIR))
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

from calls_translator import config, usage  # noqa: E402
from calls_translator.sarvam_client import StreamingLLMTranslator, TranslateClient  # noqa: E402
from mt_harness import _RatePacer, judge_translation, load_items  # noqa: E402
from mt_token_factory_ab import call_v2_model  # noqa: E402

AFTER_JSON = APP_DIR / "evals" / "mt_harness_after.json"
ROUTED_JSON = APP_DIR / "evals" / "mt_harness_routed.json"
OUT_JSON = APP_DIR / "evals" / "mt_m301_en_indic_ab.json"
HARD_CAP_CREDITS = 1.40


def _pct(vals: List[float], p: float) -> float:
    if not vals:
        return 0.0
    s = sorted(vals)
    return round(s[min(len(s) - 1, max(0, math.ceil(p * len(s)) - 1))], 1)


def summarize(label: str, rows: List[dict], credits_delta: float) -> dict:
    n = max(1, len(rows))
    lats = [r["tr_ms"] for r in rows if r["tr_ms"] > 0]
    return {
        "strategy": label,
        "count": len(rows),
        "mean_meaning": round(sum(r["judge"]["meaning"] for r in rows) / n, 2),
        "relation_ok_n": sum(1 for r in rows if r["judge"]["relation_ok"]),
        "names_ok_n": sum(1 for r in rows if r["judge"]["names_ok"]),
        "added_content_n": sum(1 for r in rows if r["judge"]["added_content"]),
        "respect_ok_n": sum(1 for r in rows if r["judge"]["respect_ok"]),
        "gender_ok_n": sum(1 for r in rows if r["judge"]["gender_ok"]),
        "plain_words_n": sum(1 for r in rows if r["judge"]["plain_words"]),
        "perfect_n": sum(
            1
            for r in rows
            if r["judge"]["meaning"] == 5
            and not r["judge"]["added_content"]
            and r["judge"]["relation_ok"]
            and r["judge"]["names_ok"]
        ),
        "p50_ms": round(statistics.median(lats), 1) if lats else 0.0,
        "p90_ms": _pct(lats, 0.90),
        "credits_delta": round(credits_delta, 4),
    }


async def main() -> int:
    cfg = config.Settings.from_env()
    assert cfg.sarvam_api_key, "SARVAM_API_KEY not set"
    fid_items = [it for it in load_items() if it["suite"] == "fidelity"]

    # Reuse 105b-conversations rows on the 40 fidelity items from mt_harness_after.json (0 credits).
    after_data = json.loads(AFTER_JSON.read_text(encoding="utf-8"))
    rows_105b = [r for r in after_data["items"] if r.get("suite") == "fidelity"]
    sum_105b = summarize("105b-conversations", rows_105b, 0.0)

    start_cr = usage.summarize_usage(cfg.usage_path, starting_credits=cfg.starting_credits).today_credits
    fallback_tr = TranslateClient(cfg)
    llm_tr = StreamingLLMTranslator(cfg, fallback_tr)
    v2_pacer = _RatePacer(rpm=80.0)
    judge_pacer = _RatePacer(rpm=48.0)
    sem = asyncio.Semaphore(5)
    gemma_map: Dict[str, dict] = {}
    stopped = False

    try:
        async with httpx.AsyncClient(timeout=30.0) as http:
            async def _one(it: dict) -> None:
                nonlocal stopped
                async with sem:
                    cur_cr = usage.summarize_usage(cfg.usage_path, starting_credits=cfg.starting_credits).today_credits
                    if (cur_cr - start_cr) >= HARD_CAP_CREDITS:
                        stopped = True
                        return
                    sys_p = llm_tr._system_prompt(it["src_lang"], it["tgt_lang"], speaker_gender=it.get("speaker_gender"))
                    tgt, tr_ms, note = await call_v2_model(
                        http,
                        cfg,
                        v2_pacer,
                        "gemma4",
                        {},
                        220,
                        sys_p,
                        StreamingLLMTranslator.wrap_source(it["src_text"]),
                        it["tgt_lang"],
                        note=f"m301_gemma4:{it['id']}",
                    )
                    if tgt:
                        judge = await judge_translation(http, cfg, judge_pacer, it, tgt)
                    else:
                        judge = {
                            "meaning": 1,
                            "added_content": False,
                            "relation_ok": False,
                            "names_ok": False,
                            "respect_ok": False,
                            "gender_ok": False,
                            "plain_words": False,
                            "reason": f"empty:{note}",
                        }
                    gemma_map[it["id"]] = {
                        **it,
                        "tgt_text": tgt,
                        "tr_ms": tr_ms,
                        "note": note,
                        "judge": judge,
                    }

            await asyncio.gather(*(_one(it) for it in fid_items))
    finally:
        await llm_tr.close()
        await fallback_tr.close()

    rows_gemma = [gemma_map[it["id"]] for it in fid_items if it["id"] in gemma_map]
    end_usage = usage.summarize_usage(cfg.usage_path, starting_credits=cfg.starting_credits)
    sum_gemma = summarize("gemma4", rows_gemma, end_usage.today_credits - start_cr)

    print("\n=== M30.1 PART 2: en<->Indic (40 fidelity items) ===")
    print("| Model | Rel OK | Names OK | Meaning | Perfect | Added | Respect | Plain | p50 ms | p90 ms | Credits |")
    print("| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | ---: | ---: | ---: |")
    for s in (sum_105b, sum_gemma):
        n = s["count"]
        print(
            f"| **{s['strategy']}** | {s['relation_ok_n']}/{n} | {s['names_ok_n']}/{n} | "
            f"{s['mean_meaning']} | {s['perfect_n']}/{n} | {s['added_content_n']}/{n} | "
            f"{s['respect_ok_n']}/{n} | {s['plain_words_n']}/{n} | {s['p50_ms']} | {s['p90_ms']} | {s['credits_delta']} |"
        )

    # Check the specific gu->mr and kn->hi slips in routed report if present.
    slips: List[dict] = []
    if ROUTED_JSON.is_file():
        routed = json.loads(ROUTED_JSON.read_text(encoding="utf-8"))
        for r in routed.get("items", []):
            if (r["src_lang"] == "gu-IN" and r["tgt_lang"] == "mr-IN") or (r["src_lang"] == "kn-IN" and r["tgt_lang"] == "hi-IN"):
                slips.append({"id": r["id"], "pair": f"{r['src_lang']}->{r['tgt_lang']}", "src": r["src_text"], "tgt": r["tgt_text"], "judge": r["judge"]})
        print("\n=== GU->MR & KN->HI SPOT-CHECK (routed HEAD) ===")
        for sl in slips:
            j = sl["judge"]
            print(f"- {sl['id']} ({sl['pair']}): m={j['meaning']} rel={j['relation_ok']} resp={j['respect_ok']} nam={j['names_ok']} | {sl['tgt']}")

    OUT_JSON.write_text(
        json.dumps(
            {
                "stopped_at_cap": stopped,
                "summaries": {"105b": sum_105b, "gemma4": sum_gemma},
                "slips_routed": slips,
                "items_gemma4": rows_gemma,
                "usage": end_usage.format_line(),
            },
            ensure_ascii=False,
            indent=2,
        ) + "\n",
        encoding="utf-8",
    )
    print(f"\nSaved -> {OUT_JSON}")
    print("[USAGE]", end_usage.format_line())
    return 0


if __name__ == "__main__":
    from calls_translator.budget import credit_cap
    with credit_cap(HARD_CAP_CREDITS, "mt_m301_en_indic_ab"):
        raise SystemExit(asyncio.run(main()))
