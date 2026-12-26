"""Optional private-access lock for a hosted/tunnelled demo.

Set ACCESS_KEY in the environment to lock the whole app. A device unlocks itself once by opening
`/?key=<ACCESS_KEY>`; it then gets a long-lived HttpOnly cookie and the key is stripped from the URL.
Every other device gets a 403 on every page, API and WebSocket. With ACCESS_KEY unset, nothing changes.
"""

from __future__ import annotations

import hmac
import os

from aiohttp import web

ACCESS_COOKIE = "ct_access"
_FORBIDDEN_HTML = (
    "<!doctype html><meta name=viewport content='width=device-width'>"
    "<title>Private</title><body style='font-family:system-ui;padding:2rem'>"
    "<h2>This demo is private.</h2><p>Ask the sender for the full link.</p></body>"
)


def _is_local_direct(request: web.Request) -> bool:
    """Loopback requests with no proxy headers (health checks, local tests), not tunnel traffic."""
    if request.headers.get("CF-Connecting-IP") or request.headers.get("X-Forwarded-For"):
        return False
    return request.remote in ("127.0.0.1", "::1")


def make_access_middleware(access_key: str | None = None):
    key = (access_key if access_key is not None else os.environ.get("ACCESS_KEY", "")).strip()

    @web.middleware
    async def access_middleware(request: web.Request, handler):
        if not key or _is_local_direct(request):
            return await handler(request)
        given = request.query.get("key", "")
        if given and hmac.compare_digest(given, key):
            secure = request.secure or request.headers.get("X-Forwarded-Proto", "") == "https"
            rest = {k: v for k, v in request.query.items() if k != "key"}
            clean = request.rel_url.with_query(rest)
            resp = web.Response(status=302, headers={"Location": str(clean) or "/", "Cache-Control": "no-store"})
            resp.set_cookie(
                ACCESS_COOKIE, key, max_age=30 * 86400, httponly=True, samesite="Lax", secure=secure, path="/"
            )
            return resp
        if hmac.compare_digest(request.cookies.get(ACCESS_COOKIE, ""), key):
            return await handler(request)
        if request.path.startswith("/api/") or request.path.startswith("/ws/"):
            return web.json_response({"error": "Private demo."}, status=403)
        return web.Response(text=_FORBIDDEN_HTML, content_type="text/html", status=403)

    return access_middleware
