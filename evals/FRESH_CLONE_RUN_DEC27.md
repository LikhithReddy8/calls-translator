# Fresh-Clone Judge Run (`Dec 27, 2026`)

**Date:** Dec 27, 2026 (M319, report only — no fixes)  
**Target:** `git clone https://github.com/LikhithReddy8/calls-translator /tmp/m319_clone` with fresh venv `/tmp/m319_venv` (no `.env`, no working-tree edits).

## Steps, Timings & Results

| Step | Command | Time | Result |
|---|---|---:|---|
| 1. Clone + venv + pip install | `git clone ... /tmp/m319_clone && python3 -m venv /tmp/m319_venv && pip install -r requirements.txt -r requirements-dev.txt` | `14 s` | **OK** (`INSTALL_OK`) |
| 2. Full zero-credit `pytest -q` | `/tmp/m319_venv/bin/python -m pytest -q` | `28.58 s` | **OK** (`320 passed, 2 skipped, 1 xfailed, 1 warning`) |
| 3. `JUDGE_WALKTHROUGH` 2-min proof | `python3 -m pytest -q tests/test_room_branches.py ... tests/test_two_browser_m198_pw.py` | `0.76 s` | **FAILED collection (`5 errors`)** — `ModuleNotFoundError: No module named 'playwright'` on the 5 explicit `*_pw.py` paths |
| 4. Server (`SARVAM_API_KEY=dummy`) + `/` & `/try` | `SARVAM_API_KEY=dummy PORT=8019 /tmp/m319_venv/bin/python -m calls_translator.server` | `~2 s` | **OK** (`/` `200`, `/try` `200`, `0` `pageerror`s) |
| 5. Docker build | `docker build -t calls-translator-m319 /tmp/m319_clone` | `16.6 s` | **OK** (`python:3.11-slim` image built cleanly) |

## Broken or Unclear Items for a Judge

1. **Broken without Playwright: `JUDGE_WALKTHROUGH.md` 2-minute proof command (`docs/JUDGE_WALKTHROUGH.md:37-49`):**
   - The doc states: *"the `*_pw.py` browser tests auto-skip if Playwright is not installed."*
   - In a fresh venv with only `requirements.txt` + `requirements-dev.txt`, `pytest -q` (Step 2) **does** skip `*_pw.py` via `tests/conftest.py` (`collect_ignore`), **but** the 2-minute proof command passes the 5 `*_pw.py` file paths explicitly on the CLI, which bypasses `collect_ignore` and crashes pytest collection with `5` `ModuleNotFoundError: No module named 'playwright'` errors.
   - **Fixed (M320):** Every `tests/*_pw.py` now calls `pytest.importorskip("playwright")` before importing Playwright (guarded by `tests/test_pw_importorskip.py`), `scripts/judge_proof.sh` is shared by `docs/JUDGE_WALKTHROUGH.md` and CI (`pytest` job without Playwright), and the proof now runs cleanly both ways (`34 passed, 5 skipped` without Playwright; `40 passed` with Playwright).
2. **Playwright install not mentioned in `README.md` (`README.md:198-201`):**
   - `requirements-dev.txt` does not include `playwright`, so a fresh venv runs `320` tests (`*_pw.py` ignored) instead of `365`. Judges who want the browser tests need `pip install playwright && playwright install chromium`.
3. **`SARVAM_API_KEY=dummy` vs empty key on `/try`:**
   - With `SARVAM_API_KEY=dummy`, `/api/status` reports `live_ready: true` (`#tryNoKeyBanner` is hidden), which is expected for a non-empty key, though clicking **▶ Play sample** would hit Sarvam with `"dummy"` and fail unless the key is left unset.
