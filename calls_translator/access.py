"""Optional private-access lock for a hosted/tunnelled demo.

Set ACCESS_KEY in the environment to lock the whole app. A device unlocks itself once by opening
`/?key=<ACCESS_KEY>`; it then gets a long-lived HttpOnly cookie and the key is stripped from the URL.
Every other device gets a 403 on every page, API and WebSocket. With ACCESS_KEY unset, nothing changes.

Guests (optional): opening `/test`, or an invite to a guest's call, marks the device as a guest. Guests reach
only the call-testing pages and guest calls; any other page sends them to `/test`.
"""

from __future__ import annotations

import hmac
import os
import re
from typing import Callable

from aiohttp import web

ACCESS_COOKIE = "ct_access"
GUEST_COOKIE = "ct_guest"  # readable by the pages, so they can hide what guests cannot use
GUEST_KEY = web.RequestKey("guest", bool)
_GUEST_OPEN = {
    ("GET", "/test"), ("GET", "/try"), ("GET", "/privacy"), ("GET", "/manifest.json"), ("GET", "/sw.js"),
    ("GET", "/api/languages"), ("GET", "/api/status"), ("POST", "/api/rooms"),
}
_GUEST_PREFIXES = ("/static/", "/api/demo/assets/")
_ROOM_PATH = re.compile(r"^(?:/call/([^/]+)|/api/rooms/([^/]+)(?:/decline)?|/ws/call/([^/]+)/[^/]+)$")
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


def is_guest(request: web.Request) -> bool:
    return bool(request.get(GUEST_KEY, False))


def _guest_may_open(method: str, path: str, is_guest_room: Callable[[str], bool]) -> bool:
    method = "GET" if method == "HEAD" else method
    if (method, path) in _GUEST_OPEN or (method == "GET" and path.startswith(_GUEST_PREFIXES)):
        return True
    m = _ROOM_PATH.match(path)
    return bool(m and is_guest_room(next(g for g in m.groups() if g)))


def make_access_middleware(
    access_key: str | None = None,
    *,
    guests: bool = False,
    is_guest_room: Callable[[str], bool] = lambda _rid: False,
):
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
            resp.del_cookie(GUEST_COOKIE, path="/")
            return resp
        if hmac.compare_digest(request.cookies.get(ACCESS_COOKIE, ""), key):
            return await handler(request)
        if guests:
            marked = request.cookies.get(GUEST_COOKIE, "") == "1"
            enters = request.path == "/test" or request.path.startswith("/call/")
            if (marked or enters) and _guest_may_open(request.method, request.path, is_guest_room):
                request[GUEST_KEY] = True
                resp = await handler(request)
                if not marked and not resp.prepared:
                    secure = request.secure or request.headers.get("X-Forwarded-Proto", "") == "https"
                    resp.set_cookie(GUEST_COOKIE, "1", max_age=7 * 86400, samesite="Lax", secure=secure, path="/")
                return resp
            if marked and request.method == "GET" and not request.path.startswith(("/api/", "/ws/", "/twilio/")):
                return web.Response(status=302, headers={"Location": "/test", "Cache-Control": "no-store"})
        if request.path.startswith("/api/") or request.path.startswith("/ws/"):
            return web.json_response({"error": "Private demo."}, status=403)
        return web.Response(text=_FORBIDDEN_HTML, content_type="text/html", status=403)

    return access_middleware
