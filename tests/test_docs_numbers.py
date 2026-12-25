"""M77 (zero API): Verify numbers quoted in README.md match their source eval JSONs."""

from __future__ import annotations

import json
from pathlib import Path
import unittest

APP_DIR = Path(__file__).resolve().parent.parent
README_PATH = APP_DIR / "README.md"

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
}


class TestDocsNumbers(unittest.TestCase):
    def test_readme_numbers_match_eval_jsons(self):
        readme = README_PATH.read_text(encoding="utf-8")
        cache: dict[str, dict] = {}
        for name, (rel_path, keys, fmt) in CLAIMS.items():
            if rel_path not in cache:
                cache[rel_path] = json.loads((APP_DIR / rel_path).read_text(encoding="utf-8"))
            val = cache[rel_path]
            for k in keys:
                val = val[k]
            expected = fmt(val)
            self.assertIn(
                expected,
                readme,
                f"README.md drifted for claim {name!r}: expected {expected!r} from {rel_path}:{'.'.join(keys)}",
            )


if __name__ == "__main__":
    unittest.main()
