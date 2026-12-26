"""M77 (zero API): Verify numbers quoted in README.md match their source eval JSONs."""

from __future__ import annotations

import json
from pathlib import Path
import unittest

APP_DIR = Path(__file__).resolve().parent.parent
README_PATH = APP_DIR / "README.md"
WHAT_WE_TRIED_PATH = APP_DIR / "docs" / "WHAT_WE_TRIED.md"
SUBMISSION_PATH = APP_DIR / "docs" / "SUBMISSION.md"

# Maps human claim label -> (evals JSON path, nested key path, formatter into expected README substring)
CLAIMS = {
    "mt_harness_meaning": (
        "evals/mt_harness_rule2b_r2_oracle.json",
        ("summary", "mean_meaning"),
        lambda v: f"meaning {v:.2f}/5",
    ),
    "mt_harness_perfect": (
        "evals/mt_harness_rule2b_r2_oracle.json",
        ("summary", "perfect_5_n"),
        lambda v: f"{int(v)}/70 perfect",
    ),
    "mt_harness_added": (
        "evals/mt_harness_rule2b_r2_oracle.json",
        ("summary", "added_content_n"),
        lambda v: f"{v}/70 with added words",
    ),
    "inlaw_relation_after": (
        "evals/mt_harness_rule2b_r2_oracle.json",
        ("summary", "inlaw_rel_ok_mean"),
        lambda v: f"{int(v)}/30",
    ),
    "inlaw_relation_before": (
        "evals/mt_harness_base_r3_oracle.json",
        ("summary", "inlaw_rel_ok_mean"),
        lambda v: f"{int(v)}/30 before the rule",
    ),
    "fidelity_baseline_digits": (
        "evals/fidelity_report.json",
        ("summary", "baseline_number_pct"),
        lambda v: f"{v:.1f}%",
    ),
    "fidelity_after_retry_digits": (
        "evals/fidelity_report.json",
        ("summary", "after_retry_number_pct"),
        lambda v: f"{v:.1f}%",
    ),
    "fidelity_must_keep": (
        "evals/fidelity_report.json",
        ("summary", "must_keep_all_present_pct"),
        lambda v: f"{v:.1f}%",
    ),
    "fidelity_meaning": (
        "evals/fidelity_report.json",
        ("summary", "meaning_mean_1_to_5"),
        lambda v: f"{v:.2f} / 5.00",
    ),
    "fidelity_first_clause_p50": (
        "evals/fidelity_report.json",
        ("summary", "first_clause_p50_ms"),
        lambda v: f"p50 {round(v)} ms",
    ),
    "load_test_rss_per_room": (
        "evals/load_test_report.json",
        ("summary", "rss_delta_mb_per_room"),
        lambda v: f"{v:.2f} MB` RSS/room",
    ),
    "load_test_cpu_per_room": (
        "evals/load_test_report.json",
        ("summary", "cpu_s_per_room"),
        lambda v: f"{v:.3f} s` CPU/room",
    ),
    "cost_per_min_full_calls": (
        "evals/cost_per_min_dec26.json",
        ("cost_per_minute", "full_calls_inr_per_min"),
        lambda v: f"₹{v:.2f} / min",
    ),
}

SUBMISSION_CLAIMS = {
    "cost_per_min_full_calls": (
        "evals/cost_per_min_dec26.json",
        ("cost_per_minute", "full_calls_inr_per_min"),
        lambda v: f"₹{v:.2f} / min",
    ),
}

WHAT_WE_TRIED_CLAIMS = {
    "ph_on_meaning": ("evals/mt_harness_ph_on.json", ("summary", "mean_meaning"), lambda v: f"mean_meaning={v:.2f}"),
    "ph_on_added": ("evals/mt_harness_ph_on.json", ("summary", "added_content_n"), lambda v: f"added={v}"),
    "ph_on_perfect": ("evals/mt_harness_ph_on.json", ("summary", "perfect_5_n"), lambda v: f"perfect={int(v)}/70"),
    "ph_off_meaning": ("evals/mt_harness_ph_off.json", ("summary", "mean_meaning"), lambda v: f"mean_meaning={v:.2f}"),
    "ph_off_added": ("evals/mt_harness_ph_off.json", ("summary", "added_content_n"), lambda v: f"added={v}"),
    "ph_off_perfect": ("evals/mt_harness_ph_off.json", ("summary", "perfect_5_n"), lambda v: f"perfect={int(v)}/70"),
    "m51_baseline_rel": ("evals/mt_harness_rule2b_r2_oracle.json", ("summary", "inlaw_rel_ok_mean"), lambda v: f"{v:.1f}/30"),
    "m51_cand_rel": ("evals/mt_harness_m51_test.json", ("summary", "relation_ok_n"), lambda v: f"{v:.1f}/30"),
    "m51_cand_meaning": ("evals/mt_harness_m51_test.json", ("summary", "mean_meaning"), lambda v: f"mean_meaning={v:.2f}"),
    "m51_cand_added": ("evals/mt_harness_m51_test.json", ("summary", "added_content_n"), lambda v: f"added={v}"),
    "vad_200_p50": ("evals/m64_vad.json", ("results", 0, "clip_p50_ms"), lambda v: f"{v} ms"),
    "vad_160_p50": ("evals/m64_vad.json", ("results", 1, "clip_p50_ms"), lambda v: f"{v} ms"),
    "vad_120_p50": ("evals/m64_vad.json", ("results", 2, "clip_p50_ms"), lambda v: f"{v} ms"),
    "routed_v2_added": ("evals/mt_harness_routed_v2.json", ("summary", "added_content_n"), lambda v: f"added={v}"),
    "routed_v2_perfect": ("evals/mt_harness_routed_v2.json", ("summary", "perfect_5_n"), lambda v: f"perfect={int(v)}"),
    "m69_kn": ("evals/m69_clone_warmup.json", ("rows", 0), lambda r: f"{r['cold_ms']} → {r['warmed_ms']} ms"),
    "m69_hi": ("evals/m69_clone_warmup.json", ("rows", 1), lambda r: f"{r['cold_ms']} → {r['warmed_ms']} ms"),
    "m69_ta": ("evals/m69_clone_warmup.json", ("rows", 2), lambda r: f"{r['cold_ms']} → {r['warmed_ms']} ms"),
}


def _check_doc_claims(test_case: unittest.TestCase, doc_path: Path, claims: dict) -> None:
    text = doc_path.read_text(encoding="utf-8")
    cache: dict[str, dict] = {}
    for name, (rel_path, keys, fmt) in claims.items():
        if rel_path not in cache:
            cache[rel_path] = json.loads((APP_DIR / rel_path).read_text(encoding="utf-8"))
        val = cache[rel_path]
        for k in keys:
            val = val[k]
        expected = fmt(val)
        test_case.assertIn(
            expected,
            text,
            f"{doc_path.name} drifted for claim {name!r}: expected {expected!r} from {rel_path}:{keys}",
        )


class TestDocsNumbers(unittest.TestCase):
    def test_readme_numbers_match_eval_jsons(self):
        _check_doc_claims(self, README_PATH, CLAIMS)

    def test_what_we_tried_numbers_match_eval_jsons(self):
        _check_doc_claims(self, WHAT_WE_TRIED_PATH, WHAT_WE_TRIED_CLAIMS)

    def test_submission_numbers_match_eval_jsons(self):
        _check_doc_claims(self, SUBMISSION_PATH, SUBMISSION_CLAIMS)


if __name__ == "__main__":
    unittest.main()
