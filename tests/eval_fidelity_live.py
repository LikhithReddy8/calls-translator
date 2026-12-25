"""M11 live 40-utterance fidelity evaluation (strictly capped at 60 live API calls).

Tests exact-number preservation %, medicine/term preservation %, kinship preservation %,
latency p50/p95, and number-guard retry rescues on the real StreamingLLMTranslator
pipeline (sarvam-105b-conversations + glossary + number guard).

Run from workspace root:
    set -a && . spikes/.env && set +a && python3 app/tests/eval_fidelity_live.py
"""

from __future__ import annotations

import asyncio
import json
from pathlib import Path
import statistics
import sys
import time

APP_DIR = Path(__file__).resolve().parent.parent
if str(APP_DIR) not in sys.path:
    sys.path.insert(0, str(APP_DIR))

from calls_translator import config, glossary, usage  # noqa: E402
from calls_translator.sarvam_client import StreamingLLMTranslator, TranslateClient  # noqa: E402

DATASET_PATH = APP_DIR / "evals" / "fidelity_40.json"
REPORT_PATH = APP_DIR / "evals" / "fidelity_report.json"
MAX_LIVE_CALLS = 60


def _pct(num: int, den: int) -> float:
    return round((100.0 * num / den), 1) if den else 100.0


def _p95(vals: list[float]) -> float:
    if not vals:
        return 0.0
    s = sorted(vals)
    idx = min(len(s) - 1, max(0, round(0.95 * (len(s) - 1))))
    return round(s[idx], 1)


