"""M252 (zero API): Playwright check when elder answers before caller is present."""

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


class TestM252ElderAnswersFirstPW(unittest.TestCase):
    def test_callee_alone_shows_waiting_and_no_mic_stream_then_flips_to_listening_when_caller_arrives(self) -> None:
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
                              window.__ws = null;
                              window.__binarySent = 0;
                              window.__processor = null;
                              window.WebSocket = class MockWS {
                                constructor(url) {
                                  this.url = url;
                                  this.readyState = 1;
                                  this.binaryType = 'arraybuffer';
                                  window.__ws = this;
                                  setTimeout(() => this.onopen && this.onopen(), 10);
                                }
                                send(data) {
                                  if (data instanceof ArrayBuffer || ArrayBuffer.isView(data)) {
                                    window.__binarySent += 1;
                                  }
                                }
                                close() { this.readyState = 3; }
                              };
                              window.WebSocket.OPEN = 1;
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
                                createScriptProcessor() {
                                  const proc = { connect() {}, disconnect() {}, onaudioprocess: null };
                                  window.__processor = proc;
                                  return proc;
                                }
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
                                await page.goto(f"{base}/call/{rid}?role=callee&lang=kn-IN", wait_until="domcontentloaded")
                                await page.wait_for_function("() => document.documentElement.lang === 'kn'", timeout=5000)
                                kn = await page.evaluate("() => window.CT_GET_LOCALE('kn-IN')")
                                all_locales = await page.evaluate("() => window.CT_I18N")
                                self.assertEqual(len(all_locales), 11)
                                for code, d in all_locales.items():
                                    self.assertTrue(d.get("waitingForJoin"), f"missing waitingForJoin for {code}")

                                await page.locator("#answerBtn").click()
                                await page.wait_for_function("() => window.__ws !== null", timeout=5000)
                                await page.evaluate("""() => {
                                  window.__ws.onmessage({ data: JSON.stringify({
                                    type: 'ready', src_lang: 'kn-IN', tgt_lang: 'en-IN', tgt_label: 'English', gate_mode: 'aec+gate'
                                  }) });
                                  window.__ws.onmessage({ data: JSON.stringify({
                                    type: 'participants', roles: ['callee']
                                  }) });
                                }""")

                                self.assertEqual((await page.locator("#stateText").text_content() or "").strip(), kn["waitingForJoin"])
                                self.assertNotEqual((await page.locator("#stateText").text_content() or "").strip(), kn["listening"])

                                # Mic must not stream to an empty room (wait until the mic pipeline exists; it is async)
                                for _ in range(100):
                                    if await page.evaluate("() => !!window.__processor"):
                                        break
                                    await asyncio.sleep(0.05)
                                await page.evaluate("""() => {
                                  const inp = new Float32Array(320).fill(0.2);
                                  window.__processor.onaudioprocess({ inputBuffer: { getChannelData: () => inp } });
                                }""")
                                self.assertEqual(await page.evaluate("() => window.__binarySent"), 0)

                                # Caller arrives -> flips to Listening and mic streams
                                await page.evaluate("""() => {
                                  window.__ws.onmessage({ data: JSON.stringify({
                                    type: 'participants', roles: ['caller', 'callee']
                                  }) });
                                }""")
                                self.assertEqual((await page.locator("#stateText").text_content() or "").strip(), kn["listening"])
                                await page.evaluate("""() => {
                                  const inp = new Float32Array(320).fill(0.2);
                                  window.__processor.onaudioprocess({ inputBuffer: { getChannelData: () => inp } });
                                }""")
                                self.assertGreater(await page.evaluate("() => window.__binarySent"), 0)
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
