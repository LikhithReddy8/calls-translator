# M61 — Security Self-Review (`calls_translator/`)

Ran `bandit -r calls_translator/` (temporary venv deleted after) plus a manual audit of file serving, auth/owner checks, room IDs, cookies, CSP, error responses, and logging.

## Findings & Fixes

| Finding | Severity | `file:line` | Fixed? |
|---|---|---|---|
| `hashlib.md5(raw)` used for ETag (`B324`) | High (Bandit) | `calls_translator/server.py:155` | **Fixed** → switched to `hashlib.sha256(raw).hexdigest()[:12]`. |
| `GET /api/memories/{memory_id}/recap` called `read_recap` without checking stored `Memory` existence first | Low | `calls_translator/server.py:556-559` | **Fixed** → verifies `memory_store.get_memory(memory_id)` exists before reading disk (`404` otherwise). |
| `compression_and_cache_middleware` dropped `resp.cookies` (`ct_owner`) when replacing `FileResponse` | Medium | `calls_translator/server.py:160-171` | **Fixed** → copies `resp.cookies` onto `200`/`304` `web.Response`. |
| `HOST` defaults to `0.0.0.0` (`B104`) | Medium (Bandit) | `calls_translator/config.py:85` | **Accepted** — intentional for container/LAN dev (`ACCESS_KEY` locks remote access when set). |
| `try ... except Exception: pass` (`B110`, 16 occurrences) & `assert self._ws is not None` (`B101`, 3 occurrences) | Low (Bandit) | `memory.py`, `room.py`, `sarvam_client.py` | **Accepted** — best-effort cleanup/warmup paths; `assert` only guards connected WS state. |
| Path traversal (`/static`, `/api/demo/assets/{clip_id}`, `/api/memories/{id}/recap`, `/api/autotalk/{id}/audio/{kind}`) | Check (Clean) | `calls_translator/server.py:556-583`, `autotalk.py` | **Clean** — `StaticResource` blocks `..`, `demo/assets` uses allowlist, memories/autotalk look up stored IDs. |
| Owner checks on `/api/*` | Check (Clean) | `calls_translator/server.py _owner()` | **Clean** — `LIST`/`DELETE`/`TOGGLE` enforce `owner`; `GET` by unguessable 96-bit `secrets.token_urlsafe(12)` ID is intentionally shareable (`test_privacy_guards.py`). |
| Room IDs (`secrets.token_urlsafe(12)`, 96-bit; were 48-bit until Dec 26), Cookies (`HttpOnly`, `SameSite=Lax`, `Secure` on HTTPS/`X-Forwarded-Proto`), CSP (no `unsafe-eval`), errors/logs (no stack traces or `SARVAM_API_KEY`/`ACCESS_KEY`) | Check (Clean) | `room.py:1101`, `tests/test_share_ids.py`, `access.py:39-45`, `server.py _CSP, owner_cookie_middleware()` | **Clean** — verified in `tests/test_security_audit.py`. |

## Claude review (Dec 26 00:50)
- Kept the cookie-copy fix: since the M58 gzip change, the first HTML load could drop the `ct_owner` cookie, which breaks owner-scoped lists and deletes.
- Memory share links stay readable by id from any device (intended: share with family; covered by `test_privacy_guards.py`). New memory ids are now 96-bit (`token_urlsafe(12)`, was 40-bit); old ids keep working.
- Recap audio is now `Cache-Control: private` (was `public`), so shared proxies never keep a family's voice.
