"""M29.1 A/B/C experiment: general (zero-word-list) fixes for Indic->Indic relation accuracy.

Compares on all 30 Indic->Indic items in app/evals/inlaw_pack.json (plus reusable --strategy flag):
  A (current): HEAD StreamingLLMTranslator._system_prompt, single call.
  B (en_pivot): first translate src->en with sarvam-105b-conversations, then pass
                <meaning_en>...</meaning_en> reference into the final src->tgt call.
  C (rel_tag):  single call outputs `<rel>English gloss of relation & dish/place names</rel>`
                on line 1 followed by the translation; script strips `<rel>...</rel>`.

Reports relation_ok, names_ok, meaning, perfect, p50 and p90 latency for A vs B vs C,
saves app/evals/mt_strategy_ab.json, and exposes `--strategy {a,b,c}` for winner reuse.

Usage (from workspace root):
    set -a && . spikes/.env && set +a && python3 app/scripts/mt_strategy_ab.py --mode compare
"""

from __future__ import annotations

import argparse
import asyncio
import json
import math
from pathlib import Path
import re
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
from calls_translator.budget import check_budget  # noqa: E402
from calls_translator.glossary import find_foreign_indic_chars, transliterate_foreign_indic  # noqa: E402
from calls_translator.languages import get_language  # noqa: E402
from calls_translator.sarvam_client import (  # noqa: E402
    CHAT_URL,
    FAST_LLM_MODEL,
    StreamingLLMTranslator,
    TranslateClient,
)
from mt_harness import _RatePacer, judge_translation, load_items  # noqa: E402

OUT_JSON = APP_DIR / "evals" / "mt_strategy_ab.json"
_REL_TAG_RX = re.compile(r"<rel>[\s\S]*?</rel>\s*", re.IGNORECASE)
_MEANING_TAG_RX = re.compile(r"<meaning_en>[\s\S]*?</meaning_en>\s*", re.IGNORECASE)


def _percentile(vals: List[float], pct: float) -> float:
    if not vals:
        return 0.0
    s = sorted(vals)
    idx = min(len(s) - 1, max(0, math.ceil(pct * len(s)) - 1))
    return round(s[idx], 1)


def strip_rel_tag(raw: str) -> Tuple[str, str]:
    m = re.search(r"<rel>([\s\S]*?)</rel>", raw, re.IGNORECASE)
    rel_note = m.group(1).strip() if m else ""
    cleaned = _REL_TAG_RX.sub("", raw)
    # If model left an unclosed <rel> prefix, drop up to first newline.
    if "<rel>" in cleaned.lower():
        parts = cleaned.split("\n", 1)
        cleaned = parts[1] if len(parts) > 1 else ""
    cleaned = cleaned.replace("<source_text>", "").replace("</source_text>", "").strip()
    return cleaned, rel_note


