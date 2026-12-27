"""Zero-API Playwright tests for M59 network-drop resilience & reconnect."""

from __future__ import annotations

import asyncio
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

from aiohttp.test_utils import TestServer
import pytest
pytest.importorskip("playwright")  # skip (not error) when Playwright is missing, even if the file is named on the command line
from playwright.async_api import async_playwright

APP_DIR = Path(__file__).resolve().parent.parent
if str(APP_DIR) not in sys.path:
    sys.path.insert(0, str(APP_DIR))

from calls_translator import config, server  # noqa: E402


class _DummySTT:
    def __init__(self, *args, **kwargs):
        self.closed = False

    async def connect(self):
        return None

    async def send_audio(self, _pcm: bytes):
        return None

    def flush_usage(self, **_kwargs):
        return None

    async def close(self, **_kwargs):
        self.closed = True


class _DummyTTS:
    def __init__(self, *args, **kwargs):
        self.closed = False

    async def connect(self):
        return None

    async def close(self, **_kwargs):
        self.closed = True


class _DummyLLM:
    def __init__(self, *args, **kwargs):
        pass

    async def warm_route(self, *_args, **_kwargs):
        return None

    async def close(self):
        return None


class _DummyTr:
    def __init__(self, *args, **kwargs):
        pass

    async def close(self):
        return None


class TestReconnectPW(unittest.TestCase):
    def test_3s_drop_rejoins_and_20s_drop_shows_clear_message(self):
        async def run():
            with tempfile.TemporaryDirectory() as td, \
                 patch("calls_translator.room.PersistentSTTStream", _DummySTT), \
                 patch("calls_translator.room.PersistentTTSStream", _DummyTTS), \
                 patch("calls_translator.server.StreamingLLMTranslator", _DummyLLM), \
                 patch("calls_translator.server.TranslateClient", _DummyTr):
                cfg = config.Settings(
                    sarvam_api_key="test",
                    host="127.0.0.1",
                    port=0,
                    vad_silence_ms=200,
                    echo_hangover_ms=250,
                    speculative_min_stable=2,
                    enable_speculative=True,
                    enable_clause_tts=True,
                    translator_engine="llm_stream",
                    utterance_merge_ms=600,
                    max_call_seconds=180,
                    max_daily_calls=20,
                    max_calls_per_ip_day=10,
                    demo_disabled=False,
                    usage_path=Path(td) / "usage.jsonl",
                    cache_dir=Path(td) / "caches",
                )
                app = server.create_app(cfg)
                async with TestServer(app) as srv:
                    base = str(srv.make_url("")).rstrip("/")
                    async with async_playwright() as p:
                        browser = await p.chromium.launch(
                            args=[
                                "--use-fake-ui-for-media-stream",
                                "--use-fake-device-for-media-stream",
                            ]
                        )
                        caller_ctx = await browser.new_context(permissions=["microphone"])
                        callee_ctx = await browser.new_context(permissions=["microphone"])
                        caller = await caller_ctx.new_page()
                        callee = await callee_ctx.new_page()

                        # Create room via API
                        resp = await caller_ctx.request.post(
                            f"{base}/api/rooms",
                            data={"lang_a": "en-IN", "lang_b": "kn-IN"},
                        )
                        self.assertEqual(resp.status, 201)
                        room_id = (await resp.json())["room_id"]
                        room = app[server.MANAGER_KEY].get(room_id)
                        self.assertIsNotNone(room)

                        await caller.goto(f"{base}/call/{room_id}?role=caller", wait_until="networkidle")
                        await caller.click("#joinBtn")
                        await callee.goto(f"{base}/call/{room_id}?role=callee", wait_until="networkidle")
                        if await callee.locator("#answerBtn").is_visible():
                            await callee.click("#answerBtn")
                        else:
                            await callee.click("#joinBtn")

                        # Wait for both participants to join
                        for _ in range(40):
                            if len(room.sockets) == 2:
                                break
                            await asyncio.sleep(0.1)
                        self.assertEqual(set(room.sockets.keys()), {"caller", "callee"})

                        # 1) 3-second offline drop on callee -> Reconnecting... -> online rejoins same seat
                        await callee_ctx.set_offline(True)
                        # Close server-side callee WS to simulate immediate TCP drop on localhost
                        if "callee" in room.sockets:
                            await room.sockets["callee"].close()

                        # Callee UI must enter Reconnecting... state
                        reconn_seen = False
                        for _ in range(30):
                            st = (await callee.locator("#stateText").text_content() or "").strip()
                            if "Reconnect" in st or "ಮರುಸಂಪರ್ಕ" in st or "…" in st:
                                reconn_seen = True
                                break
                            await asyncio.sleep(0.1)
                        self.assertTrue(reconn_seen, "Expected Reconnecting... status on callee")

                        await asyncio.sleep(3.0)
                        await callee_ctx.set_offline(False)

                        # Callee should rejoin the same 'callee' seat and caller sees participants == 2
                        for _ in range(50):
                            if set(room.sockets.keys()) == {"caller", "callee"}:
                                active_vis = await callee.locator("#activeControls").is_visible()
                                if active_vis:
                                    break
                            await asyncio.sleep(0.1)
                        self.assertEqual(set(room.sockets.keys()), {"caller", "callee"})
                        r_info = await caller_ctx.request.get(f"{base}/api/rooms/{room_id}")
                        self.assertEqual(len((await r_info.json())["participants"]), 2)
                        self.assertTrue(await callee.locator("#activeControls").is_visible())

                        # 2) Prolonged drop (all 5 retries fail) -> clear message + #joinBtn visible/enabled
                        await callee_ctx.set_offline(True)
                        if "callee" in room.sockets:
                            await room.sockets["callee"].close()

                        # Wait up to 22 s for the 5 exponential-backoff retries (0.5+1+2+4+8 = 15.5s) to exhaust
                        ended_cleanly = False
                        for _ in range(110):
                            toast_vis = await callee.locator("#toast").is_visible()
                            join_vis = await callee.locator("#joinBtn").is_visible()
                            join_dis = await callee.locator("#joinBtn").is_disabled()
                            if toast_vis and join_vis and not join_dis:
                                ended_cleanly = True
                                break
                            await asyncio.sleep(0.2)
                        self.assertTrue(ended_cleanly, "Expected clear connection-lost toast and re-enabled #joinBtn")
                        toast_txt = (await callee.locator("#toast").text_content() or "").strip()
                        self.assertTrue("Connection lost" in toast_txt or "ಸಂಪರ್ಕ ಕಡಿತವಾಗಿದೆ" in toast_txt, toast_txt)

                        await browser.close()

        asyncio.run(run())


if __name__ == "__main__":
    unittest.main()
