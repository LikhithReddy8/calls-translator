"""M33: A/B 3 general prompt variants for Indic->Indic family relation words (no word lists in app code).

Filters app/evals/inlaw_pack.json to Indic->Indic relation items (including IL08/IL10/IL27
with Kannada 'ಅತ್ತಿಗೆ' -> Telugu/Hindi), runs mt_harness's LLM-as-judge rubric with --repeats 2
against HEAD (_system_prompt A_base) plus 3 GENERAL prompt variants (B/C/D) patched strictly
in memory, hard-stops at --credit-cap 1.90 (under the 2.00 cr cap), saves
app/evals/mt_m33_relation_ab.json, and writes app/evals/M33_REPORT.md.

Does NOT modify calls_translator/*.py.

Usage (from workspace root):
    set -a && . spikes/.env && set +a && python3 -u app/scripts/mt_m33_relation_ab.py
"""

from __future__ import annotations

import asyncio
import json
from pathlib import Path
import re
import sys
from typing import Any, Callable, Dict, List

import httpx

APP_DIR = Path(__file__).resolve().parent.parent
if str(APP_DIR) not in sys.path:
    sys.path.insert(0, str(APP_DIR))

from calls_translator import config, usage  # noqa: E402
from calls_translator.languages import get_language  # noqa: E402
from calls_translator.sarvam_client import StreamingLLMTranslator, TranslateClient  # noqa: E402
from scripts import mt_harness  # noqa: E402

EVALS_DIR = APP_DIR / "evals"
OUT_JSON = EVALS_DIR / "mt_m33_relation_ab.json"
OUT_MD = EVALS_DIR / "M33_REPORT.md"

REPEATS = 2
HARD_CAP_CREDITS = 1.90

# 15 core Indic->Indic relation items from inlaw_pack.json (covers ta<->hi, ta->pa, kn->te,
# te->kn, kn->hi including all 3 'ಅತ್ತಿಗೆ' items IL08/IL10/IL27, bn<->ml, gu->mr).
TARGET_IDS = {
    "IL01", "IL02", "IL03", "IL06", "IL08", "IL09", "IL10",
    "IL11", "IL13", "IL14", "IL15", "IL17", "IL22", "IL27", "IL29",
}

# Eval-only heuristic to spot phonetic leaks of source relation words in target output.
# (Strictly in eval script, never in app code!)
_TRANSLIT_LEAK_RX = re.compile(
    r"(अत्तिग|अत्त[ ,।?!]|ਅੱਥੇ|अत्तिगॆ|अत्तीगे|अत्तिगे|अत्थे|అత్తిగ|అత్తె)"
)

_ORIG_RULE2 = (
    "(2) Family relation words must keep the exact same relation (a daughter-in-law stays a "
    "daughter-in-law, never wife, granddaughter, aunt or mother-in-law); use the word a family "
    "in that language would normally say for that relation. "
)

_ORIG_RULE3_PREFIX = (
    "(3) Keep names of people, places, dishes and foods, and brands exactly — write them in "
)

_ORIG_SYS_PROMPT = StreamingLLMTranslator._system_prompt


