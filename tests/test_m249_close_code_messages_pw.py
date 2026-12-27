"""M249 (zero API): Playwright check for WS close codes 4000 (moved to another screen) and 4404 (call link ended)."""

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


class TestM249CloseCodeMessagesPW(unittest.TestCase):
    def test_4000_and_4404_show_localized_messages_and_hide_retry(self) -> None:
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
                              window.__wsOpens = 0;
                              window.__closeCode = 4000;
                              window.WebSocket = class ClosingWS {
                                constructor(url) {
                                  this.url = url;
                                  this.readyState = 0;
                                  this.binaryType = 'arraybuffer';
                                  window.__wsOpens += 1;
                                  setTimeout(() => {
                                    this.readyState = 3;
                                    if (this.onclose) this.onclose({ code: window.__closeCode, wasClean: true });
                                  }, 10);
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

                                # 1. Close code 4000 -> movedToAnotherScreen, #joinBtn hidden, 1 WS open
                                page = await ctx.new_page()
                                await page.goto(f"{base}/call/{rid}?role=callee&lang=kn-IN", wait_until="domcontentloaded")
                                await page.wait_for_function("() => document.documentElement.lang === 'kn'", timeout=5000)
                                kn = await page.evaluate("() => window.CT_GET_LOCALE('kn-IN')")
                                all_locales = await page.evaluate("() => window.CT_I18N")
                                self.assertEqual(len(all_locales), 11)
                                for code, d in all_locales.items():
                                    self.assertTrue(d.get("movedToAnotherScreen"), f"missing movedToAnotherScreen for {code}")
                                    self.assertTrue(d.get("callLinkEnded"), f"missing callLinkEnded for {code}")

                                await page.locator("#answerBtn").click()
                                await page.wait_for_function(
                                    "exp => document.getElementById('stateText').textContent.trim() === exp",
                                    arg=kn["movedToAnotherScreen"],
                                    timeout=5000,
                                )
                                self.assertEqual(await page.evaluate("() => window.__wsOpens"), 1)
                                self.assertTrue(await page.locator("#toast").is_visible())
                                self.assertEqual((await page.locator("#toast").text_content() or "").strip(), kn["movedToAnotherScreen"])
                                self.assertFalse(await page.locator("#joinBtn").is_visible())
                                await page.close()

                                # 2. Close code 4404 -> callLinkEnded, #joinBtn hidden, 1 WS open
                                page2 = await ctx.new_page()
                                await page2.goto(f"{base}/call/{rid}?role=callee&lang=kn-IN", wait_until="domcontentloaded")
                                await page2.wait_for_function("() => document.documentElement.lang === 'kn'", timeout=5000)
                                await page2.evaluate("() => { window.__closeCode = 4404; }")
                                await page2.locator("#answerBtn").click()
                                await page2.wait_for_function(
                                    "exp => document.getElementById('stateText').textContent.trim() === exp",
                                    arg=kn["callLinkEnded"],
                                    timeout=5000,
                                )
                                self.assertEqual(await page2.evaluate("() => window.__wsOpens"), 1)
                                self.assertTrue(await page2.locator("#toast").is_visible())
                                self.assertEqual((await page2.locator("#toast").text_content() or "").strip(), kn["callLinkEnded"])
                                self.assertFalse(await page2.locator("#joinBtn").is_visible())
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
