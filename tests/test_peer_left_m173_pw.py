"""M173 (zero API): Playwright test for peer-left banner, rejoin, aria-live, and 48px End button."""

from __future__ import annotations

import asyncio
from pathlib import Path
import sys
import tempfile
import time
import unittest
from unittest.mock import patch

import aiohttp
from aiohttp import web
import pytest
pytest.importorskip("playwright")  # skip (not error) when Playwright is missing, even if the file is named on the command line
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


class TestPeerLeftM173PW(unittest.TestCase):
    def test_peer_left_banner_shows_in_kannada_hides_on_rejoin_and_hangup_cleans_up(self):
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
                            await ctx.add_init_script("""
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
                            """)
                            try:
                                r = await ctx.request.post(
                                    f"{base}/api/rooms",
                                    data={"lang_a": "en-IN", "lang_b": "kn-IN", "clone_voice": True},
                                )
                                self.assertEqual(r.status, 201)
                                rid = (await r.json())["room_id"]

                                page = await ctx.new_page()
                                await page.goto(
                                    f"{base}/call/{rid}?role=callee&lang=kn-IN",
                                    wait_until="domcontentloaded",
                                )
                                await page.wait_for_function(
                                    "() => document.documentElement.lang === 'kn'",
                                    timeout=5000,
                                )
                                self.assertEqual(
                                    await page.locator("#stateText").get_attribute("aria-live"),
                                    "polite",
                                )

                                # Answer call as callee
                                await page.locator("#answerBtn").click()
                                await page.locator("#activeControls").wait_for(state="visible", timeout=5000)

                                kn = await page.evaluate("() => window.CT_GET_LOCALE('kn-IN')")
                                banner = page.locator("#peerLeftBanner")
                                self.assertTrue(await banner.is_hidden())

                                # Caller joins via raw WS, then leaves
                                async with aiohttp.ClientSession() as sess:
                                    ws_caller = await sess.ws_connect(f"{base}/ws/call/{rid}/caller")
                                    await asyncio.sleep(0.2)
                                    self.assertTrue(await banner.is_hidden())

                                    await ws_caller.close()
                                    await banner.wait_for(state="visible", timeout=5000)
                                    got_txt = (await page.locator("#peerLeftText").text_content() or "").strip()
                                    self.assertEqual(got_txt, kn["peerLeft"])
                                    btn_box = await page.locator("#peerLeftHangupBtn").bounding_box()
                                    self.assertIsNotNone(btn_box)
                                    self.assertGreaterEqual(btn_box["height"], 48)
                                    # Call must still be active (reconnects must not auto-end)
                                    self.assertTrue(await page.locator("#activeControls").is_visible())

                                    # Caller rejoins -> banner hides again
                                    ws_caller2 = await sess.ws_connect(f"{base}/ws/call/{rid}/caller")
                                    await banner.wait_for(state="hidden", timeout=5000)

                                    # Caller leaves again -> elder taps End call -> big Home button visible, consent hidden
                                    await ws_caller2.close()
                                    await banner.wait_for(state="visible", timeout=5000)
                                    await page.locator("#peerLeftHangupBtn").click()
                                    await page.locator("#afterCallHomeBtn").wait_for(state="visible", timeout=5000)
                                    self.assertTrue(await page.locator("#ownVoiceAsk").is_hidden())
                                    self.assertTrue(await page.locator("#ownVoiceNote").is_hidden())
                                    home_box = await page.locator("#afterCallHomeBtn").bounding_box()
                                    self.assertGreaterEqual(home_box["height"], 48)

                                await page.close()

                                # M174: localized generic error (raw message only in console) and limit_reached in kn-IN
                                r2 = await ctx.request.post(
                                    f"{base}/api/rooms",
                                    data={"lang_a": "en-IN", "lang_b": "kn-IN", "clone_voice": False},
                                )
                                self.assertEqual(r2.status, 201)
                                rid2 = (await r2.json())["room_id"]
                                room2 = app[server.MANAGER_KEY].get(rid2)
                                self.assertIsNotNone(room2)

                                page2 = await ctx.new_page()
                                console_msgs: list[str] = []
                                page2.on("console", lambda m: console_msgs.append(m.text))
                                await page2.goto(
                                    f"{base}/call/{rid2}?role=callee&lang=kn-IN",
                                    wait_until="domcontentloaded",
                                )
                                await page2.wait_for_function(
                                    "() => document.documentElement.lang === 'kn'",
                                    timeout=5000,
                                )
                                await page2.locator("#answerBtn").click()
                                await page2.locator("#activeControls").wait_for(state="visible", timeout=5000)

                                await room2.broadcast_json({"type": "error", "message": "RAW_SERVER_DETAIL_M174"})
                                toast = page2.locator("#toast")
                                await toast.wait_for(state="visible", timeout=5000)
                                self.assertEqual((await toast.text_content() or "").strip(), kn["callError"])
                                self.assertNotIn("RAW_SERVER_DETAIL_M174", await toast.text_content() or "")
                                self.assertTrue(any("RAW_SERVER_DETAIL_M174" in t for t in console_msgs))

                                async with aiohttp.ClientSession() as sess:
                                    ws_c = await sess.ws_connect(f"{base}/ws/call/{rid2}/caller")
                                    await asyncio.sleep(0.1)
                                    room2.started_at = time.monotonic() - cfg.max_call_seconds - 5
                                    await ws_c.send_json({"type": "ping"})
                                    await page2.locator("#afterCallHomeBtn").wait_for(state="visible", timeout=5000)
                                    toast_limit = (await toast.text_content() or "").strip()
                                    self.assertEqual(toast_limit, kn["limitReached"])
                                    self.assertNotIn("Demo call time limit reached", toast_limit)
                                    await ws_c.close()

                                await page2.close()
                            finally:
                                await ctx.close()
                        finally:
                            await browser.close()
                finally:
                    await runner.cleanup()

        asyncio.run(run())


if __name__ == "__main__":
    unittest.main()
