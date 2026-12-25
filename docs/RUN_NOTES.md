# M54 Fresh-Clone Run & Test Notes (to merge into README)

Tested on a fresh clone (`git clone https://github.com/LikhithReddy8/calls-translator`) with a clean Python 3.11 venv (`pip install -r requirements.txt`).

## Issues found following README `Run Locally & Test`
1. **No `venv` setup shown:** README jumps straight to `pip install -r requirements.txt`. Recommend adding `python3 -m venv .venv && source .venv/bin/activate` first.
2. **`pytest` / `pytest-asyncio` not in `requirements.txt`:** Running `python3 -m pytest -q` fails with `No module named pytest` (`python3 -m unittest discover -s tests` also hits 7 `ModuleNotFoundError: No module named 'pytest'` import errors). Recommend documenting test deps (`pip install pytest pytest-asyncio`).
3. **Playwright browser tests fail collection without `playwright`:** Even after installing `pytest` and `pytest-asyncio`, `python3 -m pytest -q` errors during collection on 4 files (`tests/test_browser_e2e.py`, `tests/test_browser_mobile_net.py`, `tests/test_m23_callee_a11y_pw.py`, `tests/test_mobile_hardening_pw.py`) with `ModuleNotFoundError: No module named 'playwright'`.
   - Unit/mock suite without Playwright (`159 passed` in `3.02 s`):
     ```bash
     python3 -m pytest -q \
       --ignore=tests/test_browser_e2e.py \
       --ignore=tests/test_browser_mobile_net.py \
       --ignore=tests/test_m23_callee_a11y_pw.py \
       --ignore=tests/test_mobile_hardening_pw.py
     ```
   - Full `162`-test suite: also install `pip install playwright && playwright install chromium`.

## Docker check (passed)
- `docker build -t ct-fresh-test .` succeeded (`10.5 s`).
- `docker run --rm -p 18088:8000 -e SARVAM_API_KEY=dummy ct-fresh-test` started cleanly and `GET /api/languages` returned all 12 language entries.
