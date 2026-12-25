"""Skip the browser test files cleanly when Playwright is not installed.

Any test file that imports playwright is skipped automatically, so a new
browser test can never break a fresh `pip install -r requirements-dev.txt`.
"""
import importlib.util
from pathlib import Path

_HERE = Path(__file__).resolve().parent


def _browser_test_files() -> list[str]:
    out = []
    for p in sorted(_HERE.glob("test_*.py")):
        text = p.read_text(encoding="utf-8")
        if "from playwright" in text or "import playwright" in text:
            out.append(p.name)
    return out


collect_ignore = [] if importlib.util.find_spec("playwright") else _browser_test_files()
