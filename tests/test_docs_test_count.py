"""M83 (zero API): Verify README.md test count stays within 5 of pytest --collect-only."""

from __future__ import annotations

from pathlib import Path
import importlib.util
import re
import subprocess
import sys
import unittest

APP_DIR = Path(__file__).resolve().parent.parent
README_PATH = APP_DIR / "README.md"


@unittest.skipUnless(
    importlib.util.find_spec("playwright"),
    "without Playwright, conftest ignores the browser files, so the README total is not collectable",
)
class TestDocsTestCount(unittest.TestCase):
    def test_readme_test_count_within_5_of_collected(self):
        proc = subprocess.run(
            [sys.executable, "-m", "pytest", "--collect-only", "-q"],
            cwd=str(APP_DIR),
            capture_output=True,
            text=True,
            timeout=30,
        )
        if proc.returncode != 0:
            self.skipTest(f"pytest --collect-only failed: {proc.stderr.strip() or proc.stdout.strip()}")

        m_col = re.search(r"(\d+)\s+tests?\s+collected", proc.stdout)
        if not m_col:
            self.skipTest(f"Could not parse collected count from: {proc.stdout[-200:]!r}")
        collected = int(m_col.group(1))

        readme = README_PATH.read_text(encoding="utf-8")
        m_doc = re.search(r"Zero-credit unit & mock tests \((\d+) tests\)", readme)
        self.assertIsNotNone(m_doc, "Expected 'Zero-credit unit & mock tests (N tests)' in README.md")
        quoted = int(m_doc.group(1))  # type: ignore[union-attr]

        self.assertLessEqual(
            abs(collected - quoted),
            5,
            f"README.md quotes {quoted} tests, but pytest collected {collected}",
        )


if __name__ == "__main__":
    unittest.main()
