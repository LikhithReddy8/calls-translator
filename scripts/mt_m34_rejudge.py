"""M34: Re-judge base_r3 and rule2b_r2 inlaw outputs with gloss_en + expected_relation_en.

ZERO new translations — judge calls only! Dedupes identical (id, tgt_text) across both files
and all repeats so spend stays far below the 1.50 cr hard cap (hard stop at 1.40 cr).

Outputs:
  - app/evals/mt_harness_base_r3_rejudged.json
  - app/evals/mt_harness_rule2b_r2_rejudged.json
  - app/evals/M34_REPORT.md

Usage (from workspace root):
    set -a && . spikes/.env && set +a && python3 -u app/scripts/mt_m34_rejudge.py
"""

from __future__ import annotations

import asyncio
import copy
import json
from pathlib import Path
import sys
from typing import Any, Dict, List, Tuple

import httpx

APP_DIR = Path(__file__).resolve().parent.parent
if str(APP_DIR) not in sys.path:
    sys.path.insert(0, str(APP_DIR))

from calls_translator import config, usage  # noqa: E402
from scripts import mt_harness  # noqa: E402

EVALS_DIR = APP_DIR / "evals"
HARD_CAP_CREDITS = 1.40

TARGETS = [
    ("base_r3", EVALS_DIR / "mt_harness_base_r3.json", EVALS_DIR / "mt_harness_base_r3_rejudged.json"),
    ("rule2b_r2", EVALS_DIR / "mt_harness_rule2b_r2.json", EVALS_DIR / "mt_harness_rule2b_r2_rejudged.json"),
]


