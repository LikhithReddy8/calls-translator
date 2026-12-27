"""M251 (zero API): Playwright check that 3 calls in a row on one page leak no timers, intervals, or sockets."""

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


class TestM251NoTimerLeaksPW(unittest.TestCase):
    def test_three_calls_in_a_row_leave_zero_live_intervals_or_sockets(self) -> None:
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
                              window.__liveIntervals = new Set();
                              window.__liveTimeouts = new Set();
                              window.__openSockets = new Set();
                              window.__maxOpenSockets = 0;
                              window.__ws = null;

                              const origSI = window.setInterval.bind(window);
                              const origCI = window.clearInterval.bind(window);
                              window.setInterval = (fn, ms, ...args) => {
                                const id = origSI(fn, ms, ...args);
                                window.__liveIntervals.add(id);
                                return id;
                              };
                              window.clearInterval = (id) => {
                                window.__liveIntervals.delete(id);
                                return origCI(id);
                              };

                              const origST = window.setTimeout.bind(window);
                              const origCT = window.clearTimeout.bind(window);
                              window.setTimeout = (fn, ms, ...args) => {
                                let id;
                                id = origST((...a) => {
                                  window.__liveTimeouts.delete(id);
                                  return fn(...a);
                                }, ms, ...args);
                                window.__liveTimeouts.add(id);
                                return id;
                              };
                              window.clearTimeout = (id) => {
                                window.__liveTimeouts.delete(id);
                                return origCT(id);
                              };

                              window.WebSocket = class TrackedWS {
                                constructor(url) {
                                  this.url = url;
                                  this.readyState = 1;
                                  this.binaryType = 'arraybuffer';
                                  window.__ws = this;
                                  window.__openSockets.add(this);
                                  if (window.__openSockets.size > window.__maxOpenSockets) {
                                    window.__maxOpenSockets = window.__openSockets.size;
                                  }
                                  origST(() => this.onopen && this.onopen(), 10);
                                }
                                send() {}
                                close() {
                                  this.readyState = 3;
                                  window.__openSockets.delete(this);
                                  if (this.onclose) this.onclose({ code: 1000, wasClean: true });
                                }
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

                                page = await ctx.new_page()
                                await page.goto(f"{base}/call/{rid}?role=caller", wait_until="domcontentloaded")
                                en = await page.evaluate("() => window.CT_GET_LOCALE('en-IN')")

                                interval_counts: list[int] = []
                                timeout_counts: list[int] = []

                                for i in range(3):
                                    await page.evaluate("""() => {
                                      const jb = document.getElementById('joinBtn');
                                      jb.disabled = false;
                                      jb.classList.remove('hidden');
                                    }""")
                                    await page.locator("#joinBtn").click()
                                    await page.wait_for_function("() => window.__ws !== null", timeout=5000)
                                    await page.evaluate("""() => {
                                      window.__ws.onmessage({ data: JSON.stringify({
                                        type: 'ready', src_lang: 'en-IN', tgt_lang: 'kn-IN', tgt_label: 'ಕನ್ನಡ', gate_mode: 'aec+gate'
                                      }) });
                                      window.__ws.onmessage({ data: JSON.stringify({
                                        type: 'participants', roles: ['caller', 'callee']
                                      }) });
                                    }""")
                                    self.assertEqual((await page.locator("#stateText").text_content() or "").strip(), en["listening"])
                                    await page.locator("#hangupBtn").click()
                                    await page.wait_for_timeout(220)
                                    self.assertEqual((await page.locator("#stateText").text_content() or "").strip(), en["ended"])

                                    stats = await page.evaluate("""() => ({
                                      intervals: window.__liveIntervals.size,
                                      timeouts: window.__liveTimeouts.size,
                                      sockets: window.__openSockets.size,
                                      maxSockets: window.__maxOpenSockets,
                                    })""")
                                    self.assertEqual(stats["sockets"], 0, f"Call {i+1} left open socket")
                                    self.assertEqual(stats["maxSockets"], 1, f"Call {i+1} had >1 open socket at once")
                                    interval_counts.append(stats["intervals"])
                                    timeout_counts.append(stats["timeouts"])

                                self.assertEqual(interval_counts, [0, 0, 0], f"Live intervals leaked: {interval_counts}")
                                self.assertEqual(timeout_counts, [0, 0, 0], f"Live timeouts leaked: {timeout_counts}")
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
