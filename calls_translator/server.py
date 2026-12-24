"""aiohttp server for Calls Translator (mobile-first PWA + dual-leg WS bridge)."""

from __future__ import annotations

from pathlib import Path
from aiohttp import web

from .autotalk import AutoTalkService, AutoTalkStore
from .config import Settings
from .languages import normalize_lang, public_language_list
from .pipeline import JudgeLimiter
from .room import RoomManager
from .sarvam_client import StreamingLLMTranslator, TranslateClient
from .usage import summarize_usage

WEB_DIR = Path(__file__).resolve().parent.parent / "web"
SETTINGS_KEY = web.AppKey("settings", Settings)
MANAGER_KEY = web.AppKey("manager", RoomManager)
LIMITER_KEY = web.AppKey("limiter", JudgeLimiter)
AUTOTALK_KEY = web.AppKey("autotalk", AutoTalkService)


def _client_ip(request: web.Request) -> str:
    forwarded = request.headers.get("CF-Connecting-IP") or request.headers.get("X-Forwarded-For", "")
    if forwarded:
        return forwarded.split(",")[0].strip()
    return request.remote or "local"


def create_app(settings: Settings | None = None) -> web.Application:
    cfg = settings or Settings.from_env()
    translator = TranslateClient(cfg)
    llm_translator = StreamingLLMTranslator(cfg, translator)
    limiter = JudgeLimiter(
        max_daily_calls=cfg.max_daily_calls,
        max_calls_per_ip_day=cfg.max_calls_per_ip_day,
        max_call_seconds=cfg.max_call_seconds,
        disabled=cfg.demo_disabled,
    )
    manager = RoomManager(cfg, translator, limiter, llm_translator=llm_translator)
    autotalk_store = AutoTalkStore(cfg.cache_dir / "autotalk")
    autotalk_svc = AutoTalkService(cfg, autotalk_store, llm_translator)

    app = web.Application(client_max_size=8 * 1024 * 1024)
    app[SETTINGS_KEY] = cfg
    app[MANAGER_KEY] = manager
    app[LIMITER_KEY] = limiter
    app[AUTOTALK_KEY] = autotalk_svc

    async def on_cleanup(_app: web.Application) -> None:
        for room in list(manager.rooms.values()):
            await room.close()
        await llm_translator.close()
        await translator.close()

    app.on_cleanup.append(on_cleanup)

    async def index(_request: web.Request) -> web.FileResponse:
        return web.FileResponse(WEB_DIR / "index.html")

    async def call_page(_request: web.Request) -> web.FileResponse:
        return web.FileResponse(WEB_DIR / "call.html")

    async def manifest(_request: web.Request) -> web.FileResponse:
        return web.FileResponse(WEB_DIR / "manifest.json", headers={"Content-Type": "application/manifest+json"})

    async def service_worker(_request: web.Request) -> web.FileResponse:
        return web.FileResponse(WEB_DIR / "sw.js", headers={"Content-Type": "application/javascript"})

    async def api_languages(_request: web.Request) -> web.Response:
        return web.json_response({"languages": public_language_list()})

    async def api_status(_request: web.Request) -> web.Response:
        usage = summarize_usage(cfg.usage_path, starting_credits=cfg.starting_credits)
        return web.json_response(
            {
                "app": "Calls Translator",
                "limits": limiter.status(),
                "targets_ms": {
                    "direct": cfg.target_direct_ms,
                    "translate": cfg.target_translate_ms,
                    "tts_ttfa": cfg.target_tts_ttfa_ms,
                },
                "active_rooms": sum(1 for r in manager.rooms.values() if not r.ended),
                "usage": {
                    "today_credits": usage.today_credits,
                    "remaining_credits": usage.remaining_credits,
                    "freeze_active": usage.freeze_active,
                },
            }
        )

    async def api_create_room(request: web.Request) -> web.Response:
        allowed, reason = limiter.check_and_allow(_client_ip(request))
        if not allowed:
            return web.json_response({"error": reason}, status=429)
        try:
            body = await request.json()
        except Exception:
            body = {}
        try:
            lang_a = normalize_lang(body.get("lang_a", "en-IN"), allow_auto=False)
            lang_b = normalize_lang(body.get("lang_b", "kn-IN"), allow_auto=True)
        except ValueError as exc:
            return web.json_response({"error": str(exc)}, status=400)
        gate_mode = body.get("gate_mode", "aec+gate")
        if gate_mode not in ("aec+gate", "aec_only"):
            gate_mode = "aec+gate"
        room = manager.create_room(lang_a, lang_b, gate_mode=gate_mode)
        return web.json_response(
            {
                "room_id": room.room_id,
                "lang_a": room.lang_a,
                "lang_b": room.lang_b,
                "caller_url": f"/call/{room.room_id}?role=caller",
                "callee_url": f"/call/{room.room_id}?role=callee",
            },
            status=201,
        )

    async def api_get_room(request: web.Request) -> web.Response:
        room = manager.get(request.match_info["room"])
        if room is None:
            return web.json_response({"error": "Room not found."}, status=404)
        return web.json_response(room.resolved_info())

    async def ws_call(request: web.Request) -> web.WebSocketResponse:
        room_id = request.match_info["room"]
        role = request.match_info["role"]
        room = manager.get(room_id)
        ws = web.WebSocketResponse(max_msg_size=1024 * 1024)
        await ws.prepare(request)
        if room is None:
            await ws.send_json({"type": "error", "message": "Room not found."})
            await ws.close()
            return ws
        if limiter.disabled:
            await ws.send_json({"type": "error", "message": "Demo is temporarily paused."})
            await ws.close()
            return ws
        await room.handle_participant(role, ws)
        return ws

    async def autotalk_page(_request: web.Request) -> web.FileResponse:
        return web.FileResponse(WEB_DIR / "autotalk.html")

    async def api_autotalk_list(_request: web.Request) -> web.Response:
        return web.json_response({"messages": [m.to_dict() for m in autotalk_store.list_all()]})

    async def api_autotalk_create(request: web.Request) -> web.Response:
        try:
            body = await request.json()
            msg = await autotalk_svc.create_message(
                lang_a=body.get("lang_a", "en-IN"),
                lang_b=body.get("lang_b", "kn-IN"),
                text=body.get("text", ""),
                audio_b64=body.get("audio_b64", ""),
            )
            return web.json_response(msg.to_dict(), status=201)
        except ValueError as exc:
            return web.json_response({"error": str(exc)}, status=400)
        except Exception as exc:
            return web.json_response({"error": str(exc)}, status=502)

    async def api_autotalk_get(request: web.Request) -> web.Response:
        msg = autotalk_store.get(request.match_info["msg_id"])
        if msg is None:
            return web.json_response({"error": "Message not found."}, status=404)
        return web.json_response(msg.to_dict())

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
        try:
            body = await request.json()
            msg = await autotalk_svc.submit_reply(
                msg_id,
                text=body.get("text", ""),
                audio_b64=body.get("audio_b64", ""),
            )
            return web.json_response(msg.to_dict())
        except KeyError:
            return web.json_response({"error": "Message not found."}, status=404)
        except ValueError as exc:
            return web.json_response({"error": str(exc)}, status=400)
        except Exception as exc:
            return web.json_response({"error": str(exc)}, status=502)

    app.router.add_get("/", index)
    app.router.add_get("/call/{room}", call_page)
    app.router.add_get("/autotalk", autotalk_page)
    app.router.add_get("/autotalk/{msg_id}", autotalk_page)
    app.router.add_get("/manifest.json", manifest)
    app.router.add_get("/sw.js", service_worker)
    app.router.add_static("/static", WEB_DIR)
    app.router.add_get("/api/languages", api_languages)
    app.router.add_get("/api/status", api_status)
    app.router.add_post("/api/rooms", api_create_room)
    app.router.add_get("/api/rooms/{room}", api_get_room)
    app.router.add_get("/api/autotalk", api_autotalk_list)
    app.router.add_post("/api/autotalk", api_autotalk_create)
    app.router.add_get("/api/autotalk/{msg_id}", api_autotalk_get)
    app.router.add_get("/api/autotalk/{msg_id}/audio/{kind}", api_autotalk_audio)
    app.router.add_post("/api/autotalk/{msg_id}/reply", api_autotalk_reply)
    app.router.add_get("/ws/call/{room}/{role}", ws_call)
    return app


def main() -> None:
    cfg = Settings.from_env()
    print(f"Calls Translator starting on http://{cfg.host}:{cfg.port} (VAD={cfg.vad_silence_ms}ms, hangover={cfg.echo_hangover_ms}ms)")
    web.run_app(create_app(cfg), host=cfg.host, port=cfg.port, print=None)


if __name__ == "__main__":
    main()