async def main() -> int:
    env_file = APP_DIR.parent / "spikes" / ".env"
    if env_file.is_file():
        config.load_dotenv(env_file)
    cfg = config.Settings.from_env(env_file)
    if not cfg.sarvam_api_key:
        print("ERROR: SARVAM_API_KEY not set")
        return 2

    items = json.loads(DATASET_PATH.read_text(encoding="utf-8"))
    assert len(items) == 40, f"Expected 40 utterances, got {len(items)}"

    fallback = TranslateClient(cfg)
    llm = StreamingLLMTranslator(cfg, fallback)

    # Hard call budget guard (counts primary + any number-guard retry calls).
    call_count = 0
    orig_stream = llm.stream_clauses

    async def budgeted_stream(*args, **kwargs):
        nonlocal call_count
        if call_count >= MAX_LIVE_CALLS:
            raise RuntimeError(f"Hard live call cap ({MAX_LIVE_CALLS}) reached")
        call_count += 1
        return await orig_stream(*args, **kwargs)

    llm.stream_clauses = budgeted_stream  # type: ignore[method-assign]

    results = []
    try:
        for item in items:
            uid = item["id"]
            src_lang = item["src_lang"]
            tgt_lang = item["tgt_lang"]
            text = item["text"]
            cat = item["category"]
            must_keep = item.get("must_keep", [])

            t0 = time.perf_counter()
            # Measure baseline (no number-guard retry) separately? No — to stay <=60 calls,
            # run stream_clauses once as baseline, then only retry via _apply_number_guard if digits mismatch!
            collected: list[str] = []

            async def _on_c(clause: str, _ms: float) -> None:
                collected.append(clause)

            base_out, first_ms, total_ms, notes = await llm.stream_clauses(
                text, src_lang, tgt_lang, on_clause=_on_c, use_glossary=True, note=f"m11:{uid}"
            )
            base_check = glossary.check_number_preservation(text, base_out)
            final_out = base_out
            final_notes = list(notes)
            retried = False
            if not base_check.ok and base_check.src_digits and call_count < MAX_LIVE_CALLS:
                retried = True
                final_out, _gms, final_notes = await llm._apply_number_guard(
                    text, src_lang, tgt_lang, base_out, first_ms, notes, use_glossary=True, note=f"m11:{uid}"
                )
            wall_ms = round((time.perf_counter() - t0) * 1000.0, 1)
            final_check = glossary.check_number_preservation(text, final_out)
            caption_text, cap_notes, _ = glossary.format_caption_with_number_guard(text, final_out)
            caption_check = glossary.check_number_preservation(text, caption_text)

            # Term preservation (case-insensitive substring after digit normalization)
            norm_out = glossary.normalize_digits(final_out).lower()
            missing_terms = [tok for tok in must_keep if tok.lower() not in norm_out]

            row = {
                "id": uid,
                "category": cat,
                "src_lang": src_lang,
                "tgt_lang": tgt_lang,
                "text": text,
                "baseline_out": base_out,
                "final_out": final_out,
                "caption_out": caption_text,
                "base_num_ok": base_check.ok,
                "final_num_ok": final_check.ok,
                "caption_num_ok": caption_check.ok,
                "has_src_digits": bool(base_check.src_digits),
                "retried": retried,
                "missing_terms": missing_terms,
                "first_clause_ms": round(first_ms, 1),
                "total_ms": round(total_ms, 1),
                "wall_ms": wall_ms,
                "notes": final_notes + cap_notes,
                "meaning_score": None,  # filled after manual review
            }
            results.append(row)
            status = "OK" if (final_check.ok and not missing_terms) else "WARN"
            print(f"[{uid}] {status:4s} {src_lang}->{tgt_lang} num={base_check.ok}->{final_check.ok} retry={retried} {round(first_ms)}ms | {final_out}")
            # Gentle pacing so we never trip RPM limits (50/min LLM)
            await asyncio.sleep(1.3)
    finally:
        await llm.close()
        await fallback.close()

    num_items = [r for r in results if r["has_src_digits"]]
    term_items = [r for r in results if any(t for t in items[results.index(r)].get("must_keep", []))]
    by_cat: dict[str, dict] = {}
    for r in results:
        c = by_cat.setdefault(r["category"], {"count": 0, "num_items": 0, "base_num_ok": 0, "final_num_ok": 0, "term_ok": 0, "ms": []})
        c["count"] += 1
        c["ms"].append(r["first_clause_ms"])
        if r["has_src_digits"]:
            c["num_items"] += 1
            c["base_num_ok"] += int(r["base_num_ok"])
            c["final_num_ok"] += int(r["final_num_ok"])
        if not r["missing_terms"]:
            c["term_ok"] += 1

    all_first_ms = [r["first_clause_ms"] for r in results]
    en_to_in = [r["first_clause_ms"] for r in results if r["src_lang"] == "en-IN"]
    in_to_en = [r["first_clause_ms"] for r in results if r["tgt_lang"] == "en-IN"]

    summary = {
        "total_utterances": len(results),
        "live_llm_calls_used": call_count,
        "max_live_calls": MAX_LIVE_CALLS,
        "items_with_digits": len(num_items),
        "baseline_number_pct": _pct(sum(int(r["base_num_ok"]) for r in num_items), len(num_items)),
        "after_retry_number_pct": _pct(sum(int(r["final_num_ok"]) for r in num_items), len(num_items)),
        "after_caption_guard_number_pct": _pct(sum(int(r["caption_num_ok"]) for r in num_items), len(num_items)),
        "retried_count": sum(int(r["retried"]) for r in results),
        "rescued_by_retry": sum(int(r["retried"] and (not r["base_num_ok"]) and r["final_num_ok"]) for r in results),
        "must_keep_all_present_pct": _pct(sum(int(not r["missing_terms"]) for r in results), len(results)),
        "first_clause_p50_ms": round(statistics.median(all_first_ms), 1),
        "first_clause_p95_ms": _p95(all_first_ms),
        "en_to_indic_p50_ms": round(statistics.median(en_to_in), 1) if en_to_in else 0.0,
        "indic_to_en_p50_ms": round(statistics.median(in_to_en), 1) if in_to_en else 0.0,
        "by_category": {
            k: {
                "count": v["count"],
                "num_items": v["num_items"],
                "base_num_pct": _pct(v["base_num_ok"], v["num_items"]),
                "final_num_pct": _pct(v["final_num_ok"], v["num_items"]),
                "term_ok_pct": _pct(v["term_ok"], v["count"]),
                "p50_ms": round(statistics.median(v["ms"]), 1),
            }
            for k, v in by_cat.items()
        },
        "usage": usage.summarize_usage(cfg.usage_path).format_line(),
    }

    report = {"summary": summary, "results": results}
    REPORT_PATH.write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
    print("\n=== SUMMARY ===")
    print(json.dumps(summary, indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
