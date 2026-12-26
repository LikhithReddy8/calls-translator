# Judge Walkthrough & Release Checklist Run (M285, Dec 27, 2026)

**Environment:** `SARVAM_API_KEY=dummy PORT=8014` (`0` real API calls). Server stopped cleanly after route checks (`lsof -i :8014` empty).

| Step | Doc says | Actual | Status |
|---|---|---|---|
| `JUDGE_WALKTHROUGH.md`: "Prove it in 2 minutes (no key needed)" `pytest` command | `25 passed in 14.42s` | `25 passed in 13.93s` | OK |
| `JUDGE_WALKTHROUGH.md`: HTTP routes (`/`, `/try`, `/autotalk`, `/memories`, `/privacy`, `/api/status`, `/api/languages`, `/sw.js`, `/manifest.json`, `/call/test-room`) | All return `200`, `0` 4xx/5xx | All 10 routes returned `HTTP 200` on `127.0.0.1:8014` | OK |
| `JUDGE_WALKTHROUGH.md:12`: `web/i18n.js` key count | `120` keys × `11` languages | `en-IN` has `131` keys in `web/i18n.js` | **FIXED** (`120` → `131`) |
| `JUDGE_WALKTHROUGH.md`: 36 referenced file paths (`tests/`, `calls_translator/`, `evals/`, `docs/`, `web/`) | All exist | `36/36` exist (`missing: []`) | OK |
| `RELEASE_CHECKLIST.md:3`: suite & coverage status | `331 passed, 1 xfailed`, `92%` coverage | `331 passed, 1 xfailed` (`pytest -q`), `92%` (`docs/COVERAGE.md`) | OK |
| `RELEASE_CHECKLIST.md`: 35 referenced file paths | All exist | `35/35` exist (`missing: []`) | OK |
