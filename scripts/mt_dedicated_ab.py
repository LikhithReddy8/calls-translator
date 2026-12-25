"""M29.2 A/B experiment: dedicated Sarvam translate models vs LLM on Indic->Indic.

Compares on all 30 Indic->Indic items in app/evals/inlaw_pack.json:
  A (baseline): reused from app/evals/mt_strategy_ab.json (HEAD sarvam-105b-conversations).
  D (mayura):   POST /translate model='mayura:v1' mode='modern-colloquial'.
  E (st_v1):    POST /translate model='sarvam-translate:v1' (default/formal mode).
  F (hybrid):   flag-only helper routing Indic->Indic to winner, en<->X to A.

Saves app/evals/mt_dedicated_ab.json.

Usage (from workspace root):
    set -a && . spikes/.env && set +a && python3 app/scripts/mt_dedicated_ab.py
"""

from __future__ import annotations

import argparse
import asyncio
import json
import math
from pathlib import Path
import statistics
import sys
import time
from typing import Dict, List, Tuple

import httpx

APP_DIR = Path(__file__).resolve().parent.parent
SCRIPTS_DIR = Path(__file__).resolve().parent
if str(APP_DIR) not in sys.path:
    sys.path.insert(0, str(APP_DIR))
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

from calls_translator import config, usage  # noqa: E402
from calls_translator.glossary import find_foreign_indic_chars, transliterate_foreign_indic  # noqa: E402
from calls_translator.sarvam_client import TRANSLATE_URL  # noqa: E402
from mt_harness import _RatePacer, judge_translation, load_items  # noqa: E402

BASELINE_AB = APP_DIR / "evals" / "mt_strategy_ab.json"
OUT_JSON = APP_DIR / "evals" / "mt_dedicated_ab.json"


def _pct(vals: List[float], p: float) -> float:
    if not vals:
        return 0.0
    s = sorted(vals)
    return round(s[min(len(s) - 1, max(0, math.ceil(p * len(s)) - 1))], 1)


def is_indic_to_indic(src_lang: str, tgt_lang: str) -> bool:
    return src_lang not in ("en-IN", "unknown") and tgt_lang not in ("en-IN", "unknown") and src_lang != tgt_lang


async def call_translate_api(
    http: httpx.AsyncClient,
    cfg: config.Settings,
    pacer: _RatePacer,
    item: dict,
    *,
    model: str,
    mode: str | None,
    note: str,
) -> Tuple[str, float, str]:
    payload: Dict[str, str] = {
        "input": item["src_text"],
        "source_language_code": item["src_lang"],
        "target_language_code": item["tgt_lang"],
        "model": model,
    }
    if mode is not None:
        payload["mode"] = mode

    err_note = ""
    for attempt in range(3):
        await pacer.acquire()
        t0 = time.perf_counter()
        try:
            resp = await http.post(
                TRANSLATE_URL,
                headers={"api-subscription-key": cfg.sarvam_api_key},
                json=payload,
            )
            if resp.status_code == 429 and attempt < 2:
                await asyncio.sleep(2.5 * (attempt + 1))
                continue
            if resp.status_code >= 400:
                return "", (time.perf_counter() - t0) * 1000.0, f"http_{resp.status_code}:{resp.text[:120]}"
            dt_ms = (time.perf_counter() - t0) * 1000.0
            out = (resp.json().get("translated_text") or "").strip()
            usage.record_usage(
                "translate",
                model,
                chars=len(item["src_text"]),
                note=note,
                path=cfg.usage_path,
            )
            if find_foreign_indic_chars(out, item["tgt_lang"]):
                out, _sn = transliterate_foreign_indic(out, item["tgt_lang"])
                err_note = "script_cleaned"
            return out, round(dt_ms, 1), err_note
        except Exception as exc:
            err_note = exc.__class__.__name__
            if attempt == 2:
                return "", 0.0, err_note
            await asyncio.sleep(1.5)
    return "", 0.0, err_note


