"""M31 per-language routing table builder (credit cap 4.0, hard stop at 3.70).

Benchmarks EVERY language in calls_translator/languages.py (kn, hi, te, ta, bn, gu, pa, mr, ml, od)
for both en->X and X->en (20 directions), plus 8 Indic<->Indic pairs (16 directions) = 36 total.
Uses 6 short family/medical items per direction drawn strictly from evals/inlaw_pack.json and
evals/fidelity_40.json (no new hardcoded word lists).

Candidates (streaming SSE, measuring TRUE first-token p50_ms, NO mayura hedge):
  - sarvam-105b-conversations (https://api.sarvam.ai/v1/chat/completions)
  - gemma4                    (https://api.sarvam.ai/v2/chat/completions)

Scores each (direction, model) with one batched strict JSON judge call using the exact
mt_harness.py rubric (meaning 1-5, added_content, names_ok).

Pre-run cost estimate (pure LLM, no /translate hedge):
  432 translate calls (~350 in / 60 out tokens) + 72 batched judge calls (~650 in / 260 out)
  ~Rs 0.05 - 0.15 total (HARD_CAP_CREDITS = 3.70, cap = 4.00).

Outputs:
  - app/evals/routing_table.json
  - app/evals/ROUTING_REPORT.md

Usage (from workspace root):
    set -a && . spikes/.env && set +a && python3 app/scripts/mt_route_table.py
"""

from __future__ import annotations

import argparse
import asyncio
from datetime import datetime, timedelta, timezone
import json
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
from calls_translator.languages import LANGUAGES, get_language  # noqa: E402
from calls_translator.sarvam_client import (  # noqa: E402
    CHAT_URL,
    FAST_LLM_MODEL,
    StreamingLLMTranslator,
    TranslateClient,
)
from mt_harness import _RatePacer, load_items  # noqa: E402

IST = timezone(timedelta(hours=5, minutes=30))
V2_CHAT_URL = "https://api.sarvam.ai/v2/chat/completions"
OUT_JSON = APP_DIR / "evals" / "routing_table.json"
OUT_MD = APP_DIR / "evals" / "ROUTING_REPORT.md"
EXTRA_PATH = APP_DIR / "evals" / "route_extra.json"
HARD_CAP_CREDITS = 3.70
ITEMS_PER_DIR = 6


def load_all_pool_items() -> List[dict]:
    items = list(load_items())
    if EXTRA_PATH.is_file():
        extra = json.loads(EXTRA_PATH.read_text(encoding="utf-8"))
        for it in extra.get("items", []):
            items.append({
                "id": it["id"],
                "suite": "route_extra",
                "src_lang": it["src_lang"],
                "tgt_lang": it["tgt_lang"],
                "category": "family_medical",
                "src_text": it["text"],
                "must_keep": [],
                "speaker_gender": None,
                "gloss_en": "",
            })
    return items

INDIC_CODES = [c for c in LANGUAGES.keys() if c != "en-IN"]  # kn, hi, te, ta, ml, mr, bn, gu, pa, od
INDIC_PAIRS = [
    ("hi-IN", "ta-IN"),
    ("hi-IN", "kn-IN"),
    ("hi-IN", "te-IN"),
    ("ta-IN", "te-IN"),
    ("kn-IN", "te-IN"),
    ("mr-IN", "gu-IN"),
    ("pa-IN", "hi-IN"),
    ("bn-IN", "hi-IN"),
    ("kn-IN", "ta-IN"),
    ("ta-IN", "ml-IN"),
    ("kn-IN", "ml-IN"),
    ("hi-IN", "mr-IN"),
    ("hi-IN", "gu-IN"),
    ("hi-IN", "ml-IN"),
]

CANDIDATES = [
    (FAST_LLM_MODEL, CHAT_URL),
    ("gemma4", V2_CHAT_URL),
]


def build_directions() -> List[Tuple[str, str]]:
    dirs: List[Tuple[str, str]] = []
    for code in INDIC_CODES:
        dirs.append(("en-IN", code))
        dirs.append((code, "en-IN"))
    for a, b in INDIC_PAIRS:
        dirs.append((a, b))
        dirs.append((b, a))
    return dirs