def make_variant_prompt(variant: str) -> Callable:
    """Return a _system_prompt replacement patched in memory for one general rule variant."""
    def _patched(
        self,
        src_lang: str,
        tgt_lang: str,
        *,
        digit_hint: List[str] | None = None,
        unit_hint: List[str] | None = None,
        script_hint: str | None = None,
        speaker_gender: str | None = None,
    ) -> str:
        base = _ORIG_SYS_PROMPT(
            self, src_lang, tgt_lang,
            digit_hint=digit_hint, unit_hint=unit_hint,
            script_hint=script_hint, speaker_gender=speaker_gender,
        )
        if variant == "A_base":
            return base
        tgt_name = get_language(tgt_lang).name
        if variant == "B_no_translit_rel":
            new_r2 = (
                "(2) Family relation words are NOT proper names: never copy or transliterate the "
                "source relation word into the target script. Always replace it with the target "
                "language's own everyday spoken word for that exact same family relation "
                "(a daughter-in-law stays a daughter-in-law, never wife, granddaughter, aunt or mother-in-law). "
            )
            assert _ORIG_RULE2 in base
            return base.replace(_ORIG_RULE2, new_r2, 1)
        if variant == "C_silent_en_rel":
            new_r2 = (
                "(2) For any family relation word, silently identify its exact English family role first "
                "(do NOT output English or any reasoning), then write the target language's own everyday "
                "spoken word for that exact role — never copy or transliterate the source relation word "
                "into the target script, and never shift the relation (a daughter-in-law stays a "
                "daughter-in-law, never wife, granddaughter, aunt or mother-in-law). "
            )
            assert _ORIG_RULE2 in base
            return base.replace(_ORIG_RULE2, new_r2, 1)
        if variant == "D_contrast_rule3":
            new_r2 = (
                "(2) Family relation words must be translated into the target language's own everyday "
                "spoken kinship word for that exact same relation (a daughter-in-law stays a "
                "daughter-in-law, never wife, granddaughter, aunt or mother-in-law); NEVER transliterate "
                "a source-language relation word into the target script. "
            )
            orig_r3 = (
                f"(3) Keep names of people, places, dishes and foods, and brands exactly — write them in "
                f"{tgt_name} script, never translate or describe them (e.g. 'sarson da saag' stays "
                f"'sarson da saag', 'bisi bele bath' stays 'bisi bele bath'). "
            )
            new_r3 = (
                f"(3) Only names of people, places, dishes/foods, and brands should be transliterated into "
                f"{tgt_name} script (never translate or describe them, e.g. 'sarson da saag' stays "
                f"'sarson da saag', 'bisi bele bath' stays 'bisi bele bath'); this rule does NOT apply "
                f"to family relation words. "
            )
            assert _ORIG_RULE2 in base and orig_r3 in base
            return base.replace(_ORIG_RULE2, new_r2, 1).replace(orig_r3, new_r3, 1)
        raise ValueError(f"Unknown variant: {variant}")

    return _patched


def load_judge_cache(paths: List[Path]) -> Dict[tuple, dict]:
    cache: Dict[tuple, dict] = {}
    for p in paths:
        if not p.is_file():
            continue
        data = json.loads(p.read_text(encoding="utf-8"))
        for it in data.get("items", []):
            runs = it.get("runs") or [it]
            for r in runs:
                if r.get("tgt_text") and isinstance(r.get("judge"), dict) and not str(r["judge"].get("reason", "")).startswith("judge_"):
                    cache[(it["id"], r["tgt_text"])] = r["judge"]
    return cache


def p90(vals: List[float]) -> float:
    if not vals:
        return 0.0
    s = sorted(vals)
    return round(s[min(len(s) - 1, int(0.90 * len(s)))], 1)