def summarize(name: str, rows: List[dict], credits_delta: float) -> dict:
    n = max(1, len(rows))
    lats = [r["tr_ms"] for r in rows if r["tr_ms"] > 0]
    errs = sum(1 for r in rows if not r["tgt_text"].strip())
    return {
        "strategy": name,
        "count": len(rows),
        "errors": errs,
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


def hybrid_route(src_lang: str, tgt_lang: str, *, winner_model: str = "mayura:v1") -> str:
    """Flag-only routing decision: Indic->Indic -> winner dedicated model, else LLM stream."""
    if is_indic_to_indic(src_lang, tgt_lang):
        return winner_model
    return "sarvam-105b-conversations"


async def run_model(
    tag: str,
    model: str,
    mode: str | None,
    items: List[dict],
    cfg: config.Settings,
    tr_pacer: _RatePacer,
    llm_pacer: _RatePacer,
    http: httpx.AsyncClient,
) -> Tuple[List[dict], dict]:
    start_cr = usage.summarize_usage(cfg.usage_path, starting_credits=cfg.starting_credits).today_credits
    sem = asyncio.Semaphore(4)
    out: Dict[str, dict] = {}

    async def _one(it: dict) -> None:
        async with sem:
            tgt, tr_ms, note = await call_translate_api(
                http, cfg, tr_pacer, it, model=model, mode=mode, note=f"m292_{tag}:{it['id']}"
            )
            if tgt:
                judge = await judge_translation(http, cfg, llm_pacer, it, tgt)
            else:
                judge = {
                    "meaning": 1,
                    "added_content": False,
                    "relation_ok": False,
                    "names_ok": False,
                    "respect_ok": False,
                    "gender_ok": False,
                    "plain_words": False,
                    "reason": f"translate_empty:{note}",
                }
            out[it["id"]] = {
                "id": it["id"],
                "src_lang": it["src_lang"],
                "tgt_lang": it["tgt_lang"],
                "category": it["category"],
                "src_text": it["src_text"],
                "tgt_text": tgt,
                "note": note,
                "tr_ms": tr_ms,
                "judge": judge,
            }

    await asyncio.gather(*(_one(it) for it in items))
    rows = [out[it["id"]] for it in items]
    end_cr = usage.summarize_usage(cfg.usage_path, starting_credits=cfg.starting_credits).today_credits
    return rows, summarize(tag, rows, end_cr - start_cr)


async def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--hybrid-winner", default="auto", choices=["auto", "mayura:v1", "sarvam-translate:v1", "none"])
    args = ap.parse_args()

    cfg = config.Settings.from_env()
    assert cfg.sarvam_api_key, "SARVAM_API_KEY not set"
    items = [it for it in load_items() if it["suite"] == "inlaw" and is_indic_to_indic(it["src_lang"], it["tgt_lang"])]

    base_ab = json.loads(BASELINE_AB.read_text(encoding="utf-8"))
    summaries: Dict[str, dict] = {"a": base_ab["summaries"]["a"]}
    rows_by_arm: Dict[str, List[dict]] = {"a": base_ab["items"]["a"]}

    # Keep translate under 60/min and LLM judge under 50/min.
    tr_pacer = _RatePacer(rpm=52.0)
    llm_pacer = _RatePacer(rpm=46.0)

    async with httpx.AsyncClient(timeout=25.0) as http:
        print(f"[RUN] D: mayura:v1 (modern-colloquial) on {len(items)} Indic->Indic items...")
        rows_d, sum_d = await run_model("d_mayura", "mayura:v1", "modern-colloquial", items, cfg, tr_pacer, llm_pacer, http)
        rows_by_arm["d"] = rows_d
        summaries["d"] = sum_d
        print(json.dumps(sum_d, ensure_ascii=False))

        print(f"[RUN] E: sarvam-translate:v1 on {len(items)} Indic->Indic items...")
        rows_e, sum_e = await run_model("e_st_v1", "sarvam-translate:v1", None, items, cfg, tr_pacer, llm_pacer, http)
        rows_by_arm["e"] = rows_e
        summaries["e"] = sum_e
        print(json.dumps(sum_e, ensure_ascii=False))

    # Pick winner on relation_ok (tiebreak: mean_meaning, names_ok, -added_content, p50_ms).
    best_key = max(
        ("a", "d", "e"),
        key=lambda k: (
            summaries[k]["relation_ok_n"],
            summaries[k]["mean_meaning"],
            summaries[k]["names_ok_n"],
            -summaries[k]["added_content_n"],
            -summaries[k]["p50_ms"],
        ),
    )
    winner_model = {"a": "sarvam-105b-conversations", "d": "mayura:v1", "e": "sarvam-translate:v1"}[best_key]
    print(f"\n[WINNER] {best_key.upper()} ({winner_model})")
    if best_key in ("d", "e"):
        print(f"[HYBRID F] Indic->Indic => {hybrid_route('hi-IN', 'ta-IN', winner_model=winner_model)}; en<->X => {hybrid_route('en-IN', 'kn-IN', winner_model=winner_model)}")

    print("\n=== M29.2 A vs D vs E SUMMARY (30 Indic->Indic items) ===")
    print("| Strategy | Rel OK | Names OK | Meaning | Perfect | Added | Plain | p50 ms | p90 ms | Errors | Credits |")
    print("| :--- | :---: | :---: | :---: | :---: | :---: | :---: | ---: | ---: | ---: | ---: |")
    for k, label in [("a", "A: 105b (HEAD)"), ("d", "D: mayura:v1"), ("e", "E: sarvam-translate:v1")]:
        s = summaries[k]
        n = s["count"]
        print(
            f"| **{label}** | {s['relation_ok_n']}/{n} | {s['names_ok_n']}/{n} | "
            f"{s['mean_meaning']} | {s['perfect_n']}/{n} | {s['added_content_n']}/{n} | "
            f"{s['plain_words_n']}/{n} | {s['p50_ms']} | {s['p90_ms']} | {s.get('errors', 0)} | {s['credits_delta']} |"
        )

    end_usage = usage.summarize_usage(cfg.usage_path, starting_credits=cfg.starting_credits)
    OUT_JSON.write_text(
        json.dumps(
            {
                "winner": {"arm": best_key, "model": winner_model},
                "summaries": summaries,
                "items": rows_by_arm,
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
    raise SystemExit(asyncio.run(main()))
