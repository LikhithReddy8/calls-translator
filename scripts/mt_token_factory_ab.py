"""M30 A/B experiment: Sarvam Token Factory v2 models vs sarvam-105b-conversations.

Compares on all 30 Indic->Indic items in app/evals/inlaw_pack.json:
  A (baseline): reused from app/evals/mt_strategy_ab.json (sarvam-105b-conversations).
  D (deepseek): deepseekv4.1-flash-1017-interactive (reasoning_effort='none').
  G (glm):      glm5.3-flash (reasoning_effort='low', max_tokens=500).
  M (gemma4):   gemma4 (non-reasoning).

Pre-run INR cost estimate (from live GET /v2/models pricing, 30 items x 3 models + 90 judge calls):
  - deepseekv4.1-flash-1017-interactive: Rs 25/1M in, Rs 105/1M out -> ~Rs 0.001
  - glm5.3-flash:                        Rs 13.5/1M in, Rs 45/1M out -> ~Rs 0.001
  - gemma4:                              Rs 35/1M in, Rs 90/1M out -> ~Rs 0.001
  - 90 judge calls (105b-conversations): ~Rs 1.20
  Total estimated spend: ~Rs 1.20 - 1.50 (HARD_CAP_CREDITS = 3.80, cap = 4.00).

Usage (from workspace root):
    set -a && . spikes/.env && set +a && python3 app/scripts/mt_token_factory_ab.py
"""

from __future__ import annotations

import asyncio
import json
import math
from pathlib import Path
import statistics
import sys
import time
from typing import Any, Dict, List, Tuple

import httpx

APP_DIR = Path(__file__).resolve().parent.parent
SCRIPTS_DIR = Path(__file__).resolve().parent
if str(APP_DIR) not in sys.path:
    sys.path.insert(0, str(APP_DIR))
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

from calls_translator import config, usage  # noqa: E402
from calls_translator.glossary import find_foreign_indic_chars, transliterate_foreign_indic  # noqa: E402
from calls_translator.sarvam_client import StreamingLLMTranslator, TranslateClient  # noqa: E402
from mt_harness import _RatePacer, judge_translation, load_items  # noqa: E402

V2_CHAT_URL = "https://api.sarvam.ai/v2/chat/completions"
BASELINE_AB = APP_DIR / "evals" / "mt_strategy_ab.json"
OUT_JSON = APP_DIR / "evals" / "mt_token_factory_ab.json"
HARD_CAP_CREDITS = 3.80  # hard-stop before 4.00 cr budget

MODELS = [
    ("deepseek", "deepseekv4.1-flash-1017-interactive", {"reasoning_effort": "none"}, 220),
    ("glm", "glm5.3-flash", {"reasoning_effort": "low"}, 550),
    ("gemma4", "gemma4", {}, 220),
]


def _pct(vals: List[float], p: float) -> float:
    if not vals:
        return 0.0
    s = sorted(vals)
    return round(s[min(len(s) - 1, max(0, math.ceil(p * len(s)) - 1))], 1)


def is_indic_to_indic(src_lang: str, tgt_lang: str) -> bool:
    return src_lang not in ("en-IN", "unknown") and tgt_lang not in ("en-IN", "unknown") and src_lang != tgt_lang


def route_indic_model(src_lang: str, tgt_lang: str, *, winner_model: str = "sarvam-105b-conversations") -> str:
    """Flag-only routing helper: Indic->Indic -> winner model if p90 < 450 ms, else 105b."""
    if is_indic_to_indic(src_lang, tgt_lang):
        return winner_model
    return "sarvam-105b-conversations"