async def run_variant(
    variant: str,
    items: List[dict],
    cfg: config.Settings,
    judge_cache: Dict[tuple, dict],
    start_cr: float,
) -> Dict[str, Any]:
    StreamingLLMTranslator._system_prompt = make_variant_prompt(variant)
    fallback_tr = TranslateClient(cfg)
    llm_tr = StreamingLLMTranslator(cfg, fallback_tr)
    llm_tr.protect_terms = False
    pacer = mt_harness._RatePacer(rpm=46.0)
    sem = asyncio.Semaphore(6)
    v_start = usage.summarize_usage(cfg.usage_path, starting_credits=cfg.starting_credits).today_credits
    cache_hits = 0
    results: Dict[str, dict] = {}

    def _guard() -> None:
        cur = usage.summarize_usage(cfg.usage_path, starting_credits=cfg.starting_credits).today_credits
        if (cur - start_cr) >= HARD_CAP_CREDITS:
            raise RuntimeError(f"HARD CAP reached ({cur - start_cr:.3f} >= {HARD_CAP_CREDITS:.2f})")

    async with httpx.AsyncClient(timeout=25.0) as judge_http:
        async def _run_item(item: dict) -> None:
            nonlocal cache_hits
            runs: List[dict] = []
            for ri in range(REPEATS):
                async with sem:
                    _guard()
                    await pacer.acquire()
                    tr_kwargs: Dict[str, Any] = {
                        "use_glossary": True,
                        "note": f"m33_{variant}:{item['id']}:r{ri+1}",
                    }
                    if item["speaker_gender"]:
                        tr_kwargs["speaker_gender"] = item["speaker_gender"]
                    tgt_text, tr_ms, tr_notes = await llm_tr.translate(
                        item["src_text"], item["src_lang"], item["tgt_lang"], **tr_kwargs
                    )
                    ck = (item["id"], tgt_text)
                    if ck in judge_cache:
                        judge = judge_cache[ck]
                        cache_hits += 1
                    else:
                        _guard()
                        judge = await mt_harness.judge_translation(judge_http, cfg, pacer, item, tgt_text)
                        if not str(judge.get("reason", "")).startswith("judge_"):
                            judge_cache[ck] = judge
                    runs.append({
                        "repeat": ri + 1,
                        "tgt_text": tgt_text,
                        "tr_ms": round(tr_ms, 1),
                        "tr_notes": tr_notes,
                        "translit_leak": bool(_TRANSLIT_LEAK_RX.search(tgt_text)),
                        "judge": judge,
                    })
            results[item["id"]] = {**item, "runs": runs, "tgt_text": runs[0]["tgt_text"], "tr_ms": runs[0]["tr_ms"], "judge": runs[0]["judge"]}

        try:
            await asyncio.gather(*(_run_item(it) for it in items))
        finally:
            await llm_tr.close()
            await fallback_tr.close()

    rows = [results[it["id"]] for it in items]
    v_end = usage.summarize_usage(cfg.usage_path, starting_credits=cfg.starting_credits).today_credits
    agg = mt_harness.compute_repeat_agg(rows, REPEATS, v_end - v_start, variant)
    all_lats = [r["tr_ms"] for it in rows for r in it["runs"] if r["tr_ms"] > 0]
    agg["p90_ms"] = p90(all_lats)
    agg["translit_leak_per_rep"] = [
        sum(1 for it in rows if it["runs"][ri]["translit_leak"]) for ri in range(REPEATS)
    ]
    agg["translit_leak_mean"] = round(sum(agg["translit_leak_per_rep"]) / REPEATS, 2)
    agg["judge_cache_hits"] = cache_hits
    print(
        f"[{variant}] rel={agg['relation_ok_n']}/{len(rows)} "
        f"mean={agg['mean_meaning']} add={agg['added_content_n']} "
        f"names={agg['names_ok_n']} resp={agg['respect_ok_n']} "
        f"perf={agg['perfect_5_n']} leak={agg['translit_leak_mean']} "
        f"p50/p90={agg['p50_ms']}/{agg['p90_ms']}ms "
        f"cr={agg['credits_delta']:.4f} (cache {cache_hits}/{len(rows)*REPEATS})",
        flush=True,
    )
    return {"summary": agg, "items": rows}