async def main() -> int:
    cfg = config.Settings.from_env()
    assert cfg.sarvam_api_key, "SARVAM_API_KEY not set"
    item_meta = {it["id"]: it for it in mt_harness.load_items()}

    # Load both existing harness JSONs (no new translations!).
    datasets: Dict[str, dict] = {}
    unique_jobs: List[Tuple[str, str]] = []
    seen_jobs = set()
    for label, in_path, _out_path in TARGETS:
        d = json.loads(in_path.read_text(encoding="utf-8"))
        datasets[label] = d
        for it in d["items"]:
            if it.get("suite") != "inlaw":
                continue
            for r in (it.get("runs") or [it]):
                key = (it["id"], r["tgt_text"])
                if key not in seen_jobs:
                    seen_jobs.add(key)
                    unique_jobs.append(key)

    print(f"Unique inlaw (id, tgt_text) pairs to re-judge across base_r3 + rule2b_r2: {len(unique_jobs)}", flush=True)
    print(f"Estimated cost: ~{len(unique_jobs) * 0.0075:.2f} cr (hard cap {HARD_CAP_CREDITS:.2f} cr)", flush=True)

    start_cr = usage.summarize_usage(cfg.usage_path, starting_credits=cfg.starting_credits).today_credits
    pacer = mt_harness._RatePacer(rpm=46.0)
    sem = asyncio.Semaphore(6)
    new_verdicts: Dict[Tuple[str, str], dict] = {}

    async with httpx.AsyncClient(timeout=25.0) as http:
        async def _grade_one(iid: str, tgt: str) -> None:
            async with sem:
                cur = usage.summarize_usage(cfg.usage_path, starting_credits=cfg.starting_credits).today_credits
                if (cur - start_cr) >= HARD_CAP_CREDITS:
                    raise RuntimeError(f"HARD CAP reached ({cur - start_cr:.3f} >= {HARD_CAP_CREDITS:.2f})")
                verdict = await mt_harness.judge_translation(http, cfg, pacer, item_meta[iid], tgt)
                new_verdicts[(iid, tgt)] = verdict

        await asyncio.gather(*(_grade_one(iid, tgt) for iid, tgt in unique_jobs))

    end_usage = usage.summarize_usage(cfg.usage_path, starting_credits=cfg.starting_credits)
    credits_delta = round(end_usage.today_credits - start_cr, 4)

    report_rows: Dict[str, dict] = {}
    all_flips: List[dict] = []

    for label, _in_path, out_path in TARGETS:
        orig = datasets[label]
        upd = copy.deepcopy(orig)
        repeats = orig["summary"].get("repeats", 1)
        f2t = 0
        t2f = 0
        total_inlaw_runs = 0
        flips: List[dict] = []
        seen_flip_keys = set()

        for it in upd["items"]:
            if it.get("suite") != "inlaw":
                continue
            meta = item_meta[it["id"]]
            it["expected_relation_en"] = meta.get("expected_relation_en", "")
            runs = it.get("runs") or [it]
            for r in runs:
                old_j = r["judge"]
                new_j = new_verdicts[(it["id"], r["tgt_text"])]
                total_inlaw_runs += 1
                if old_j["relation_ok"] != new_j["relation_ok"]:
                    if new_j["relation_ok"]:
                        f2t += 1
                    else:
                        t2f += 1
                    fk = (label, it["id"], r["tgt_text"])
                    if fk not in seen_flip_keys:
                        seen_flip_keys.add(fk)
                        fl = {
                            "dataset": label,
                            "id": it["id"],
                            "dir": f"{it['src_lang']}->{it['tgt_lang']}",
                            "src_text": it["src_text"],
                            "expected_relation_en": meta.get("expected_relation_en", ""),
                            "tgt_text": r["tgt_text"],
                            "old_rel": old_j["relation_ok"],
                            "new_rel": new_j["relation_ok"],
                            "old_reason": old_j.get("reason", ""),
                            "new_reason": new_j.get("reason", ""),
                        }
                        flips.append(fl)
                        all_flips.append(fl)
                r["judge"] = new_j
            if it.get("runs"):
                it["judge"] = it["runs"][0]["judge"]

        # Recompute full 70-item summary AND inlaw-only relation_ok counts.
        old_sum = orig["summary"]
        if repeats > 1:
            new_sum = mt_harness.compute_repeat_agg(upd["items"], repeats, credits_delta, f"{label}_rejudged")
        else:
            new_sum = mt_harness.compute_summary(upd["items"], credits_delta, f"{label}_rejudged", repeats=1)
        new_sum["rejudged_from"] = label
        new_sum["rejudge_unique_calls"] = len(unique_jobs)
        new_sum["usage_line"] = end_usage.format_line()
        upd["summary"] = new_sum
        out_path.write_text(json.dumps(upd, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

        report_rows[label] = {
            "repeats": repeats,
            "old_rel": old_sum["relation_ok_n"],
            "new_rel": new_sum["relation_ok_n"],
            "old_perfect": old_sum["perfect_5_n"],
            "new_perfect": new_sum["perfect_5_n"],
            "old_mean": old_sum["mean_meaning"],
            "new_mean": new_sum["mean_meaning"],
            "old_added": old_sum["added_content_n"],
            "new_added": new_sum["added_content_n"],
            "total_inlaw_runs": total_inlaw_runs,
            "flipped_false_to_true": f2t,
            "flipped_true_to_false": t2f,
            "flips": flips,
        }
        print(
            f"[{label}] rel: {old_sum['relation_ok_n']} -> {new_sum['relation_ok_n']} / 70 | "
            f"perf: {old_sum['perfect_5_n']} -> {new_sum['perfect_5_n']} | "
            f"flips: +{f2t} (F->T), -{t2f} (T->F) out of {total_inlaw_runs} inlaw runs",
            flush=True,
        )

    # Write M34_REPORT.md
    md = [
        "# M34 — Relation-Aware Harness Judge Re-grade",
        "",
        "- **Change:** Added `expected_relation_en` to `27/30` items in `evals/inlaw_pack.json`; updated `scripts/mt_harness.py` judge to receive both `gloss_en` and `expected_relation_en` and reject transliterated source relation words while accepting natural target-language equivalents.",
        f"- **Re-judged (zero new translations):** `{len(unique_jobs)}` unique `(id, tgt_text)` inlaw outputs across `base_r3` and `rule2b_r2`.",
        f"- **Credits spent:** `{credits_delta:.4f}` cr (hard cap `1.50` cr).",
        "",
        "## Summary Comparison (70 items, inlaw re-judged)",
        "",
        "| Run | Repeats | Old Rel OK | New Rel OK | Old Perfect | New Perfect | Old Meaning | New Meaning | Flips (F→T / T→F) |",
        "| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |",
    ]
    for label, rr in report_rows.items():
        md.append(
            f"| `{label}` | {rr['repeats']} | {rr['old_rel']}/70 | **{rr['new_rel']}/70** | "
            f"{rr['old_perfect']}/70 | **{rr['new_perfect']}/70** | {rr['old_mean']} | **{rr['new_mean']}** | "
            f"{rr['flipped_false_to_true']} / {rr['flipped_true_to_false']} ({rr['total_inlaw_runs']} runs) |"
        )
    md.extend(["", f"## Flipped Relation Verdicts ({len(all_flips)} unique examples)", ""])
    for fl in all_flips[:12]:
        arrow = "FALSE → TRUE" if fl["new_rel"] else "TRUE → FALSE"
        md.append(f"### `{fl['dataset']}` · {fl['id']} (`{fl['dir']}`) — **{arrow}**")
        md.append(f"- SRC: `{fl['src_text']}`")
        md.append(f"- Expected relation: *{fl['expected_relation_en']}*")
        md.append(f"- TGT: `{fl['tgt_text']}`")
        md.append(f"- Old reason: {fl['old_reason']}")
        md.append(f"- New reason: {fl['new_reason']}")
        md.append("")
    (EVALS_DIR / "M34_REPORT.md").write_text("\n".join(md).rstrip() + "\n", encoding="utf-8")

    print(f"\nUnique flipped verdicts: {len(all_flips)}")
    for fl in all_flips[:6]:
        print(
            f"  FLIP {fl['dataset']} {fl['id']} ({fl['dir']}): {fl['old_rel']}->{fl['new_rel']} | "
            f"TGT={fl['tgt_text']!r} | NEW={fl['new_reason']}"
        )
    print(f"Credits delta: {credits_delta:.4f} (cap 1.50)")
    print("[USAGE]", end_usage.format_line())
    return 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