async def _llm_call(
    client: httpx.AsyncClient,
    cfg: config.Settings,
    pacer: _RatePacer,
    sys_prompt: str,
    user_text: str,
    *,
    note: str,
    max_tokens: int = 240,
) -> Tuple[str, float]:
    for attempt in range(3):
        await pacer.acquire()
        t0 = time.perf_counter()
        check_budget()  # direct judge/LLM call: stop here once the cap is reached
        try:
            resp = await client.post(
                CHAT_URL,
                headers={
                    "api-subscription-key": cfg.sarvam_api_key,
                    "Content-Type": "application/json",
                },
                json={
                    "model": FAST_LLM_MODEL,
                    "temperature": 0.0,
                    "max_tokens": max_tokens,
                    "messages": [
                        {"role": "system", "content": sys_prompt},
                        {"role": "user", "content": user_text},
                    ],
                },
            )
            if resp.status_code == 429 and attempt < 2:
                await asyncio.sleep(2.5 * (attempt + 1))
                continue
            resp.raise_for_status()
            dt_ms = (time.perf_counter() - t0) * 1000.0
            data = resp.json()
            content = ((data.get("choices") or [{}])[0].get("message", {}).get("content") or "").strip()
            tok = data.get("usage") or {}
            usage.record_usage(
                "llm",
                FAST_LLM_MODEL,
                input_tokens=int(tok.get("prompt_tokens") or max(1, (len(sys_prompt) + len(user_text)) // 4)),
                output_tokens=int(tok.get("completion_tokens") or max(1, len(content) // 4)),
                note=note,
                path=cfg.usage_path,
            )
            return content, dt_ms
        except Exception:
            if attempt == 2:
                raise
            await asyncio.sleep(1.5)
    raise RuntimeError("LLM call exhausted retries")


def _clean_output(text: str, tgt_lang: str) -> str:
    out = _MEANING_TAG_RX.sub("", _REL_TAG_RX.sub("", text))
    out = out.replace("<source_text>", "").replace("</source_text>", "").strip()
    if find_foreign_indic_chars(out, tgt_lang):
        out, _notes = transliterate_foreign_indic(out, tgt_lang)
    return out


async def translate_strategy_b_pivot(
    client: httpx.AsyncClient,
    cfg: config.Settings,
    pacer: _RatePacer,
    llm_tr: StreamingLLMTranslator,
    item: dict,
    *,
    tag: str,
) -> Tuple[str, float, str]:
    """Strategy B: Indic->en pivot hint passed as <meaning_en>...</meaning_en>."""
    src_name = get_language(item["src_lang"]).name
    tgt_name = get_language(item["tgt_lang"]).name
    # Step 1: concise literal English pivot capturing exact family relation & dish/place names.
    pivot_sys = (
        f"Translate the {src_name} speech inside <source_text>...</source_text> into concise, "
        "exact literal English. Keep every family relation exact (e.g. daughter-in-law, mother-in-law, "
        "sister-in-law, aunt, son), keep proper names/dishes/medicines/numbers unchanged, add nothing. "
        "Output ONLY the English sentence."
    )
    en_ref, pivot_ms = await _llm_call(
        client,
        cfg,
        pacer,
        pivot_sys,
        StreamingLLMTranslator.wrap_source(item["src_text"]),
        note=f"m291_{tag}_pivot:{item['id']}",
        max_tokens=160,
    )
    en_ref = en_ref.replace("<source_text>", "").replace("</source_text>", "").strip()

    # Step 2: final Indic->Indic call using HEAD prompt + <meaning_en> reference.
    base_sys = llm_tr._system_prompt(
        item["src_lang"],
        item["tgt_lang"],
        speaker_gender=item.get("speaker_gender"),
    )
    final_sys = (
        f"{base_sys} "
        "You are also given <meaning_en>...</meaning_en> as a reference to understand the exact "
        "family relations, speaker intent, and proper dish/place/brand names — do NOT translate "
        "or echo the English reference itself; output ONLY the final spoken "
        f"{tgt_name} translation of <source_text>."
    )
    user_payload = (
        f"<meaning_en>\n{en_ref}\n</meaning_en>\n"
        f"{StreamingLLMTranslator.wrap_source(item['src_text'])}"
    )
    out_raw, final_ms = await _llm_call(
        client,
        cfg,
        pacer,
        final_sys,
        user_payload,
        note=f"m291_{tag}_final:{item['id']}",
        max_tokens=220,
    )
    return _clean_output(out_raw, item["tgt_lang"]), round(pivot_ms + final_ms, 1), en_ref


async def translate_strategy_c_rel_tag(
    client: httpx.AsyncClient,
    cfg: config.Settings,
    pacer: _RatePacer,
    llm_tr: StreamingLLMTranslator,
    item: dict,
    *,
    tag: str,
) -> Tuple[str, float, str]:
    """Strategy C: one-pass self-check outputting <rel>...</rel> then translation."""
    tgt_name = get_language(item["tgt_lang"]).name
    base_sys = llm_tr._system_prompt(
        item["src_lang"],
        item["tgt_lang"],
        speaker_gender=item.get("speaker_gender"),
    )
    # Replace trailing "Output ONLY..." clause cleanly so format instruction is unambiguous.
    base_head = base_sys.split("Output ONLY the", 1)[0].strip()
    final_sys = (
        f"{base_head} "
        "Output format (strictly 2 lines): "
        "Line 1: <rel>identify any family relation word and any dish/place/brand name in English, or none</rel>. "
        f"Line 2: ONLY the natural spoken {tgt_name} translation matching that exact relation and keeping those names (no tags, quotes, or notes)."
    )
    out_raw, dt_ms = await _llm_call(
        client,
        cfg,
        pacer,
        final_sys,
        StreamingLLMTranslator.wrap_source(item["src_text"]),
        note=f"m291_{tag}_reltag:{item['id']}",
        max_tokens=260,
    )
    cleaned, rel_note = strip_rel_tag(out_raw)
    return _clean_output(cleaned, item["tgt_lang"]), round(dt_ms, 1), rel_note


def summarize_arm(name: str, rows: List[dict], credits_delta: float) -> dict:
    n = max(1, len(rows))
    lats = [r["tr_ms"] for r in rows if r["tr_ms"] > 0]
    return {
        "strategy": name,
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
        "p90_ms": _percentile(lats, 0.90),
        "credits_delta": round(credits_delta, 4),
    }


async def run_arm(
    strategy: str,
    items: List[dict],
    cfg: config.Settings,
    pacer: _RatePacer,
    llm_tr: StreamingLLMTranslator,
    http: httpx.AsyncClient,
) -> Tuple[List[dict], dict]:
    start_cr = usage.summarize_usage(cfg.usage_path, starting_credits=cfg.starting_credits).today_credits
    sem = asyncio.Semaphore(6)
    results: Dict[str, dict] = {}

    async def _one(item: dict) -> None:
        async with sem:
            extra_note = ""
            if strategy == "a":
                await pacer.acquire()
                t0 = time.perf_counter()
                kw: Dict[str, Any] = {"use_glossary": True, "note": f"m291_a:{item['id']}"}
                if item.get("speaker_gender"):
                    kw["speaker_gender"] = item["speaker_gender"]
                tgt_text, _ms, _notes = await llm_tr.translate(item["src_text"], item["src_lang"], item["tgt_lang"], **kw)
                tr_ms = round((time.perf_counter() - t0) * 1000.0, 1)
            elif strategy == "b":
                tgt_text, tr_ms, extra_note = await translate_strategy_b_pivot(http, cfg, pacer, llm_tr, item, tag="b")
            elif strategy == "c":
                tgt_text, tr_ms, extra_note = await translate_strategy_c_rel_tag(http, cfg, pacer, llm_tr, item, tag="c")
            else:
                raise ValueError(f"Unknown strategy {strategy}")

            judge = await judge_translation(http, cfg, pacer, item, tgt_text)
            results[item["id"]] = {
                "id": item["id"],
                "src_lang": item["src_lang"],
                "tgt_lang": item["tgt_lang"],
                "category": item["category"],
                "src_text": item["src_text"],
                "tgt_text": tgt_text,
                "extra_note": extra_note,
                "tr_ms": tr_ms,
                "judge": judge,
            }

    await asyncio.gather(*(_one(it) for it in items))
    rows = [results[it["id"]] for it in items]
    end_cr = usage.summarize_usage(cfg.usage_path, starting_credits=cfg.starting_credits).today_credits
    return rows, summarize_arm(strategy, rows, end_cr - start_cr)


async def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--mode", choices=["compare", "single"], default="compare")
    ap.add_argument("--strategy", choices=["a", "b", "c"], default="b", help="Used in --mode single (winner flag)")
    args = ap.parse_args()

    cfg = config.Settings.from_env()
    assert cfg.sarvam_api_key, "SARVAM_API_KEY not set"
    # Strictly Indic->Indic relation/names/food/code-mix items (all 30 inlaw_pack items).
    items = [it for it in load_items() if it["suite"] == "inlaw" and it["src_lang"] != "en-IN" and it["tgt_lang"] != "en-IN"]

    fallback_tr = TranslateClient(cfg)
    llm_tr = StreamingLLMTranslator(cfg, fallback_tr)
    pacer = _RatePacer(rpm=46.0)
    arms = ["a", "b", "c"] if args.mode == "compare" else [args.strategy]

    all_summaries: Dict[str, dict] = {}
    all_rows: Dict[str, List[dict]] = {}
    try:
        async with httpx.AsyncClient(timeout=25.0) as http:
            for arm in arms:
                print(f"\n[RUN] strategy={arm.upper()} ({len(items)} Indic->Indic items)...")
                rows, summ = await run_arm(arm, items, cfg, pacer, llm_tr, http)
                all_rows[arm] = rows
                all_summaries[arm] = summ
                print(json.dumps(summ, ensure_ascii=False))
    finally:
        await llm_tr.close()
        await fallback_tr.close()

    print("\n=== M29.1 A vs B vs C SUMMARY ===")
    print("| Strategy | Rel OK | Names OK | Meaning | Perfect | Added | p50 ms | p90 ms | Credits |")
    print("| :--- | :---: | :---: | :---: | :---: | :---: | ---: | ---: | ---: |")
    for arm in arms:
        s = all_summaries[arm]
        n = s["count"]
        print(
            f"| **{arm.upper()}** | {s['relation_ok_n']}/{n} | {s['names_ok_n']}/{n} | "
            f"{s['mean_meaning']} | {s['perfect_n']}/{n} | {s['added_content_n']}/{n} | "
            f"{s['p50_ms']} | {s['p90_ms']} | {s['credits_delta']} |"
        )

    end_usage = usage.summarize_usage(cfg.usage_path, starting_credits=cfg.starting_credits)
    OUT_JSON.write_text(
        json.dumps({"summaries": all_summaries, "items": all_rows, "usage": end_usage.format_line()}, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    print(f"\nSaved -> {OUT_JSON}")
    print("[USAGE]", end_usage.format_line())
    return 0


if __name__ == "__main__":
    from calls_translator.budget import credit_cap
    with credit_cap(3.00, "mt_strategy_ab"):
        raise SystemExit(asyncio.run(main()))
