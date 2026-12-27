"""Zero-credit Playwright mobile-emulation tests for M14 hardening + HTML pitch deck.

Tests run completely offline against a local aiohttp server with mocked browser media/WS
APIs (zero Sarvam API calls, zero credits).

Run from workspace root:
    python3 -m unittest app/tests/test_mobile_hardening_pw.py -v
"""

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


class TestMobileHardeningAndDeck(unittest.TestCase):
    def test_ios_android_audio_hardening_memory_contrast_and_deck(self):
        async def run():
            with tempfile.TemporaryDirectory() as td:
                cfg = config.Settings(
                    sarvam_api_key="dummy_mobile_test_key",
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
                    max_daily_calls=10,
                    max_calls_per_ip_day=10,
                    demo_disabled=False,
                    usage_path=Path(td) / "u.jsonl",
                    cache_dir=Path(td),
                )
                app = server.create_app(cfg)
                runner = web.AppRunner(app)
                await runner.setup()
                site = web.TCPSite(runner, "127.0.0.1", 0)
                await site.start()
                base = f"http://127.0.0.1:{site._server.sockets[0].getsockname()[1]}"
                errors: list[str] = []

                try:
                    async with async_playwright() as p:
                        browser = await p.chromium.launch(headless=True)

                        # 1. iPhone Safari emulation: silent-switch hint + mic-blocked help card
                        ios_ctx = await browser.new_context(
                            viewport={"width": 390, "height": 844},
                            user_agent="Mozilla/5.0 (iPhone; CPU iPhone OS 17_5 like Mac OS X) AppleWebKit/605.1.15 Version/17.5 Mobile/15E148 Safari/604.1",
                            has_touch=True,
                        )
                        ios_page = await ios_ctx.new_page()
                        ios_page.on("pageerror", lambda e: errors.append(f"ios: {e}"))
                        await ios_page.add_init_script("""
                          Object.defineProperty(navigator, 'mediaDevices', {
                            value: { getUserMedia: async () => { const e = new Error('denied'); e.name = 'NotAllowedError'; throw e; } },
                            configurable: true,
                          });
                        """)
                        await ios_page.goto(f"{base}/call/testroom?role=caller", wait_until="networkidle")
                        self.assertTrue(await ios_page.locator("#iosSilentHint").is_visible())
                        self.assertTrue(await ios_page.locator("#audioRouteHint").is_visible())
                        self.assertTrue(await ios_page.locator("#micHelpCard").is_hidden())

                        await ios_page.click("#joinBtn")
                        await ios_page.wait_for_selector("#micHelpCard:not(.hidden)", timeout=3000)
                        help_text = await ios_page.locator("#micHelpCard").text_content() or ""
                        self.assertIn("iPhone Safari", help_text)
                        self.assertIn("Android Chrome", help_text)
                        self.assertIn("HTTPS", help_text)
                        self.assertFalse(await ios_page.locator("#joinBtn").is_disabled())
                        await ios_ctx.close()

                        # 2. Android Chrome emulation: Wake Lock + 48 kHz AudioContext + visibility resume
                        and_ctx = await browser.new_context(
                            viewport={"width": 412, "height": 915},
                            user_agent="Mozilla/5.0 (Linux; Android 14; Pixel 8) AppleWebKit/537.36 Chrome/126.0.0.0 Mobile Safari/537.36",
                            has_touch=True,
                        )
                        and_page = await and_ctx.new_page()
                        and_page.on("pageerror", lambda e: errors.append(f"android: {e}"))
                        await and_page.add_init_script("""
                          window.__wakeReq = 0;
                          window.__wakeRel = 0;
                          Object.defineProperty(navigator, 'wakeLock', {
                            value: {
                              request: async () => {
                                window.__wakeReq += 1;
                                return {
                                  addEventListener: () => {},
                                  release: async () => { window.__wakeRel += 1; },
                                };
                              }
                            },
                            configurable: true,
                          });
                          Object.defineProperty(navigator, 'mediaDevices', {
                            value: {
                              getUserMedia: async () => ({ getTracks: () => [{ stop: () => {} }] })
                            },
                            configurable: true,
                          });
                          window.WebSocket = class FakeWS {
                            static OPEN = 1;
                            constructor() {
                              this.readyState = 1;
                              setTimeout(() => {
                                if (this.onopen) this.onopen();
                                if (this.onmessage) this.onmessage({ data: JSON.stringify({ type: 'ready', src_lang: 'kn-IN', tgt_lang: 'en-IN', targets_ms: { direct: 500, translate: 800, tts_ttfa: 120 } }) });
                              }, 10);
                            }
                            send() {}
                            close() { this.readyState = 3; }
                          };
                          window.AudioContext = class FakeAC {
                            constructor() { this.sampleRate = 48000; this.state = 'suspended'; this.currentTime = 0; this.destination = {}; }
                            async resume() { this.state = 'running'; }
                            async close() {}
                            createBuffer(c, l, r) { return { duration: l / r, copyToChannel: () => {} }; }
                            createBufferSource() { return { buffer: null, connect: () => {}, start: () => {}, stop: () => {} }; }
                            createMediaStreamSource() { return { connect: () => {}, disconnect: () => {} }; }
                            createScriptProcessor() { return { connect: () => {}, disconnect: () => {}, onaudioprocess: null }; }
                          };
                        """)
                        await and_page.goto(f"{base}/call/testroom?role=callee", wait_until="load")
                        self.assertTrue(await and_page.locator("#iosSilentHint").is_hidden())
                        await and_page.click("#answerBtn")
                        await and_page.wait_for_timeout(120)
                        wake_req = await and_page.evaluate("window.__wakeReq")
                        self.assertGreaterEqual(wake_req, 1)

                        # Simulate app resume from background
                        await and_page.evaluate("document.dispatchEvent(new Event('visibilitychange'))")
                        await and_page.click("#hangupBtn")
                        await and_page.wait_for_timeout(100)
                        wake_rel = await and_page.evaluate("window.__wakeRel")
                        self.assertGreaterEqual(wake_rel, 1)
                        await and_ctx.close()

                        # 3. memory.html streak contrast fix verified (dark ink, not white!)
                        mem_page = await browser.new_page(viewport={"width": 412, "height": 915})
                        await mem_page.goto(f"{base}/memories", wait_until="networkidle")
                        color = await mem_page.evaluate("getComputedStyle(document.getElementById('stCurrent')).color")
                        self.assertNotEqual(color, "rgb(255, 255, 255)")
                        await mem_page.close()

                        # 4. 10-slide HTML pitch deck loads cleanly, arrow keys work, images load
                        deck_path = APP_DIR / "docs" / "deck" / "index.html"
                        deck_page = await browser.new_page(viewport={"width": 1280, "height": 760})
                        deck_page.on("pageerror", lambda e: errors.append(f"deck: {e}"))
                        await deck_page.goto(deck_path.as_uri(), wait_until="networkidle")
                        self.assertEqual(await deck_page.locator(".slide").count(), 10)
                        self.assertEqual(await deck_page.locator("#counter").text_content(), "1 / 10")
                        await deck_page.keyboard.press("ArrowRight")
                        self.assertEqual(await deck_page.locator("#counter").text_content(), "2 / 10")
                        await deck_page.keyboard.press("End")
                        self.assertEqual(await deck_page.locator("#counter").text_content(), "10 / 10")
                        broken_imgs = await deck_page.evaluate(
                            "Array.from(document.querySelectorAll('img')).filter(i => !i.complete || i.naturalWidth === 0).map(i => i.src)"
                        )
                        self.assertEqual(broken_imgs, [])
                        await deck_page.close()

                        await browser.close()
                finally:
                    await runner.cleanup()

                self.assertEqual(errors, [])

        asyncio.run(run())


if __name__ == "__main__":
    unittest.main()