async def call_v2_model(
    http: httpx.AsyncClient,
    cfg: config.Settings,
    pacer: _RatePacer,
    model: str,
    extra_params: Dict[str, Any],
    max_tokens: int,
    sys_prompt: str,
    user_text: str,
    tgt_lang: str,
    note: str,
) -> Tuple[str, float, str]:
    payload: Dict[str, Any] = {
        "model": model,
        "temperature": 0.0,
        "max_tokens": max_tokens,
        "messages": [
            {"role": "system", "content": sys_prompt},
            {"role": "user", "content": user_text},
        ],
        **extra_params,
    }
    headers = {
        "Authorization": f"Bearer {cfg.sarvam_api_key}",
        "api-subscription-key": cfg.sarvam_api_key,
        "Content-Type": "application/json",
    }
    err_note = ""
    for attempt in range(3):
        await pacer.acquire()
        t0 = time.perf_counter()
        try:
            resp = await http.post(V2_CHAT_URL, headers=headers, json=payload)
            if resp.status_code == 429 and attempt < 2:
                await asyncio.sleep(2.5 * (attempt + 1))
                continue
            if resp.status_code >= 400:
                return "", round((time.perf_counter() - t0) * 1000.0, 1), f"http_{resp.status_code}:{resp.text[:120]}"
            dt_ms = (time.perf_counter() - t0) * 1000.0
            data = resp.json()
            msg = ((data.get("choices") or [{}])[0].get("message") or {})
            out = (msg.get("content") or "").replace("<source_text>", "").replace("</source_text>", "").strip()
            tok = data.get("usage") or {}
            usage.record_usage(
                "llm",
                model,
                input_tokens=int(tok.get("prompt_tokens") or max(1, (len(sys_prompt) + len(user_text)) // 4)),
                output_tokens=int(tok.get("completion_tokens") or max(1, len(out) // 4)),
                note=note,
                path=cfg.usage_path,
            )
            if not out:
                return "", round(dt_ms, 1), "empty_content"
            if find_foreign_indic_chars(out, tgt_lang):
                out, _sn = transliterate_foreign_indic(out, tgt_lang)
                err_note = "script_cleaned"
            return out, round(dt_ms, 1), err_note
        except Exception as exc:
            err_note = exc.__class__.__name__
            if attempt == 2:
                return "", 0.0, err_note
            await asyncio.sleep(1.5)
    return "", 0.0, err_note


def summarize(key: str, model: str, rows: List[dict], credits_delta: float) -> dict:
    n = max(1, len(rows))
    lats = [r["tr_ms"] for r in rows if r["tr_ms"] > 0 and r["tgt_text"].strip()]
    errs = sum(1 for r in rows if not r["tgt_text"].strip())
    return {
        "strategy": key,
        "model": model,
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


async def main() -> int:
    cfg = config.Settings.from_env()
    assert cfg.sarvam_api_key, "SARVAM_API_KEY not set"
    items = [it for it in load_items() if it["suite"] == "inlaw" and is_indic_to_indic(it["src_lang"], it["tgt_lang"])]
    base_ab = json.loads(BASELINE_AB.read_text(encoding="utf-8"))
    summaries: Dict[str, dict] = {
        "a": {**base_ab["summaries"]["a"], "model": "sarvam-105b-conversations", "errors": 0}
    }
    rows_by_arm: Dict[str, List[dict]] = {"a": base_ab["items"]["a"]}

    global_start_cr = usage.summarize_usage(cfg.usage_path, starting_credits=cfg.starting_credits).today_credits
    fallback_tr = TranslateClient(cfg)
    llm_tr = StreamingLLMTranslator(cfg, fallback_tr)
    v2_pacer = _RatePacer(rpm=80.0)
    judge_pacer = _RatePacer(rpm=48.0)

    try:
        async with httpx.AsyncClient(timeout=30.0) as http:
            for short, model, extra, max_tok in MODELS:
                arm_start_cr = usage.summarize_usage(cfg.usage_path, starting_credits=cfg.starting_credits).today_credits
                total_spent = arm_start_cr - global_start_cr
                if total_spent >= HARD_CAP_CREDITS:
                    print(f"[HARD CAP] total_spent={total_spent:.4f} >= {HARD_CAP_CREDITS}; skipping {short}")
                    break

                print(f"\n[RUN] {short} ({model}) on {len(items)} Indic->Indic items...")
                sem = asyncio.Semaphore(5)
                arm_map: Dict[str, dict] = {}
                stopped = False

                async def _one(it: dict) -> None:
                    nonlocal stopped
                    async with sem:
                        cur = usage.summarize_usage(cfg.usage_path, starting_credits=cfg.starting_credits).today_credits
                        if (cur - global_start_cr) >= HARD_CAP_CREDITS:
                            stopped = True
                            return
                        sys_p = llm_tr._system_prompt(it["src_lang"], it["tgt_lang"], speaker_gender=it.get("speaker_gender"))
                        tgt, tr_ms, note = await call_v2_model(
                            http,
                            cfg,
                            v2_pacer,
                            model,
                            extra,
                            max_tok,
                            sys_p,
                            StreamingLLMTranslator.wrap_source(it["src_text"]),
                            it["tgt_lang"],
                            note=f"m30_{short}:{it['id']}",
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
                        arm_map[it["id"]] = {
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
                rows = [arm_map[it["id"]] for it in items if it["id"] in arm_map]
                arm_end_cr = usage.summarize_usage(cfg.usage_path, starting_credits=cfg.starting_credits).today_credits
                summ = summarize(short, model, rows, arm_end_cr - arm_start_cr)
                rows_by_arm[short] = rows
                summaries[short] = summ
                print(json.dumps(summ, ensure_ascii=False))
                if stopped:
                    print(f"[HARD CAP] stopped cleanly during {short}")
                    break
    finally:
        await llm_tr.close()
        await fallback_tr.close()

    # Check if any Token Factory model beats A on relations AND has p90 < 450 ms.
    a_rel = summaries["a"]["relation_ok_n"]
    qualifying = [
        k for k in ("deepseek", "glm", "gemma4")
        if k in summaries and summaries[k]["relation_ok_n"] > a_rel and summaries[k]["p90_ms"] < 450.0
    ]
    winner = max(
        qualifying,
        key=lambda k: (summaries[k]["relation_ok_n"], summaries[k]["mean_meaning"], summaries[k]["names_ok_n"], -summaries[k]["p90_ms"]),
    ) if qualifying else "a"

    print("\n=== M30 TOKEN FACTORY A/B SUMMARY (30 Indic->Indic items) ===")
    print("| Model | Rel OK | Names OK | Meaning | Perfect | Added | Plain | p50 ms | p90 ms | Errs | Credits |")
    print("| :--- | :---: | :---: | :---: | :---: | :---: | :---: | ---: | ---: | ---: | ---: |")
    for k in ("a", "deepseek", "glm", "gemma4"):
        if k not in summaries:
            continue
        s = summaries[k]
        n = s["count"]
        print(
            f"| **{k} ({s['model']})** | {s['relation_ok_n']}/{n} | {s['names_ok_n']}/{n} | "
            f"{s['mean_meaning']} | {s['perfect_n']}/{n} | {s['added_content_n']}/{n} | "
            f"{s['plain_words_n']}/{n} | {s['p50_ms']} | {s['p90_ms']} | {s['errors']} | {s['credits_delta']} |"
        )

    end_usage = usage.summarize_usage(cfg.usage_path, starting_credits=cfg.starting_credits)
    total_delta = round(end_usage.today_credits - global_start_cr, 4)
    print(f"\n[WINNER (rel > A & p90 < 450ms)] {winner} ({summaries[winner]['model']}) | total_credits={total_delta}")
    OUT_JSON.write_text(
        json.dumps(
            {
                "winner": {"arm": winner, "model": summaries[winner]["model"]},
                "total_credits_delta": total_delta,
                "summaries": summaries,
                "items": rows_by_arm,
                "usage": end_usage.format_line(),
            },
            ensure_ascii=False,
            indent=2,
        ) + "\n",
        encoding="utf-8",
    )
    print(f"Saved -> {OUT_JSON}")
    print("[USAGE]", end_usage.format_line())
    return 0


if __name__ == "__main__":
    from calls_translator.budget import credit_cap
    with credit_cap(HARD_CAP_CREDITS, "mt_token_factory_ab"):
        raise SystemExit(asyncio.run(main()))