def write_markdown_report(data: Dict[str, Any], out_md: Path) -> None:
    variants = data["variants"]
    n = len(data["target_ids"])
    lines = [
        "# M33 — Indic→Indic Relation Word Prompt A/B",
        "",
        f"- **Items:** {n} Indic→Indic relation items from `evals/inlaw_pack.json` (`{', '.join(sorted(data['target_ids']))}`)",
        f"- **Repeats:** {REPEATS} per variant (mean, min–max shown where noisy)",
        "- **Protect terms:** `False` (LLM sees raw words)",
        f"- **Credits spent:** `{data['total_credits_delta']:.4f}` cr (hard cap `2.00` cr)",
        "- **No word lists** in app code; `calls_translator/*.py` untouched.",
        "",
        "## Comparison Table",
        "",
        "| Variant | Relation OK | Meaning (1–5) | Added (bad) | Names OK | Respect OK | Gender OK | Plain OK | Perfect | Translit leak | p50 / p90 ms | Credits |",
        "| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |",
    ]
    for name, v in variants.items():
        s = v["summary"]
        def _mr(k):
            r = s["metric_ranges"][k]
            return f"{r['mean']}" if r["min"] == r["max"] else f"{r['mean']} ({r['min']}–{r['max']})"
        lines.append(
            f"| `{name}` | **{_mr('relation_ok_n')}/{n}** | {_mr('mean_meaning')} | {_mr('added_content_n')} | "
            f"{_mr('names_ok_n')}/{n} | {_mr('respect_ok_n')}/{n} | {_mr('gender_ok_n')}/{n} | {_mr('plain_words_n')}/{n} | "
            f"{_mr('perfect_5_n')}/{n} | {s['translit_leak_mean']} | {s['p50_ms']} / {s['p90_ms']} | {s['credits_delta']:.3f} |"
        )

    lines.extend(["", "## Key Transliteration Spot-Checks (`IL27`, `IL08`, `IL10`, `IL01`, `IL22`)", ""])
    for iid in ["IL27", "IL08", "IL10", "IL01", "IL22"]:
        if iid not in data["target_ids"]:
            continue
        base_item = next(it for it in variants["A_base"]["items"] if it["id"] == iid)
        lines.append(f"### {iid} (`{base_item['src_lang']} -> {base_item['tgt_lang']}`)")
        lines.append(f"- SRC: `{base_item['src_text']}`")
        for vname, v in variants.items():
            it = next(x for x in v["items"] if x["id"] == iid)
            outs = " | ".join(
                f"r{r['repeat']}: `{r['tgt_text']}` (rel={r['judge']['relation_ok']}, add={r['judge']['added_content']}, leak={r['translit_leak']})"
                for r in it["runs"]
            )
            lines.append(f"- `{vname}`: {outs}")
        lines.append("")

    out_md.write_text("\n".join(lines).rstrip() + "\n", encoding="utf-8")


async def main() -> int:
    cfg = config.Settings.from_env()
    assert cfg.sarvam_api_key, "SARVAM_API_KEY not set"
    all_items = mt_harness.load_items()
    items = [it for it in all_items if it["id"] in TARGET_IDS]
    print(f"Loaded {len(items)} Indic->Indic relation items × {REPEATS} repeats × 4 variants", flush=True)

    judge_cache = load_judge_cache([
        EVALS_DIR / "mt_harness_base_r3.json",
        EVALS_DIR / "mt_harness_routed_v2.json",
        EVALS_DIR / "mt_harness_ph_off.json",
    ])
    print(f"Seeded {len(judge_cache)} prior judge verdicts from local reports", flush=True)

    start_cr = usage.summarize_usage(cfg.usage_path, starting_credits=cfg.starting_credits).today_credits
    variants_out: Dict[str, Any] = {}
    for vname in ("A_base", "B_no_translit_rel", "C_silent_en_rel", "D_contrast_rule3"):
        variants_out[vname] = await run_variant(vname, items, cfg, judge_cache, start_cr)

    end_usage = usage.summarize_usage(cfg.usage_path, starting_credits=cfg.starting_credits)
    total_delta = round(end_usage.today_credits - start_cr, 4)

    payload = {
        "target_ids": sorted(TARGET_IDS),
        "repeats": REPEATS,
        "total_credits_delta": total_delta,
        "usage_line": end_usage.format_line(),
        "variants": variants_out,
    }
    OUT_JSON.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    write_markdown_report(payload, OUT_MD)
    print(f"\nSaved -> {OUT_JSON} and {OUT_MD}")
    print(f"Total credits delta: {total_delta:.4f} (cap 2.00)")
    print("[USAGE]", end_usage.format_line())
    return 0


if __name__ == "__main__":
    from calls_translator.budget import credit_cap
    with credit_cap(HARD_CAP_CREDITS, "mt_m33_relation_ab"):
        raise SystemExit(asyncio.run(main()))
