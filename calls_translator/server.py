"""aiohttp server for Calls Translator (mobile-first PWA + dual-leg WS bridge)."""

from __future__ import annotations

from collections import deque
import gzip
import hashlib
import logging
import mimetypes
import os
from pathlib import Path
import secrets
import time
import urllib.parse
from aiohttp import web

from .autotalk import AutoTalkService, AutoTalkStore, check_input_size
from .access import is_guest, make_access_middleware
from .config import Settings
from .model_router import get_router
from .demo import DEMO_ASSETS_DIR, DEFAULT_DEMO_SCRIPT, clip_cache_status, run_scripted_demo
from .greetings import GreetingService
from .languages import normalize_lang, public_language_list
from .memory import MemoryService, MemoryStore
from .pipeline import JudgeLimiter
from .pronunciation_dict import ensure_pronunciation_dict
from .room import RoomManager
from .sarvam_client import PremiumTTSClient, StreamingLLMTranslator, TranslateClient
from .transliterate import TransliterateClient
from .usage import summarize_usage

WEB_DIR = Path(__file__).resolve().parent.parent / "web"
WS_HEARTBEAT_S = 25.0  # below Cloudflare's ~100 s idle WebSocket cutoff
SETTINGS_KEY = web.AppKey("settings", Settings)
MANAGER_KEY = web.AppKey("manager", RoomManager)
LIMITER_KEY = web.AppKey("limiter", JudgeLimiter)
AUTOTALK_KEY = web.AppKey("autotalk", AutoTalkService)
MEMORY_KEY = web.AppKey("memory", MemoryService)
GREETING_KEY = web.AppKey("greeting", GreetingService)


_TRUSTED_PROXIES = ("127.0.0.1", "::1")


def _trusted_proxies() -> tuple[str, ...]:
    """TRUSTED_PROXIES adds e.g. the Docker gateway; without it every tunnel visitor shares one address."""
    extra = os.environ.get("TRUSTED_PROXIES", "")
    return _TRUSTED_PROXIES + tuple(p.strip() for p in extra.split(",") if p.strip())


def _client_ip(request: web.Request) -> str:
    """Only trust forwarded IP headers when the direct peer is the local tunnel proxy."""
    remote = request.remote or ""
    if remote in _trusted_proxies():
        forwarded = request.headers.get("CF-Connecting-IP") or request.headers.get("X-Forwarded-For", "")
        if forwarded:
            return forwarded.split(",")[0].strip()
    return remote or "local"


def make_ip_rate_middleware(rpm: int = 30):
    """Tiny in-memory sliding-window rate limiter on /api/* and /ws/* joins."""
    window_s = 60.0
    hits: dict[str, deque[float]] = {}

    @web.middleware
    async def ip_rate_middleware(request: web.Request, handler):
        if rpm <= 0 or not (request.path.startswith("/api/") or request.path.startswith("/ws/")):
            return await handler(request)
        ip = _client_ip(request)
        now = time.monotonic()
        q = hits.get(ip)
        if q is None:
            q = deque()
            hits[ip] = q
        cutoff = now - window_s
        while q and q[0] <= cutoff:
            q.popleft()
        if len(q) >= rpm:
            if request.path.startswith("/ws/"):
                return web.json_response({"error": "Too many requests. Please slow down."}, status=429)
            return web.json_response({"error": f"Rate limit ({rpm}/min) exceeded. Please slow down."}, status=429)
        q.append(now)
        # Keep memory bounded if many unique IPs pass through
        if len(hits) > 2048:
            stale = [k for k, v in hits.items() if not v or v[-1] <= cutoff]
            for k in stale:
                hits.pop(k, None)
        return await handler(request)

    return ip_rate_middleware


OWNER_COOKIE = "ct_owner"
OWNER_KEY = web.RequestKey("owner", str)


def _owner(request: web.Request) -> str:
    return request.get(OWNER_KEY, "")


