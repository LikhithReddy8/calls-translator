"""Call WebSockets send pings so tunnels/proxies don't drop a quiet leg (Cloudflare cuts idle WS at ~100 s)."""

from __future__ import annotations

import asyncio
from pathlib import Path
import sys
import tempfile
import unittest

import aiohttp
from aiohttp import web

APP_DIR = Path(__file__).resolve().parent.parent
if str(APP_DIR) not in sys.path:
    sys.path.insert(0, str(APP_DIR))

from calls_translator import config, server  # noqa: E402


def _settings(td: str) -> config.Settings:
    return config.Settings(
        sarvam_api_key="dummy", host="127.0.0.1", port=0, vad_silence_ms=200, echo_hangover_ms=250,
        speculative_min_stable=2, enable_speculative=False, enable_clause_tts=True,
        translator_engine="llm_stream", utterance_merge_ms=600, max_call_seconds=180,
        max_daily_calls=20, max_calls_per_ip_day=20, demo_disabled=False,
        usage_path=Path(td) / "usage.jsonl", cache_dir=Path(td) / "caches",
    )


class TestWsHeartbeat(unittest.TestCase):
    def test_heartbeat_is_below_cloudflare_idle_cutoff(self) -> None:
        self.assertLess(server.WS_HEARTBEAT_S, 100)

    def test_call_socket_receives_a_ping_while_idle(self) -> None:
        async def run() -> None:
            with tempfile.TemporaryDirectory() as td:
                orig = server.WS_HEARTBEAT_S
                server.WS_HEARTBEAT_S = 0.3
                try:
                    app = server.create_app(_settings(td))
                    runner = web.AppRunner(app)
                    await runner.setup()
                    site = web.TCPSite(runner, "127.0.0.1", 0)
                    await site.start()
                    port = site._server.sockets[0].getsockname()[1]
                    try:
                        async with aiohttp.ClientSession() as s:
                            async with s.post(f"http://127.0.0.1:{port}/api/rooms", json={"lang_a": "en-IN", "lang_b": "kn-IN"}) as r:
                                room = (await r.json())["room_id"]
                            # autoping=False so the test sees the server's PING frames itself.
                            async with s.ws_connect(f"http://127.0.0.1:{port}/ws/call/{room}/caller", autoping=False) as ws:
                                got_ping = False
                                deadline = asyncio.get_running_loop().time() + 3
                                while asyncio.get_running_loop().time() < deadline:
                                    try:
                                        msg = await asyncio.wait_for(ws.receive(), timeout=1.0)
                                    except asyncio.TimeoutError:
                                        continue
                                    if msg.type == aiohttp.WSMsgType.PING:
                                        got_ping = True
                                        await ws.pong(msg.data)
                                        break
                                    if msg.type in (aiohttp.WSMsgType.CLOSE, aiohttp.WSMsgType.CLOSED, aiohttp.WSMsgType.ERROR):
                                        break
                                self.assertTrue(got_ping, "server never pinged an idle call socket")
                    finally:
                        await runner.cleanup()
                finally:
                    server.WS_HEARTBEAT_S = orig

        asyncio.run(run())
