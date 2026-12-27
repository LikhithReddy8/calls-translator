"""M220 (zero API): Playwright check that /try disables a side's sample button during playback & peer speech."""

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


class TestM220TryPlaybackGatePW(unittest.TestCase):
    def test_sample_button_disabled_during_playback_and_peer_state_then_reenabled(self) -> None:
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
                            ctx = await browser.new_context(viewport={"width": 1280, "height": 800})
                            await ctx.add_init_script("""
                              window.__sockets = [];
                              window.__scheduledSources = [];
                              const OrigWS = window.WebSocket;
                              window.WebSocket = class MockWS {
                                constructor(url) {
                                  this.url = url;
                                  this.readyState = 1;
                                  this.binaryType = 'arraybuffer';
                                  window.__sockets.push(this);
                                  setTimeout(() => this.onopen && this.onopen(), 10);
                                }
                                send() {}
                                close() { this.readyState = 3; }
                              };
                              window.WebSocket.OPEN = 1;
                              window.AudioContext = class FakeAC {
                                constructor() { this.sampleRate = 16000; this.state = 'running'; this.currentTime = 0; this.destination = {}; }
                                async resume() {}
                                createBuffer(c, l, r) { return { duration: l / r, copyToChannel() {} }; }
                                createBufferSource() {
                                  const src = { buffer: null, connect() {}, start() {}, stop() {}, onended: null };
                                  window.__scheduledSources.push(src);
                                  return src;
                                }
                              };
                            """)
                            try:
                                page = await ctx.new_page()
                                await page.goto(f"{base}/try", wait_until="domcontentloaded")
                                await page.locator("#startBtn").click()

                                # Wait for both mock WS instances and emit ready on both
                                await page.wait_for_function("() => window.__sockets.length === 2", timeout=5000)
                                await page.evaluate("""() => {
                                  for (const ws of window.__sockets) {
                                    const role = ws.url.includes('/callee') ? 'callee' : 'caller';
                                    ws.onmessage({ data: JSON.stringify({
                                      type: 'ready',
                                      src_lang: role === 'caller' ? 'en-IN' : 'kn-IN',
                                      src_label: role === 'caller' ? 'English' : 'ಕನ್ನಡ'
                                    }) });
                                  }
                                }""")
                                await page.wait_for_function(
                                    "() => !document.getElementById('sampleCalleeBtn').disabled",
                                    timeout=5000,
                                )

                                # 1. Simulate incoming translated audio on callee -> #sampleCalleeBtn disabled
                                await page.evaluate("""() => {
                                  const calleeWs = window.__sockets.find(w => w.url.includes('/callee'));
                                  const pcm = new Int16Array(320).buffer;
                                  calleeWs.onmessage({ data: pcm });
                                }""")
                                self.assertTrue(await page.locator("#sampleCalleeBtn").is_disabled())
                                self.assertIn("Wait for the other side", await page.locator("#tryStatus").text_content() or "")

                                # Finish playback -> re-enabled after ~300 ms
                                await page.evaluate("""() => {
                                  for (const s of window.__scheduledSources) {
                                    if (s.onended) s.onended();
                                  }
                                }""")
                                await page.wait_for_function(
                                    "() => !document.getElementById('sampleCalleeBtn').disabled",
                                    timeout=3000,
                                )

                                # 2. Simulate the real server shape: the caller's line is being translated to the callee -> disabled until listening
                                await page.evaluate("""() => {
                                  const calleeWs = window.__sockets.find(w => w.url.includes('/callee'));
                                  calleeWs.onmessage({ data: JSON.stringify({ type: 'state', speaker: 'caller', status: 'translating' }) });
                                }""")
                                self.assertTrue(await page.locator("#sampleCalleeBtn").is_disabled())
                                await page.evaluate("""() => {
                                  const calleeWs = window.__sockets.find(w => w.url.includes('/callee'));
                                  calleeWs.onmessage({ data: JSON.stringify({ type: 'state', speaker: 'caller', status: 'listening' }) });
                                }""")
                                self.assertFalse(await page.locator("#sampleCalleeBtn").is_disabled())
                                await page.close()
                            finally:
                                await ctx.close()
                        finally:
                            await browser.close()
                finally:
                    await runner.cleanup()

        asyncio.run(run())


if __name__ == "__main__":
    unittest.main()