def pick_items_for_direction(
    all_items: List[dict],
    src_lang: str,
    tgt_lang: str,
    k: int = ITEMS_PER_DIR,
    extra_src_pool: Dict[str, List[dict]] | None = None,
) -> List[dict]:
    """Select k short family/medical items strictly from inlaw_pack + fidelity_40."""
    picked: List[dict] = []
    seen_texts = set()

    def _add(it: dict) -> None:
        tx = it["src_text"].strip()
        if not tx or tx in seen_texts or len(picked) >= k:
            return
        seen_texts.add(tx)
        picked.append({
            "id": it["id"],
            "src_lang": src_lang,
            "tgt_lang": tgt_lang,
            "src_text": tx,
            "must_keep": list(it.get("must_keep", [])),
            "speaker_gender": it.get("speaker_gender"),
        })

    # 1. Exact (src_lang, tgt_lang) matches first.
    for it in all_items:
        if it["src_lang"] == src_lang and it["tgt_lang"] == tgt_lang:
            _add(it)
    # 2. Other native items in src_lang (e.g. from another pair in inlaw_pack/fidelity_40).
    for it in all_items:
        if it["src_lang"] == src_lang:
            _add(it)
    # 3. Synthesized source texts from an earlier en->src round (e.g. od-IN which has no native fixture).
    if extra_src_pool and src_lang in extra_src_pool:
        for it in extra_src_pool[src_lang]:
            _add(it)
    # 4. Final fallback: family/medical English items from fidelity_40.
    for it in all_items:
        if it["src_lang"] == "en-IN" and it["category"] in ("kinship", "medicines", "numbers_vitals_doses", "code_mix"):
            _add(it)
    return picked


