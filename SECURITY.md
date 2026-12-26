# Security Policy

## Reporting a Vulnerability
Please open a GitHub issue on this repository with reproduction steps. Do **not** include API keys, `ACCESS_KEY` values, cookies, or private room links in the issue.

## Protections & Automated Tests
- **Private access lock & owner isolation (`calls_translator/access.py`, `calls_translator/server.py`):** optional `ACCESS_KEY` gate (`/?key=` sets `HttpOnly` `ct_access` cookie and strips `key=` from the URL) and per-device `ct_owner` scoping on memories, reminders, and Auto-Talk (`tests/test_access_lock.py`, `tests/test_m205_key_link_pw.py`, `tests/test_m204_owner_isolation.py`).
- **Path traversal & secret-leak guard (`calls_translator/server.py`):** only `web/` assets are served, `{room}` rejects `..`, `/`, and `\`, and error responses never include `SARVAM_API_KEY`, `ACCESS_KEY`, file paths, or tracebacks (`tests/test_m257_path_traversal_and_key_leak.py`).
- **Input validation (`calls_translator/server.py`, `calls_translator/room.py`, `calls_translator/languages.py`):** malformed WebSocket control frames and REST JSON bodies return `4xx` rather than `500` (`tests/test_m255_ws_rest_fuzz.py`, `tests/test_m256_all_endpoints_fuzz.py`).
- **Security headers & cookie flags (`calls_translator/server.py`, `calls_translator/access.py`):** strict CSP (no `unsafe-eval`, `frame-ancestors 'none'`, `connect-src 'self' ws: wss:`), `X-Content-Type-Options: nosniff`, `Referrer-Policy: no-referrer`, `X-Frame-Options: DENY`, `Permissions-Policy: microphone=(self)`, `Cache-Control: no-store` on `/api/*`, and `HttpOnly; SameSite=Lax; Secure` (when HTTPS) on `ct_access` (`tests/test_m258_security_headers_and_cookies.py`).
- **Credit & rate limits:** server/client audio guards and room/daily/per-IP caps documented in [docs/ARCHITECTURE.md#credit-safety](docs/ARCHITECTURE.md#credit-safety) (`tests/test_room_branches.py`, `tests/test_m253_listener_left_credits.py`, `tests/test_m252_elder_answers_first_pw.py`, `tests/test_limits.py`, `tests/test_judge_limits.py`).

## Dependency Audit (`pip-audit`) & Known Issues
- **Last checked:** Dec 26, 2026 against `app/requirements.txt` using `pip-audit`.
- **Clean:** `websockets==17.4` (`0` vulnerabilities), `httpx==0.28.1` (`0` vulnerabilities).
- **Known issue (`aiohttp==3.13.5`):** `pip-audit` reported `45` advisories on `aiohttp==3.13.5` (`PYSEC-2026-237` and `PYSEC-2026-2104`..`4400`, fixed in `3.14.0`..`3.14.4`). Bumping to `aiohttp==3.14.5` failed `tests/test_ws_robustness.py::TestWSRobustness::test_oversized_text_frame_closes_offender_and_keeps_peer_alive` (`ClientOSError: Broken pipe`), so `aiohttp==3.13.5` remains pinned for now.
