"""M250 (zero API): Playwright check for caller no-answer nudge after waiting delay."""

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


class TestM250NoAnswerNudgePW(unittest.TestCase):
    def test_no_answer_nudge_shows_for_caller_restarts_on_share_hides_on_join_and_never_on_callee(self) -> None:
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
                              window.__CT_NO_ANSWER_MS = 120;
                              window.__ws = null;
                              window.__shared = [];
                              window.WebSocket = class MockWS {
                                constructor(url) {
                                  this.url = url;
                                  this.readyState = 1;
                                  this.binaryType = 'arraybuffer';
                                  window.__ws = this;
                                  setTimeout(() => this.onopen && this.onopen(), 10);
                                }
                                send() {}
                                close() { this.readyState = 3; }
                              };
                              window.WebSocket.OPEN = 1;
                              navigator.share = async (data) => { window.__shared.push(data); };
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

                                # 1. Caller waits with no callee -> nudge appears after shortened delay
                                page = await ctx.new_page()
                                await page.goto(f"{base}/call/{rid}?role=caller", wait_until="domcontentloaded")
                                await page.locator("#joinBtn").click()
                                await page.wait_for_function("() => window.__ws !== null", timeout=5000)
                                await page.evaluate("""() => {
                                  window.__ws.onmessage({ data: JSON.stringify({
                                    type: 'ready', src_lang: 'en-IN', tgt_lang: 'kn-IN', tgt_label: 'ಕನ್ನಡ', gate_mode: 'aec+gate'
                                  }) });
                                }""")
                                await page.locator("#noAnswerNudge").wait_for(state="visible", timeout=5000)
                                box = await page.locator("#noAnswerShareBtn").bounding_box()
                                self.assertIsNotNone(box)
                                self.assertGreaterEqual(box["height"], 48)

                                # Click share -> shares callee URL, hides nudge, then restarts timer
                                await page.locator("#noAnswerShareBtn").click()
                                for _ in range(50):  # the link comes from the server first (it carries the access key)
                                    shared = await page.evaluate("() => window.__shared")
                                    if shared:
                                        break
                                    await asyncio.sleep(0.05)
                                self.assertEqual(len(shared), 1)
                                self.assertIn(f"/call/{rid}?role=callee", shared[0]["url"])
                                await page.locator("#noAnswerNudge").wait_for(state="visible", timeout=5000)

                                # Callee joins -> nudge hides immediately
                                await page.evaluate("""() => {
                                  window.__ws.onmessage({ data: JSON.stringify({ type: 'participants', roles: ['caller', 'callee'] }) });
                                }""")
                                self.assertFalse(await page.locator("#noAnswerNudge").is_visible())
                                await page.close()

                                # 2. Callee screen never shows noAnswerNudge
                                page2 = await ctx.new_page()
                                await page2.goto(f"{base}/call/{rid}?role=callee&lang=kn-IN", wait_until="domcontentloaded")
                                await page2.wait_for_function("() => document.documentElement.lang === 'kn'", timeout=5000)
                                await page2.locator("#answerBtn").click()
                                await page2.wait_for_function("() => window.__ws !== null", timeout=5000)
                                await page2.evaluate("""() => {
                                  window.__ws.onmessage({ data: JSON.stringify({
                                    type: 'ready', src_lang: 'kn-IN', tgt_lang: 'en-IN', tgt_label: 'English', gate_mode: 'aec+gate'
                                  }) });
                                }""")
                                await page2.wait_for_timeout(250)
                                self.assertFalse(await page2.locator("#noAnswerNudge").is_visible())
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
