# M84 — Fresh-install check (what a judge sees)

`bash evals/M84_RUN.sh`: new venv, `pip install -r requirements.txt -r requirements-dev.txt`, `pytest -q` with no Sarvam key in env, venv deleted after. Zero Sarvam API calls.

| Run | Result |
| :-- | :-- |
| Before fix | **Collection error** in `tests/test_reconnect_pw.py` (Playwright not installed; the file was missing from the hand-kept skip list in `tests/conftest.py`) |
| After fix | **179 passed, 1 xfailed** in 17.9 s (browser test files skipped; 183 pass when Playwright is installed) |
| Re-run (Dec 26, 06:50) | **222 passed, 1 xfailed** in 22.5 s (browser test files skipped; 227 pass when Playwright is installed) |

Fix: `tests/conftest.py` now skips any test file that imports Playwright, instead of a hand-kept list, so a new browser test can't break a fresh install again.