# Pages use small inline scripts, so scripts allow 'unsafe-inline' but nothing off-site.
_CSP = (
    "default-src 'self'; script-src 'self' 'unsafe-inline'; style-src 'self' 'unsafe-inline'; "
    "img-src 'self' data: blob:; media-src 'self' data: blob:; connect-src 'self' ws: wss:; "
    "frame-ancestors 'none'; base-uri 'none'; form-action 'self'; object-src 'none'"
)
_SECURITY_HEADERS = {
    "Content-Security-Policy": _CSP,
    "X-Frame-Options": "DENY",
    "X-Content-Type-Options": "nosniff",
    # Never leak the private ?key= link (or room ids) to other sites.
    "Referrer-Policy": "no-referrer",
    "Permissions-Policy": "microphone=(self), camera=(), geolocation=(), payment=()",
    "Cross-Origin-Opener-Policy": "same-origin",
}


@web.middleware
async def security_headers_middleware(request: web.Request, handler):
    try:
        resp = await handler(request)
    except web.HTTPException as exc:
        resp = exc
        for k, v in _SECURITY_HEADERS.items():
            resp.headers.setdefault(k, v)
        if request.path.startswith("/api/"):
            resp.headers.setdefault("Cache-Control", "no-store")
        raise
    if isinstance(resp, web.StreamResponse) and not resp.prepared:
        for k, v in _SECURITY_HEADERS.items():
            resp.headers.setdefault(k, v)
        if request.path.startswith("/api/"):
            resp.headers.setdefault("Cache-Control", "no-store")
        if request.secure or request.headers.get("X-Forwarded-Proto", "") == "https":
            resp.headers.setdefault("Strict-Transport-Security", "max-age=31536000")
    return resp


_COMPRESSIBLE_TYPES = (
    "text/html",
    "text/css",
    "text/plain",
    "application/javascript",
    "text/javascript",
    "application/json",
    "application/manifest+json",
)


@web.middleware
async def compression_and_cache_middleware(request: web.Request, handler):
    """Add Cache-Control/ETag for static/HTML assets and gzip compressible responses."""
    resp = await handler(request)
    if request.method not in ("GET", "HEAD") or isinstance(resp, web.WebSocketResponse):
        return resp
    if resp.prepared:
        return resp

    accepts_gzip = "gzip" in request.headers.get("Accept-Encoding", "").lower()

    if isinstance(resp, web.FileResponse):
        file_path: Path = resp._path
        if not file_path.is_file():
            return resp
        ctype = resp.headers.get("Content-Type") or mimetypes.guess_type(str(file_path))[0] or "application/octet-stream"
        base_ctype = ctype.split(";")[0].strip().lower()
        # Text assets only: audio/video keep aiohttp's streaming FileResponse (Range requests for Safari).
        if base_ctype in _COMPRESSIBLE_TYPES:
            raw = file_path.read_bytes()
            etag = f'"{hashlib.sha256(raw).hexdigest()[:12]}"'
            cache_ctrl = "public, max-age=3600, must-revalidate" if request.path.startswith("/static/") else "no-cache"
            if request.headers.get("If-None-Match") == etag:
                out = web.Response(status=304)
                out.headers["ETag"] = etag
                out.headers["Cache-Control"] = cache_ctrl
                out.cookies.update(resp.cookies)
                return out
            # Content-Type is set via content_type= below; aiohttp forbids passing both (it 500'd /sw.js).
            headers = {k: v for k, v in resp.headers.items() if k.lower() not in ("content-length", "content-encoding", "content-type")}
            headers.setdefault("Cache-Control", cache_ctrl)
            headers.setdefault("ETag", etag)
            headers.setdefault("Vary", "Accept-Encoding")
            body = raw
            if accepts_gzip and base_ctype in _COMPRESSIBLE_TYPES and len(raw) >= 256:
                body = gzip.compress(raw, compresslevel=6)
                headers["Content-Encoding"] = "gzip"
            out = web.Response(body=body, status=resp.status, content_type=base_ctype, charset="utf-8" if base_ctype.startswith("text/") or "javascript" in base_ctype or "json" in base_ctype else None, headers=headers)
            out.cookies.update(resp.cookies)
            return out
        return resp

    if isinstance(resp, web.Response) and isinstance(resp.body, (bytes, bytearray)) and not resp.headers.get("Content-Encoding"):
        base_ctype = (resp.content_type or "").split(";")[0].strip().lower()
        if accepts_gzip and base_ctype in _COMPRESSIBLE_TYPES and len(resp.body) >= 256:
            resp.headers["Content-Encoding"] = "gzip"
            resp.headers.setdefault("Vary", "Accept-Encoding")
            resp.body = gzip.compress(bytes(resp.body), compresslevel=6)
    return resp


