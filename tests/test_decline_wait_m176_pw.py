"""M176 (zero API): Playwright test for caller waiting state and callee decline flow."""

from __future__ import annotations

import asyncio
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

import aiohttp
from aiohttp import web
from playwright.async_api import async_playwright

APP_DIR = Path(__file__).resolve().parent.parent
if str(APP_DIR) not in sys.path:
    sys.path.insert(0, str(APP_DIR))

from calls_translator import config, server  # noqa: E402


class _FakeSTT:
    def __init__(self, *a, **k) -> None:
        pass

    async def connect(self) -> None:
        return None

    async def send_audio(self, _data: bytes) -> None:
        return None

    async def finish(self) -> None:
        return None

    def flush_usage(self, note: str = "") -> None:
        return None

    async def close(self, note: str = "") -> None:
        return None

    async def events(self):
        await asyncio.sleep(30)
        if False:
            yield {}


class _FakeTTS:
    def __init__(self, *a, **k) -> None:
        pass

    async def connect(self) -> None:
        return None

    async def close(self) -> None:
        return None


_FAKE_MEDIA_INIT = """
  window.AudioContext = class FakeAC {
    constructor() { this.sampleRate = 16000; this.state = 'running'; this.currentTime = 0; this.destination = {}; }
    async resume() {}
    async close() {}
    async decodeAudioData() { return { duration: 0.1 }; }
    createOscillator() { return { type: '', frequency: { setValueAtTime() {} }, connect() {}, start() {}, stop() {} }; }
    createGain() { return { gain: { setValueAtTime() {}, exponentialRampToValueAtTime() {} }, connect() {} }; }
    createBuffer(c, l, r) { return { duration: l / r, copyToChannel() {} }; }
    createBufferSource() { return { buffer: null, connect() {}, start() {}, stop() {} }; }
    createMediaStreamSource() { return { connect() {}, disconnect() {} }; }
    createScriptProcessor() { return { connect() {}, disconnect() {}, onaudioprocess: null }; }
  };
  Object.defineProperty(navigator, 'mediaDevices', {
    value: { getUserMedia: async () => ({ getTracks: () => [{ stop() {} }] }) },
  });
"""


class TestDeclineAndWaitM176PW(unittest.TestCase):
    def test_caller_waiting_switches_to_listening_and_decline_shows_call_again(self):
        async def run():
            with tempfile.TemporaryDirectory() as td, \
                 patch("calls_translator.room.PersistentSTTStream", _FakeSTT), \
                 patch("calls_translator.room.PersistentTTSStream", _FakeTTS):
                cfg = config.Settings(
                    sarvam_api_key="",
                    host="127.0.0.1",
                    port=0,
                    vad_silence_ms=200,
                    echo_hangover_ms=250,
                    speculative_min_stable=2,
                    enable_speculative=False,
                    enable_clause_tts=True,
                    translator_engine="llm_stream",
                    utterance_merge_ms=600,
                    max_call_seconds=180,
                    max_daily_calls=20,
                    max_calls_per_ip_day=20,
                    demo_disabled=False,
                    usage_path=Path(td) / "usage.jsonl",
                    cache_dir=Path(td) / "caches",
                )
                app = server.create_app(cfg)
                runner = web.AppRunner(app)
                await runner.setup()
                site = web.TCPSite(runner, "127.0.0.1", 0)
                await site.start()
                base = f"http://127.0.0.1:{site._server.sockets[0].getsockname()[1]}"
                try:
                    async with async_playwright() as p:
                        browser = await p.chromium.launch(headless=True)
                        try:
                            ctx = await browser.new_context(viewport={"width": 390, "height": 844})
                            await ctx.add_init_script(_FAKE_MEDIA_INIT)
                            try:
                                r = await ctx.request.post(
                                    f"{base}/api/rooms",
                                    data={"lang_a": "en-IN", "lang_b": "hi-IN", "clone_voice": False},
                                )
                                self.assertEqual(r.status, 201)
                                rid = (await r.json())["room_id"]

                                caller = await ctx.new_page()
                                await caller.goto(f"{base}/call/{rid}?role=caller", wait_until="domcontentloaded")
                                await caller.locator("#joinBtn").click()
                                await caller.locator("#activeControls").wait_for(state="visible", timeout=5000)

                                en = await caller.evaluate("() => window.CT_GET_LOCALE('en-IN')")
                                # Before callee answers: must show waiting text, NOT Listening
                                state_text = (await caller.locator("#stateText").text_content() or "").strip()
                                self.assertEqual(state_text, en["waitingForPeer"])

                                # Callee opens incoming screen and taps Decline -> caller gets declined card
                                callee = await ctx.new_page()
                                await callee.goto(
                                    f"{base}/call/{rid}?role=callee&lang=hi-IN",
                                    wait_until="domcontentloaded",
                                )
                                await callee.locator("#declineBtn").click()
                                await caller.locator("#peerDeclinedCard").wait_for(state="visible", timeout=5000)
                                self.assertEqual(
                                    (await caller.locator("#peerDeclinedText").text_content() or "").strip(),
                                    en["peerDeclined"],
                                )
                                self.assertTrue(await caller.locator("#memoryBtn").is_hidden())
                                again_box = await caller.locator("#callAgainBtn").bounding_box()
                                home_box = await caller.locator("#afterCallHomeBtn").bounding_box()
                                self.assertGreaterEqual(again_box["height"], 48)
                                self.assertGreaterEqual(home_box["height"], 48)

                                # Clicking Call again opens a NEW room with the same languages (en-IN -> hi-IN)
                                await caller.locator("#callAgainBtn").click()
                                await caller.wait_for_function(
                                    "(oldId) => location.pathname.startsWith('/call/') && !location.pathname.includes(oldId)",
                                    arg=rid,
                                    timeout=5000,
                                )
                                new_rid = caller.url.split("/call/")[1].split("?")[0]
                                new_info = await (await ctx.request.get(f"{base}/api/rooms/{new_rid}")).json()
                                self.assertEqual(new_info["lang_a"], "en-IN")
                                self.assertEqual(new_info["lang_b"], "hi-IN")

                                # Waiting -> Listening when callee joins
                                await caller.locator("#joinBtn").click()
                                await caller.locator("#activeControls").wait_for(state="visible", timeout=5000)
                                self.assertEqual(
                                    (await caller.locator("#stateText").text_content() or "").strip(),
                                    en["waitingForPeer"],
                                )
                                async with aiohttp.ClientSession() as sess:
                                    ws_callee = await sess.ws_connect(f"{base}/ws/call/{new_rid}/callee")
                                    await caller.wait_for_function(
                                        "(lbl) => document.getElementById('stateText').textContent.trim() === lbl",
                                        arg=en["listening"],
                                        timeout=5000,
                                    )
                                    await ws_callee.close()

                                await callee.close()
                                await caller.close()
                            finally:
                                await ctx.close()
                        finally:
                            await browser.close()
                finally:
                    await runner.cleanup()

        asyncio.run(run())


if __name__ == "__main__":
    unittest.main()
