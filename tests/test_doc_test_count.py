"""M166 (zero API): Exact test-count match across README, SUBMISSION, PITCH, and RELEASE_CHECKLIST."""

from __future__ import annotations

from pathlib import Path
import importlib.util
import re
import subprocess
import sys
import unittest

APP_DIR = Path(__file__).resolve().parent.parent
TESTS_DIR = APP_DIR / "tests"

DOC_PATTERNS = (
    ("README.md", r"zero-credit proof: (\d+) tests", "pass"),
    ("README.md", r"Run the \*\*(\d+)\*\* unit/mock tests", "pass"),
    ("README.md", r"Zero-credit unit & mock tests \((\d+) tests\)", "pass"),
    ("README.md", r"(\d+) pass without Playwright", "no_pw_pass"),
    ("docs/SUBMISSION.md", r"\*\*(\d+) PASS\*\*", "pass"),
    ("docs/SUBMISSION.md", r"Run the \*\*(\d+)\*\* unit/mock/Playwright tests", "pass"),
    ("docs/PITCH.md", r"\*\*(\d+)\*\* tests pass", "pass"),
    ("docs/RELEASE_CHECKLIST.md", r"`(\d+) passed, \d+ xfailed`", "pass"),
    ("docs/deck/index.html", r"<strong>(\d+)</strong> tests", "pass"),
)


def _collect_counts() -> dict[str, int]:
    proc = subprocess.run(
        [sys.executable, "-m", "pytest", "--collect-only", "-q"],
        cwd=str(APP_DIR),
        capture_output=True,
        text=True,
        timeout=60,
    )
    if proc.returncode != 0:
        raise AssertionError(f"pytest --collect-only failed: {proc.stderr.strip() or proc.stdout.strip()}")

    ids = [line.strip() for line in proc.stdout.splitlines() if "::" in line]
    if not ids:
        raise AssertionError(f"No test IDs parsed from pytest output: {proc.stdout[-200:]!r}")

    pw_files: set[str] = set()
    xfails = 0
    for p in TESTS_DIR.glob("test_*.py"):
        txt = p.read_text(encoding="utf-8", errors="ignore")
        if re.search(r"^\s*(?:from\s+playwright|import\s+playwright)", txt, re.M):
            pw_files.add(p.name)
        xfails += len(re.findall(r"@pytest\.mark\.xfail|@unittest\.expectedFailure", txt))

    # These two count guards are themselves skipped without Playwright.
    pw_files.update({Path(__file__).name, "test_docs_test_count.py"})
    pw_ids = sum(1 for tid in ids if Path(tid.split("::")[0]).name in pw_files)
    pass_count = len(ids) - xfails
    return {
        "collected": len(ids),
        "pass": pass_count,
        "no_pw_pass": pass_count - pw_ids,
    }


@unittest.skipUnless(
    importlib.util.find_spec("playwright"),
    "needs Playwright: without it conftest ignores the browser files, so the full count is not collectable",
)
class TestDocTestCountExact(unittest.TestCase):
    def test_all_doc_test_counts_match_collected_suite(self) -> None:
        counts = _collect_counts()
        cache: dict[str, str] = {}
        mismatches: list[str] = []

        for rel_path, pattern, kind in DOC_PATTERNS:
            if rel_path not in cache:
                cache[rel_path] = (APP_DIR / rel_path).read_text(encoding="utf-8")
            matches = re.findall(pattern, cache[rel_path])
            if not matches:
                mismatches.append(f"{rel_path}: pattern {pattern!r} not found")
                continue
            expected = counts[kind]
            for raw_n in matches:
                got = int(raw_n)
                if got != expected:
                    mismatches.append(
                        f"{rel_path} ({pattern!r}): doc says {got}, expected {expected} ({kind})"
                    )

        self.assertEqual(mismatches, [], "\n".join(mismatches))


if __name__ == "__main__":
    unittest.main()