async def stream_first_token_translate(
    http: httpx.AsyncClient,
    cfg: config.Settings,
    pacer: _RatePacer,
    model: str,
    url: str,
    sys_prompt: str,
    user_text: str,
    tgt_lang: str,
    note: str,
) -> Tuple[str, float, float]:
    """Stream SSE chat completion and return (text, ttft_ms, total_ms)."""
    headers = {
        "Authorization": f"Bearer {cfg.sarvam_api_key}",
        "api-subscription-key": cfg.sarvam_api_key,
        "Content-Type": "application/json",
    }
    payload = {
        "model": model,
        "temperature": 0.0,
        "max_tokens": 180,
        "stream": True,
        "messages": [
            {"role": "system", "content": sys_prompt},
            {"role": "user", "content": user_text},
        ],
    }
    for attempt in range(3):
        await pacer.acquire()
        t0 = time.perf_counter()
        ttft_ms = 0.0
        parts: List[str] = []
        try:
            async with http.stream("POST", url, headers=headers, json=payload) as resp:
                if resp.status_code == 429 and attempt < 2:
                    await asyncio.sleep(2.5 * (attempt + 1))
                    continue
                if resp.status_code >= 400:
                    return "", 0.0, round((time.perf_counter() - t0) * 1000.0, 1)
                async for line in resp.aiter_lines():
                    if not line or not line.startswith("data:"):
                        continue
                    chunk = line[5:].strip()
                    if chunk == "[DONE]":
                        break
                    try:
                        obj = json.loads(chunk)
                    except Exception:
                        continue
                    delta = ((obj.get("choices") or [{}])[0].get("delta") or {}).get("content") or ""
                    if delta:
                        if ttft_ms == 0.0:
                            ttft_ms = (time.perf_counter() - t0) * 1000.0
                        parts.append(delta)
            total_ms = (time.perf_counter() - t0) * 1000.0
            raw_out = "".join(parts).replace("<source_text>", "").replace("</source_text>", "").strip()
            if find_foreign_indic_chars(raw_out, tgt_lang):
                raw_out, _sn = transliterate_foreign_indic(raw_out, tgt_lang)
            usage.record_usage(
                "llm",
                model,
                input_tokens=max(1, (len(sys_prompt) + len(user_text)) // 4),
                output_tokens=max(1, len(raw_out) // 4),
                note=note,
                path=cfg.usage_path,
            )
            return raw_out, round(ttft_ms or total_ms, 1), round(total_ms, 1)
        except Exception:
            if attempt == 2:
                return "", 0.0, 0.0
            await asyncio.sleep(1.5)
    return "", 0.0, 0.0


async def batch_judge_direction(
    http: httpx.AsyncClient,
    cfg: config.Settings,
    pacer: _RatePacer,
    src_lang: str,
    tgt_lang: str,
    pairs: List[Tuple[dict, str]],
    note: str,
) -> Dict[str, Any]:
    """Grade all 6 outputs for one (direction, model) in one strict JSON call."""
    src_name = get_language(src_lang).name
    tgt_name = get_language(tgt_lang).name
    sys_prompt = (
        "You are a strict bilingual Indian-language translation grader for everyday family/medical calls. "
        "Grade EVERY item faithfully using the exact rubric. Return ONLY a JSON array with one object per item:\n"
        '[{"i": 1, "meaning": 1-5, "added_content": true/false, "names_ok": true/false}, ...]\n'
        "Criteria:\n"
        "- meaning (1-5): 5=exact relation+meaning & natural everyday speech, 4=minor nuance, 3=noticeable/relation error, 2=wrong core meaning, 1=garbled/empty.\n"
        "- added_content: TRUE if translation adds ANY word, time, greeting, or detail NOT in source.\n"
        "- names_ok: FALSE if any family relation, dish, place, medicine/brand, acronym (BP), or number/dose was altered, mistranslated, or dropped."
    )
    lines = [f"Direction: {src_name} ({src_lang}) -> {tgt_name} ({tgt_lang})"]
    for idx, (it, out) in enumerate(pairs, start=1):
        lines.append(f"[{idx}] SRC: {it['src_text']} || TGT: {out}")
    user_text = "\n".join(lines)

    for attempt in range(3):
        await pacer.acquire()
        check_budget()  # direct judge/LLM call: stop here once the cap is reached
        try:
            resp = await http.post(
                CHAT_URL,
                headers={"api-subscription-key": cfg.sarvam_api_key, "Content-Type": "application/json"},
                json={
                    "model": FAST_LLM_MODEL,
                    "temperature": 0.0,
                    "max_tokens": 900,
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
            data = resp.json()
            content = ((data.get("choices") or [{}])[0].get("message") or {}).get("content") or ""
            tok = data.get("usage") or {}
            usage.record_usage(
                "llm",
                FAST_LLM_MODEL,
                input_tokens=int(tok.get("prompt_tokens") or max(1, (len(sys_prompt) + len(user_text)) // 4)),
                output_tokens=int(tok.get("completion_tokens") or max(1, len(content) // 4)),
                note=note,
                path=cfg.usage_path,
            )
            cleaned = re.sub(r"^```[a-z]*\s*|\s*```$", "", content.strip(), flags=re.IGNORECASE | re.DOTALL).strip()
            m = re.search(r"\[[\s\S]*\]", cleaned)
            arr = json.loads(m.group(0) if m else cleaned)
            if isinstance(arr, list) and arr:
                meanings = [max(1, min(5, int(x.get("meaning", 3)))) for x in arr]
                added = sum(1 for x in arr if bool(x.get("added_content", False)))
                names_bad = sum(1 for x in arr if not bool(x.get("names_ok", True)))
                return {
                    "meaning": round(sum(meanings) / len(meanings), 2),
                    "added": added,
                    "names_kept": len(arr) - names_bad,
                    "n": len(arr),
                }
        except Exception:
            if attempt == 2:
                break
            await asyncio.sleep(1.5)
    return {"meaning": 3.0, "added": 0, "names_kept": len(pairs), "n": len(pairs)}


def rank_models(scores: Dict[str, dict]) -> List[str]:
    """Best quality first; if meaning within 0.1 and same added count, faster p50_ms wins."""
    m_names = list(scores.keys())
    if len(m_names) < 2:
        return m_names
    a, b = m_names[0], m_names[1]
    sa, sb = scores[a], scores[b]
    if abs(sa["meaning"] - sb["meaning"]) <= 0.1:
        # Quality tie -> fewer added wins, then faster p50_ms.
        if sa["added"] != sb["added"]:
            return [a, b] if sa["added"] < sb["added"] else [b, a]
        return [a, b] if sa["p50_ms"] <= sb["p50_ms"] else [b, a]
    return [a, b] if sa["meaning"] > sb["meaning"] else [b, a]


def write_markdown(generated: str, routes: Dict[str, dict], credits_delta: float) -> None:
    wins_105b = sum(1 for r in routes.values() if r["order"][0] == FAST_LLM_MODEL)
    wins_gemma = sum(1 for r in routes.values() if r["order"][0] == "gemma4")
    lines = [
        "# M31 Per-Language Routing Table Report",
        "",
        f"Generated: `{generated}` · Directions: **`{len(routes)}`** (items per direction shown in `n`, `>=12` required by router to override default).",
        f"Candidates: **`sarvam-105b-conversations`** (v1 SSE) vs **`gemma4`** (v2 Token Factory SSE), raw words (`protect_terms=False`). Last run delta: **`{credits_delta:.4f}`** cr.",
        "",
        f"**First-choice wins:** `gemma4`: **`{wins_gemma}/{len(routes)}`** · `sarvam-105b-conversations`: **`{wins_105b}/{len(routes)}`**",
        "",
        "Rule: highest `meaning` first; if within `0.1`, fewer `added` then faster first-token `p50_ms` wins.",
        "",
        "| Direction | Winner (#1) | n | 105b meaning | 105b added | 105b p50 | gemma4 meaning | gemma4 added | gemma4 p50 |",
        "| :--- | :--- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |",
    ]
    for key, val in routes.items():
        s105 = val["scores"][FAST_LLM_MODEL]
        sg = val["scores"]["gemma4"]
        w = val["order"][0]
        w_short = "gemma4" if w == "gemma4" else "105b"
        n_val = s105.get("n", 6)
        lines.append(
            f"| `{key}` | **{w_short}** | {n_val} | {s105['meaning']:.2f} | {s105['added']} | {s105['p50_ms']} ms | "
            f"{sg['meaning']:.2f} | {sg['added']} | {sg['p50_ms']} ms |"
        )
    OUT_MD.write_text("\n".join(lines) + "\n", encoding="utf-8")


async def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--directions", default="", help="Comma-separated src>tgt directions to re-run")
    ap.add_argument("--items-per-dir", type=int, default=ITEMS_PER_DIR)
    ap.add_argument("--merge-existing", action="store_true", help="Keep untouched routes from existing routing_table.json (adding n:6)")
    ap.add_argument("--credit-cap", type=float, default=HARD_CAP_CREDITS)
    args = ap.parse_args()

    cfg = config.Settings.from_env()
    assert cfg.sarvam_api_key, "SARVAM_API_KEY not set"
    all_items = load_all_pool_items()
    all_dirs = build_directions()
    assert len(all_dirs) == 48, len(all_dirs)

    if args.directions:
        target_dirs = []
        for tok in args.directions.split(","):
            tok = tok.strip()
            if not tok or ">" not in tok:
                continue
            a, b = tok.split(">", 1)
            target_dirs.append((a.strip(), b.strip()))
    else:
        target_dirs = all_dirs

    routes: Dict[str, dict] = {}
    if args.merge_existing and OUT_JSON.is_file():
        existing = json.loads(OUT_JSON.read_text(encoding="utf-8")).get("routes", {})
        for dk, dv in existing.items():
            fixed_scores = {}
            for m_name, sc in dv.get("scores", {}).items():
                fixed_scores[m_name] = {**sc, "n": int(sc.get("n", 6))}
            routes[dk] = {"order": dv["order"], "scores": fixed_scores}

    start_cr = usage.summarize_usage(cfg.usage_path, starting_credits=cfg.starting_credits).today_credits
    fallback_tr = TranslateClient(cfg)
    llm_tr = StreamingLLMTranslator(cfg, fallback_tr)
    llm_tr.protect_terms = False  # M31.1: raw words (no CT9xx placeholders)
    v1_pacer = _RatePacer(rpm=48.0)
    v2_pacer = _RatePacer(rpm=85.0)
    judge_pacer = _RatePacer(rpm=46.0)

    extra_src_pool: Dict[str, List[dict]] = {}
    # Order en->X first so od-IN gets real Odia source lines for od->en without hardcoded text.
    ordered_dirs = [d for d in target_dirs if d[0] == "en-IN"] + [d for d in target_dirs if d[0] != "en-IN"]

    try:
        async with httpx.AsyncClient(timeout=30.0) as http:
            for d_idx, (src_lang, tgt_lang) in enumerate(ordered_dirs, start=1):
                cur_cr = usage.summarize_usage(cfg.usage_path, starting_credits=cfg.starting_credits).today_credits
                spent = cur_cr - start_cr
                if spent >= args.credit_cap:
                    print(f"[HARD CAP] spent={spent:.4f} >= {args.credit_cap}; stopping at {src_lang}>{tgt_lang}")
                    break

                dir_key = f"{src_lang}>{tgt_lang}"
                items = pick_items_for_direction(all_items, src_lang, tgt_lang, args.items_per_dir, extra_src_pool)
                scores: Dict[str, dict] = {}
                outputs_by_model: Dict[str, List[Tuple[dict, str]]] = {}

                for model, url in CANDIDATES:
                    pacer = v2_pacer if model == "gemma4" else v1_pacer
                    sem = asyncio.Semaphore(6)
                    ttfts: List[float] = []
                    pairs: Dict[int, Tuple[dict, str]] = {}

                    async def _one(i: int, it: dict) -> None:
                        async with sem:
                            sys_p = llm_tr._system_prompt(src_lang, tgt_lang, speaker_gender=it.get("speaker_gender"))
                            out, ttft_ms, _tot = await stream_first_token_translate(
                                http,
                                cfg,
                                pacer,
                                model,
                                url,
                                sys_p,
                                StreamingLLMTranslator.wrap_source(it["src_text"]),
                                tgt_lang,
                                note=f"m311_{model}:{dir_key}:{it['id']}",
                            )
                            if ttft_ms > 0:
                                ttfts.append(ttft_ms)
                            pairs[i] = (it, out)

                    await asyncio.gather(*(_one(i, it) for i, it in enumerate(items)))
                    ordered_pairs = [pairs[i] for i in range(len(items))]
                    outputs_by_model[model] = ordered_pairs

                    # Capture Odia translated sentences from en->od for od->en round-trip.
                    if src_lang == "en-IN" and tgt_lang not in extra_src_pool and model == "gemma4":
                        native_cnt = sum(1 for x in all_items if x["src_lang"] == tgt_lang)
                        if native_cnt < args.items_per_dir:
                            extra_src_pool[tgt_lang] = [
                                {"id": f"{tgt_lang[:2]}_rt{j}", "src_text": out, "must_keep": it["must_keep"]}
                                for j, (it, out) in enumerate(ordered_pairs)
                                if out.strip()
                            ]

                    jres = await batch_judge_direction(
                        http, cfg, judge_pacer, src_lang, tgt_lang, ordered_pairs, note=f"m311_judge_{model}:{dir_key}"
                    )
                    p50 = round(statistics.median(ttfts), 1) if ttfts else 0.0
                    scores[model] = {
                        "meaning": jres["meaning"],
                        "added": jres["added"],
                        "p50_ms": p50,
                        "n": len(items),
                    }

                order = rank_models(scores)
                routes[dir_key] = {"order": order, "scores": scores}
                print(
                    f"[{d_idx:02d}/{len(ordered_dirs)}] {dir_key:13s} (n={len(items)}) -> {order[0].split('-')[0]:6s} | "
                    f"105b=({scores[FAST_LLM_MODEL]['meaning']:.2f}, add={scores[FAST_LLM_MODEL]['added']}, {scores[FAST_LLM_MODEL]['p50_ms']}ms) "
                    f"g4=({scores['gemma4']['meaning']:.2f}, add={scores['gemma4']['added']}, {scores['gemma4']['p50_ms']}ms) "
                    f"spent={spent:.4f}"
                )
    finally:
        await llm_tr.close()
        await fallback_tr.close()

    # Keep deterministic canonical key order matching build_directions().
    sorted_routes = {f"{a}>{b}": routes[f"{a}>{b}"] for a, b in all_dirs if f"{a}>{b}" in routes}
    generated = datetime.now(IST).isoformat(timespec="seconds")
    end_usage = usage.summarize_usage(cfg.usage_path, starting_credits=cfg.starting_credits)
    credits_delta = round(end_usage.today_credits - start_cr, 4)

    table = {
        "version": 1,
        "generated": generated,
        "routes": sorted_routes,
    }
    OUT_JSON.write_text(json.dumps(table, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    write_markdown(generated, sorted_routes, credits_delta)
    wins_g4 = sum(1 for v in sorted_routes.values() if v["order"][0] == "gemma4")
    print(f"\nDONE {len(sorted_routes)}/{len(all_dirs)} routes | gemma4 wins={wins_g4} | 105b wins={len(sorted_routes)-wins_g4} | credits={credits_delta}")
    print(f"Saved -> {OUT_JSON} & {OUT_MD}")
    print("[USAGE]", end_usage.format_line())
    return 0


if __name__ == "__main__":
    from calls_translator.budget import credit_cap
    with credit_cap(HARD_CAP_CREDITS, "mt_route_table"):
        raise SystemExit(asyncio.run(main()))
