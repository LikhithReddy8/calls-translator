"""M248 (zero API): Playwright check that elder is never stuck on Reconnecting after failed WS reconnects."""

from __future__ import annotations

import asyncio
from pathlib import Path
import sys
import tempfile
import unittest

from aiohttp import web
import pytest
pytest.importorskip("playwright")  # skip (not error) when Playwright is missing, even if the file is named on the command line
from playwright.async_api import async_playwright

APP_DIR = Path(__file__).resolve().parent.parent
if str(APP_DIR) not in sys.path:
    sys.path.insert(0, str(APP_DIR))

from calls_translator import config, server  # noqa: E402


class TestM248ReconnectDropPW(unittest.TestCase):
    def test_failing_ws_stops_reconnecting_shows_localized_drop_and_retry_opens_new_socket(self) -> None:
        async def run() -> None:
            with tempfile.TemporaryDirectory() as td:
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
                              const origSetTimeout = window.setTimeout.bind(window);
                              window.setTimeout = (fn, ms, ...args) => {
                                const capped = (typeof ms === 'number' && ms >= 400) ? 10 : ms;
                                return origSetTimeout(fn, capped, ...args);
                              };
                              window.__wsOpens = 0;
                              window.__closeCode = 1006;
                              window.WebSocket = class FailingWS {
                                constructor(url) {
                                  this.url = url;
                                  this.readyState = 0;
                                  this.binaryType = 'arraybuffer';
                                  window.__wsOpens += 1;
                                  origSetTimeout(() => {
                                    this.readyState = 3;
                                    if (this.onerror) this.onerror(new Event('error'));
                                    if (this.onclose) this.onclose({ code: window.__closeCode, wasClean: false });
                                  }, 5);
                                }
                                send() {}
                                close() { this.readyState = 3; }
                              };
                              window.WebSocket.CONNECTING = 0;
                              window.WebSocket.OPEN = 1;
                              window.WebSocket.CLOSING = 2;
                              window.WebSocket.CLOSED = 3;
                              window.AudioContext = class FakeAC {
                                constructor() { this.sampleRate = 16000; this.state = 'running'; this.currentTime = 0; this.destination = {}; }
                                async resume() {}
                                async close() {}
                                async decodeAudioData() { return { duration: 0.1 }; }
                                createOscillator() { return { type: '', frequency: { setValueAtTime() {} }, connect() {}, start() {}, stop() {} }; }
                                createGain() { return { gain: { setValueAtTime() {}, exponentialRampToValueAtTime() {} }, connect() {} }; }
                                createBuffer(c, l, r) { return { duration: l / r, copyToChannel() {} }; }
                                createBufferSource() { return { buffer: null, connect() {}, start() {}, stop() {}, onended: null }; }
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
                                    data={"lang_a": "en-IN", "lang_b": "kn-IN", "clone_voice": False},
                                )
                                self.assertEqual(r.status, 201)
                                rid = (await r.json())["room_id"]

                                # 1. Repeated 1006 failures: stops after 5 retries, shows connectionLost + toast + 48px+ joinBtn
                                page = await ctx.new_page()
                                await page.goto(f"{base}/call/{rid}?role=callee&lang=kn-IN", wait_until="domcontentloaded")
                                await page.wait_for_function("() => document.documentElement.lang === 'kn'", timeout=5000)
                                kn = await page.evaluate("() => window.CT_GET_LOCALE('kn-IN')")

                                await page.locator("#answerBtn").click()
                                await page.wait_for_function(
                                    "exp => document.getElementById('stateText').textContent.trim() === exp",
                                    arg=kn["connectionLost"],
                                    timeout=5000,
                                )
                                self.assertEqual(await page.evaluate("() => window.__wsOpens"), 6)
                                self.assertTrue(await page.locator("#toast").is_visible())
                                self.assertEqual((await page.locator("#toast").text_content() or "").strip(), kn["connectionLostToast"])
                                self.assertTrue(await page.locator("#joinBtn").is_visible())
                                self.assertTrue(await page.locator("#joinBtn").is_enabled())
                                box = await page.locator("#joinBtn").bounding_box()
                                self.assertIsNotNone(box)
                                self.assertGreaterEqual(box["height"], 48)

                                # Clicking retry resets attempts and opens a new socket
                                prev_opens = await page.evaluate("() => window.__wsOpens")
                                await page.locator("#joinBtn").click()
                                await page.wait_for_function(
                                    "prev => window.__wsOpens > prev",
                                    arg=prev_opens,
                                    timeout=5000,
                                )
                                await page.close()

                                # 2. Terminal close code (1008 closed/expired room) drops immediately without 5 retries
                                page2 = await ctx.new_page()
                                await page2.goto(f"{base}/call/{rid}?role=callee&lang=kn-IN", wait_until="domcontentloaded")
                                await page2.wait_for_function("() => document.documentElement.lang === 'kn'", timeout=5000)
                                await page2.evaluate("() => { window.__closeCode = 1008; }")
                                await page2.locator("#answerBtn").click()
                                await page2.wait_for_function(
                                    "exp => document.getElementById('stateText').textContent.trim() === exp",
                                    arg=kn["connectionLost"],
                                    timeout=5000,
                                )
                                self.assertEqual(await page2.evaluate("() => window.__wsOpens"), 1)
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