@web.middleware
async def owner_cookie_middleware(request: web.Request, handler):
    """Give each device an opaque HttpOnly token so lists only show that device's data."""
    token = request.cookies.get(OWNER_COOKIE, "")
    fresh = not (8 <= len(token) <= 64 and token.replace("-", "").replace("_", "").isalnum())
    if fresh:
        token = secrets.token_urlsafe(16)
    request[OWNER_KEY] = token
    resp = await handler(request)
    if fresh and isinstance(resp, web.StreamResponse) and not resp.prepared:
        secure = request.secure or request.headers.get("X-Forwarded-Proto", "") == "https"
        resp.set_cookie(OWNER_COOKIE, token, max_age=365 * 86400, httponly=True, samesite="Lax", secure=secure, path="/")
    return resp


async def _json_object(request: web.Request) -> dict:
    """Parse a JSON body that must be an object; anything else is a 400 (ValueError)."""
    body = await request.json()
    if not isinstance(body, dict):
        raise ValueError("JSON body must be an object.")
    return body


def create_app(settings: Settings | None = None) -> web.Application:
    cfg = settings or Settings.from_env()
    translator = TranslateClient(cfg)
    llm_translator = StreamingLLMTranslator(cfg, translator)
    transliterator = TransliterateClient(cfg)
    limiter = JudgeLimiter(
        max_daily_calls=cfg.max_daily_calls,
        max_calls_per_ip_day=cfg.max_calls_per_ip_day,
        max_call_seconds=cfg.max_call_seconds,
        disabled=cfg.demo_disabled,
    )
    guest_limiter = JudgeLimiter(
        max_daily_calls=cfg.guest_daily_calls,
        max_calls_per_ip_day=cfg.guest_calls_per_ip_day,
        max_call_seconds=cfg.guest_call_seconds,
        disabled=cfg.demo_disabled,
    )
    manager = RoomManager(cfg, translator, limiter, llm_translator=llm_translator, transliterator=transliterator)
    premium_tts = PremiumTTSClient(cfg)
    autotalk_store = AutoTalkStore(cfg.cache_dir / "autotalk")
    autotalk_svc = AutoTalkService(cfg, autotalk_store, llm_translator, premium_tts=premium_tts)
    memory_store = MemoryStore(cfg.cache_dir / "memories")
    memory_svc = MemoryService(cfg, memory_store, premium_tts=premium_tts)
    greeting_svc = GreetingService(cfg, premium_tts=premium_tts)
    saved_room_memories: dict[tuple[str, str], str] = {}

    access_key = os.environ.get("ACCESS_KEY", "").strip()
    app = web.Application(
        client_max_size=4 * 1024 * 1024,
        middlewares=[
            security_headers_middleware,
            compression_and_cache_middleware,
            make_access_middleware(
                access_key, guests=cfg.guest_daily_calls > 0, is_guest_room=manager.is_guest_room
            ),
            owner_cookie_middleware,
            make_ip_rate_middleware(cfg.api_ip_rpm),
        ],
    )
    app[SETTINGS_KEY] = cfg
    app[MANAGER_KEY] = manager
    app[LIMITER_KEY] = limiter
    app[AUTOTALK_KEY] = autotalk_svc
    app[MEMORY_KEY] = memory_svc
    app[GREETING_KEY] = greeting_svc

    async def on_cleanup(_app: web.Application) -> None:
        for room in list(manager.rooms.values()):
            await room.close()
        await autotalk_svc.close()
        await memory_svc.close()
        await premium_tts.close()
        await transliterator.close()
        await llm_translator.close()
        await translator.close()

    async def on_startup(_app: web.Application) -> None:
        if cfg.tts_pronunciation_dict and cfg.sarvam_api_key:
            await ensure_pronunciation_dict(cfg)

    app.on_startup.append(on_startup)
    app.on_cleanup.append(on_cleanup)

    async def index(_request: web.Request) -> web.FileResponse:
        return web.FileResponse(WEB_DIR / "index.html")

    async def test_page(_request: web.Request) -> web.FileResponse:
        return web.FileResponse(WEB_DIR / "test.html")

    async def privacy_page(_request: web.Request) -> web.FileResponse:
        return web.FileResponse(WEB_DIR / "privacy.html")

    async def call_page(request: web.Request) -> web.StreamResponse:
        room = request.match_info.get("room", "")
        if ".." in room or "/" in room or "\\" in room:
            return web.Response(status=404, text="Not found")
        return web.FileResponse(WEB_DIR / "call.html")

    async def manifest(_request: web.Request) -> web.FileResponse:
        return web.FileResponse(WEB_DIR / "manifest.json", headers={"Content-Type": "application/manifest+json"})

    async def service_worker(_request: web.Request) -> web.FileResponse:
        return web.FileResponse(WEB_DIR / "sw.js", headers={"Content-Type": "application/javascript"})

    async def api_languages(_request: web.Request) -> web.Response:
        return web.json_response({"languages": public_language_list()})

    async def api_twilio_twiml(request: web.Request) -> web.Response:
        from .twilio_bridge import build_twiml_response

        room_id = request.query.get("room", "default")
        host = request.headers.get("Host", f"127.0.0.1:{cfg.port}")
        scheme = "wss" if request.headers.get("X-Forwarded-Proto") == "https" else "ws"
        xml = build_twiml_response(f"{scheme}://{host}/twilio/ws/{room_id}")
        return web.Response(text=xml, content_type="application/xml")

    async def ws_twilio(request: web.Request) -> web.WebSocketResponse:
        from .twilio_bridge import TwilioMediaBridge

        room_id = request.match_info["room"]
        ws = web.WebSocketResponse(max_msg_size=1024 * 1024, heartbeat=WS_HEARTBEAT_S)
        await ws.prepare(request)
        room = manager.get(room_id)
        if room is None:
            room = manager.create_room("en-IN", "kn-IN")

        async def _on_pcm(_pcm16k: bytes) -> None:
            # Ready to route straight into CallRoom callee STT when Twilio creds are enabled.
            pass

        bridge = TwilioMediaBridge(ws, on_audio_pcm16k=_on_pcm)
        await bridge.run()
        return ws

    async def api_status(request: web.Request) -> web.Response:
        from .twilio_bridge import twilio_configured

        if is_guest(request):
            return web.json_response(
                {
                    "app": "Calls Translator",
                    "guest": True,
                    "live_ready": bool(cfg.sarvam_api_key) and not cfg.demo_disabled,
                    "limits": guest_limiter.status(),
                }
            )
        usage = summarize_usage(cfg.usage_path, starting_credits=cfg.starting_credits)
        return web.json_response(
            {
                "app": "Calls Translator",
                "live_ready": bool(cfg.sarvam_api_key) and not cfg.demo_disabled,
                "limits": limiter.status(),
                "twilio_configured": twilio_configured(),
                "targets_ms": {
                    "direct": cfg.target_direct_ms,
                    "translate": cfg.target_translate_ms,
                    "tts_ttfa": cfg.target_tts_ttfa_ms,
                },
                "active_rooms": manager.active_count(),
                "turn_health": manager.turn_health_snapshot(),
                "models": get_router().snapshot(),
                "max_concurrent_rooms": cfg.max_concurrent_rooms,
                "usage": {
                    "today_credits": usage.today_credits,
                    "remaining_credits": usage.remaining_credits,
                    "freeze_active": usage.freeze_active,
                },
            }
        )

    async def api_create_room(request: web.Request) -> web.Response:
        guest = is_guest(request)
        if guest and manager.active_count(guests_only=True) >= cfg.guest_max_rooms:
            return web.json_response(
                {"error": "Other people are testing right now. Please try again in a minute."}, status=503
            )
        if not manager.can_accept_room():
            return web.json_response(
                {
                    "error": (
                        f"All {cfg.max_concurrent_rooms} live call slots are busy right now. "
                        "Please try again in a minute."
                    )
                },
                status=503,
            )
        allowed, reason = (guest_limiter if guest else limiter).check_and_allow(_client_ip(request))
        if not allowed:
            return web.json_response({"error": reason}, status=429)
        try:
            body = await request.json()
        except Exception:
            body = {}
        if not isinstance(body, dict):
            return web.json_response({"error": "JSON body must be an object."}, status=400)
        try:
            lang_a = normalize_lang(body.get("lang_a", "en-IN"), allow_auto=False)
            lang_b = normalize_lang(body.get("lang_b", "kn-IN"), allow_auto=True)
        except ValueError as exc:
            return web.json_response({"error": str(exc)}, status=400)
        gate_mode = body.get("gate_mode", "aec+gate")
        if gate_mode not in ("aec+gate", "aec_only"):
            gate_mode = "aec+gate"
        room = manager.create_room(
            lang_a,
            lang_b,
            gate_mode=gate_mode,
            caller_voice=body.get("caller_voice"),
            callee_voice=body.get("callee_voice"),
            clone_voice=bool(body.get("clone_voice", False)),
            guest=guest,
        )
        callee_url = _callee_url(room.room_id)
        return web.json_response(
            {
                "room_id": room.room_id,
                "lang_a": room.lang_a,
                "lang_b": room.lang_b,
                "voices": dict(room.voices),
                "caller_url": f"/call/{room.room_id}?role=caller",
                "callee_url": callee_url,
            },
            status=201,
        )

    def _callee_url(room_id: str) -> str:
        # The one-tap link for the other person. It carries the access key so a locked demo still opens;
        # every route that returns it is itself behind the access lock.
        url = f"/call/{room_id}?role=callee"
        if access_key and not manager.is_guest_room(room_id):  # a guest must never see the key
            url += f"&key={urllib.parse.quote(access_key, safe='')}"
        return url

    async def api_get_room(request: web.Request) -> web.Response:
        room = manager.get(request.match_info["room"])
        if room is None:
            return web.json_response({"error": "Room not found."}, status=404)
        return web.json_response({**room.resolved_info(), "callee_url": _callee_url(room.room_id)})

    async def api_decline_room(request: web.Request) -> web.Response:
        room = manager.get(request.match_info["room"])
        if room is None or room.ended:
            return web.json_response({"error": "Room not found."}, status=404)
        if "callee" in room.sockets or room.callee_ever_joined:
            # The callee already answered (even if currently reconnecting); a stray decline must not end a live call.
            return web.json_response({"error": "Call already answered."}, status=409)
        room.declined = True
        await room.send_json("caller", {"type": "declined"})
        return web.json_response({"ok": True, "declined": True})

    async def ws_call(request: web.Request) -> web.WebSocketResponse:
        room_id = request.match_info["room"]
        role = request.match_info["role"]
        room = manager.get(room_id)
        # Proxies and tunnels (Cloudflare drops a WebSocket after ~100 s with no traffic) close quiet
        # calls; a ping every 25 s keeps a muted or listening leg open.
        ws = web.WebSocketResponse(max_msg_size=1024 * 1024, heartbeat=WS_HEARTBEAT_S)
        await ws.prepare(request)
        if room is None:
            await ws.send_json({"type": "error", "message": "Room not found."})
            await ws.close(code=4404, message=b"room not found")  # client treats 4404 as final
            return ws
        if limiter.disabled:
            await ws.send_json({"type": "error", "message": "Demo is temporarily paused."})
            await ws.close()
            return ws
        await room.handle_participant(role, ws)
        return ws

    async def autotalk_page(_request: web.Request) -> web.FileResponse:
        return web.FileResponse(WEB_DIR / "autotalk.html")

    def _guard(request: web.Request) -> web.Response | None:
        allowed, reason = limiter.check_and_allow(_client_ip(request))
        if not allowed:
            return web.json_response({"error": reason}, status=429)
        return None

    def _at_dict(msg) -> dict:
        """Auto-talk message dict; with ACCESS_KEY set, the share link carries the one-tap unlock."""
        d = msg.to_dict()
        if access_key and d.get("share_url"):
            d["share_url"] += f"?key={urllib.parse.quote(access_key, safe='')}"
        return d

    async def api_autotalk_list(request: web.Request) -> web.Response:
        msgs = autotalk_store.list_all(owner=_owner(request))
        return web.json_response({"messages": [_at_dict(m) for m in msgs]})

    async def api_autotalk_create(request: web.Request) -> web.Response:
        try:
            body = await _json_object(request)
            check_input_size(str(body.get("text", "")), str(body.get("audio_b64", "")))
        except web.HTTPException:
            raise
        except ValueError as exc:
            return web.json_response({"error": str(exc)}, status=400)
        except Exception:
            return web.json_response({"error": "Invalid JSON body."}, status=400)
        if (blocked := _guard(request)) is not None:
            return blocked
        try:
            msg = await autotalk_svc.create_message(
                lang_a=body.get("lang_a", "en-IN"),
                lang_b=body.get("lang_b", "kn-IN"),
                text=str(body.get("text", "")),
                audio_b64=str(body.get("audio_b64", "")),
                owner=_owner(request),
            )
            return web.json_response(_at_dict(msg), status=201)
        except ValueError as exc:
            return web.json_response({"error": str(exc)}, status=400)
        except Exception as exc:
            return web.json_response({"error": str(exc)}, status=502)

    async def api_autotalk_get(request: web.Request) -> web.Response:
        msg = autotalk_store.get(request.match_info["msg_id"])
        if msg is None:
            return web.json_response({"error": "Message not found."}, status=404)
        return web.json_response(_at_dict(msg))

    async def api_autotalk_delete(request: web.Request) -> web.Response:
        msg_id = request.match_info["msg_id"]
        if not autotalk_store.delete(msg_id, owner=_owner(request)):
            return web.json_response({"error": "Message not found."}, status=404)
        return web.json_response({"deleted": True, "msg_id": msg_id})

    async def api_autotalk_audio(request: web.Request) -> web.Response:
        msg_id = request.match_info["msg_id"]
        kind = request.match_info["kind"]
        try:
            wav = autotalk_store.read_audio(msg_id, kind)
        except ValueError:
            return web.json_response({"error": "Invalid audio kind."}, status=400)
        if wav is None:
            return web.json_response({"error": "Audio not found."}, status=404)
        return web.Response(body=wav, content_type="audio/wav", headers={"Cache-Control": "public, max-age=86400"})

    async def api_autotalk_reply(request: web.Request) -> web.Response:
        msg_id = request.match_info["msg_id"]
        if autotalk_store.get(msg_id) is None:
            return web.json_response({"error": "Message not found."}, status=404)
        if (blocked := _guard(request)) is not None:
            return blocked
        try:
            body = await _json_object(request)
            msg = await autotalk_svc.submit_reply(
                msg_id,
                text=str(body.get("text", "")),
                audio_b64=str(body.get("audio_b64", "")),
            )
            return web.json_response(_at_dict(msg))
        except web.HTTPException:
            raise
        except KeyError:
            return web.json_response({"error": "Message not found."}, status=404)
        except ValueError as exc:
            return web.json_response({"error": str(exc)}, status=400)
        except Exception as exc:
            return web.json_response({"error": str(exc)}, status=502)

    async def memories_page(_request: web.Request) -> web.FileResponse:
        return web.FileResponse(WEB_DIR / "memory.html")

    async def api_memories_list(request: web.Request) -> web.Response:
        owner = _owner(request)
        return web.json_response(
            {
                "memories": [m.to_dict() for m in memory_store.list_memories(owner=owner)],
                "reminders": [r.to_dict() for r in memory_store.list_reminders(owner=owner)],
                "streak": memory_store.streak(owner=owner),
            }
        )

    async def api_memories_create(request: web.Request) -> web.Response:
        if (blocked := _guard(request)) is not None:
            return blocked
        try:
            body = await _json_object(request)
            transcript = body.get("transcript") or []
            if not isinstance(transcript, list):
                raise ValueError("transcript must be a list")
            mem, rems = await memory_svc.create_memory(
                owner=_owner(request),
                room_id=str(body.get("room_id", "manual"))[:32],
                lang_a=body.get("lang_a", "en-IN"),
                lang_b=body.get("lang_b", "kn-IN"),
                transcript=transcript,
                source=str(body.get("source", "call"))[:16],
                synthesize_recap=bool(body.get("synthesize_recap", True)),
            )
            return web.json_response(
                {
                    "memory": mem.to_dict(),
                    "reminders": [r.to_dict() for r in rems],
                    "streak": memory_store.streak(owner=_owner(request)),
                },
                status=201,
            )
        except web.HTTPException:
            raise
        except ValueError as exc:
            return web.json_response({"error": str(exc)}, status=400)
        except Exception as exc:
            return web.json_response({"error": str(exc)}, status=502)

    async def api_room_memory(request: web.Request) -> web.Response:
        room = manager.get(request.match_info["room"])
        if room is None:
            return web.json_response({"error": "Room not found."}, status=404)
        owner = _owner(request)
        key = (room.room_id, owner)
        existing = memory_store.get_memory(saved_room_memories.get(key, ""))
        if existing is not None:  # idempotent: one summary (one LLM + TTS spend) per device per call
            return web.json_response(
                {"memory": existing.to_dict(), "reminders": [], "streak": memory_store.streak(owner=owner)}
            )
        mem, rems = await memory_svc.create_memory(
            owner=owner,
            room_id=room.room_id,
            lang_a=room.lang_a,
            lang_b=room.lang_b,
            transcript=[e.to_dict() for e in room.transcript_log],
            source="call",
        )
        saved_room_memories[key] = mem.memory_id
        return web.json_response(
            {"memory": mem.to_dict(), "reminders": [r.to_dict() for r in rems], "streak": memory_store.streak(owner=owner)},
            status=201,
        )

    async def api_memory_get(request: web.Request) -> web.Response:
        # Share links: readable by unguessable id from any device (lists stay owner-scoped).
        mem = memory_store.get_memory(request.match_info["memory_id"])
        if mem is None:
            return web.json_response({"error": "Memory not found."}, status=404)
        return web.json_response(mem.to_dict())

    async def api_memory_delete(request: web.Request) -> web.Response:
        memory_id = request.match_info["memory_id"]
        owner = _owner(request)
        if not memory_store.delete_memory(memory_id, owner=owner):
            return web.json_response({"error": "Memory not found."}, status=404)
        for k in [k for k, mid in saved_room_memories.items() if mid == memory_id and k[1] == owner]:
            saved_room_memories.pop(k, None)
        return web.json_response({"deleted": True, "memory_id": memory_id})

    async def api_memory_recap(request: web.Request) -> web.Response:
        memory_id = request.match_info["memory_id"]
        if memory_store.get_memory(memory_id) is None:
            return web.json_response({"error": "Recap audio not found."}, status=404)
        wav = memory_store.read_recap(memory_id)
        if wav is None:
            return web.json_response({"error": "Recap audio not found."}, status=404)
        # A family's voice recap: never stored by shared caches.
        return web.Response(body=wav, content_type="audio/wav", headers={"Cache-Control": "private, max-age=86400"})

    async def api_reminder_toggle(request: web.Request) -> web.Response:
        rem = memory_store.toggle_reminder(request.match_info["reminder_id"], owner=_owner(request))
        if rem is None:
            return web.json_response({"error": "Reminder not found."}, status=404)
        return web.json_response(rem.to_dict())

    async def try_page(_request: web.Request) -> web.FileResponse:
        return web.FileResponse(WEB_DIR / "try.html")

    async def api_demo_asset(request: web.Request) -> web.Response:
        clip_id = request.match_info["clip_id"]
        allowed_ids = {t.clip_id for t in DEFAULT_DEMO_SCRIPT}
        if clip_id not in allowed_ids:
            return web.json_response({"error": "Demo clip not found."}, status=404)
        wav_path = DEMO_ASSETS_DIR / f"{clip_id}.wav"
        if not wav_path.is_file():
            return web.json_response({"error": "Demo clip missing."}, status=404)
        return web.Response(
            body=wav_path.read_bytes(),
            content_type="audio/wav",
            headers={"Cache-Control": "public, max-age=86400"},
        )

    async def api_greeting(request: web.Request) -> web.Response:
        raw_lang = request.match_info["lang"]
        try:
            lang_code = normalize_lang(raw_lang, allow_auto=False)
        except ValueError:
            return web.json_response({"error": "Unsupported language."}, status=400)
        cached = greeting_svc.get_cached(lang_code)
        if cached is not None:
            return web.Response(
                body=cached,
                content_type="audio/wav",
                headers={"Cache-Control": "public, max-age=604800", "X-Greeting-Cache": "hit"},
            )
        if (blocked := _guard(request)) is not None:
            return blocked
        try:
            wav, hit, _src = await greeting_svc.get_or_synthesize(lang_code)
        except Exception as exc:
            return web.json_response({"error": f"Greeting unavailable: {exc}"}, status=502)
        return web.Response(
            body=wav,
            content_type="audio/wav",
            headers={"Cache-Control": "public, max-age=604800", "X-Greeting-Cache": "hit" if hit else "miss"},
        )

    async def api_demo_script(_request: web.Request) -> web.Response:
        return web.json_response({"turns": clip_cache_status(cfg)})

    async def api_demo_run(request: web.Request) -> web.Response:
        if (blocked := _guard(request)) is not None:
            return blocked
        try:
            report = await run_scripted_demo(create_app(cfg), cfg, memory_svc, owner=_owner(request))
            return web.json_response(report)
        except Exception as exc:
            return web.json_response({"error": str(exc)}, status=502)

    app.router.add_get("/", index)
    app.router.add_get("/test", test_page)
    app.router.add_get("/privacy", privacy_page)
    app.router.add_get("/try", try_page)
    app.router.add_get("/call/{room}", call_page)
    app.router.add_get("/autotalk", autotalk_page)
    app.router.add_get("/autotalk/{msg_id}", autotalk_page)
    app.router.add_get("/memories", memories_page)
    app.router.add_get("/manifest.json", manifest)
    app.router.add_get("/sw.js", service_worker)
    app.router.add_static("/static", WEB_DIR)
    app.router.add_get("/api/languages", api_languages)
    app.router.add_get("/api/status", api_status)
    app.router.add_post("/api/rooms", api_create_room)
    app.router.add_get("/api/rooms/{room}", api_get_room)
    app.router.add_post("/api/rooms/{room}/decline", api_decline_room)
    app.router.add_post("/api/rooms/{room}/memory", api_room_memory)
    app.router.add_get("/api/autotalk", api_autotalk_list)
    app.router.add_post("/api/autotalk", api_autotalk_create)
    app.router.add_get("/api/autotalk/{msg_id}", api_autotalk_get)
    app.router.add_delete("/api/autotalk/{msg_id}", api_autotalk_delete)
    app.router.add_get("/api/autotalk/{msg_id}/audio/{kind}", api_autotalk_audio)
    app.router.add_post("/api/autotalk/{msg_id}/reply", api_autotalk_reply)
    app.router.add_get("/api/memories", api_memories_list)
    app.router.add_post("/api/memories", api_memories_create)
    app.router.add_get("/api/memories/{memory_id}", api_memory_get)
    app.router.add_delete("/api/memories/{memory_id}", api_memory_delete)
    app.router.add_get("/api/memories/{memory_id}/recap", api_memory_recap)
    app.router.add_post("/api/reminders/{reminder_id}/toggle", api_reminder_toggle)
    app.router.add_get("/api/demo/script", api_demo_script)
    app.router.add_get("/api/demo/assets/{clip_id}", api_demo_asset)
    app.router.add_post("/api/demo/run", api_demo_run)
    app.router.add_get("/api/greeting/{lang}", api_greeting)
    app.router.add_post("/twilio/twiml", api_twilio_twiml)
    app.router.add_get("/twilio/twiml", api_twilio_twiml)
    app.router.add_get("/twilio/ws/{room}", ws_twilio)
    app.router.add_get("/ws/call/{room}/{role}", ws_call)
    return app


def _enable_app_logs() -> None:
    """Show this app's own info logs only: access logs would record the ?key= in shared links."""
    log = logging.getLogger("calls_translator")
    if not log.handlers:
        log.addHandler(logging.StreamHandler())
    log.setLevel(logging.INFO)
    log.propagate = False


def main() -> None:
    _enable_app_logs()
    cfg = Settings.from_env()
    print(f"Calls Translator starting on http://{cfg.host}:{cfg.port} (VAD={cfg.vad_silence_ms}ms, hangover={cfg.echo_hangover_ms}ms)")
    web.run_app(create_app(cfg), host=cfg.host, port=cfg.port, print=None)


if __name__ == "__main__":
    main()
