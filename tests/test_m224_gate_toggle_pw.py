"""M224 (zero API): Playwright check that #gateToggle is localized for kn-IN and sends gate_mode=aec_only."""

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


class TestM224GateTogglePW(unittest.TestCase):
    def test_gate_toggle_hidden_for_callee_and_sends_aec_only_for_caller(self) -> None:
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
                              window.__wsSent = [];
                              const OrigWS = window.WebSocket;
                              window.WebSocket = class WrappedWS extends OrigWS {
                                send(data) {
                                  if (typeof data === 'string') window.__wsSent.push(data);
                                  return super.send(data);
                                }
                              };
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
                                    data={"lang_a": "en-IN", "lang_b": "kn-IN", "clone_voice": False},
                                )
                                self.assertEqual(r.status, 201)
                                rid = (await r.json())["room_id"]

                                page = await ctx.new_page()
                                await page.goto(
                                    f"{base}/call/{rid}?role=callee&lang=kn-IN",
                                    wait_until="domcontentloaded",
                                )
                                await page.wait_for_function("() => document.documentElement.lang === 'kn'", timeout=5000)

                                kn = await page.evaluate("() => window.CT_GET_LOCALE('kn-IN')")
                                en = await page.evaluate("() => window.CT_GET_LOCALE('en-IN')")

                                # Callee (elder, speakerphone): the headphones switch is never shown.
                                await page.locator("#answerBtn").click()
                                await page.wait_for_timeout(500)
                                self.assertTrue(await page.locator("#gateToggleRow").is_hidden())
                                # Label is still localized in the DOM (kept for a11y consistency).
                                label_txt = (await page.locator("#gateToggleText").text_content() or "").strip()
                                self.assertEqual(label_txt, kn["echoGateLabel"])
                                self.assertNotEqual(label_txt, en["echoGateLabel"])
                                await page.close()

                                # Caller: switch visible, 48px, and unchecking sends gate_mode=aec_only.
                                page = await ctx.new_page()
                                await page.goto(f"{base}/call/{rid}?role=caller", wait_until="domcontentloaded")
                                await page.wait_for_function("() => !!document.getElementById('gateToggleText').textContent.trim()", timeout=5000)
                                await page.locator("#joinBtn").click()
                                await page.locator("#activeControls").wait_for(state="visible", timeout=5000)
                                self.assertTrue(await page.locator("#gateToggleRow").is_visible())
                                box = await page.locator("#gateToggleRow").bounding_box()
                                self.assertGreaterEqual(box["height"], 48)
                                await page.evaluate("""() => { const t = document.getElementById('gateToggle'); t.checked = false; t.dispatchEvent(new Event('change', {bubbles: true})); }""")
                                await page.wait_for_function(
                                    "() => window.__wsSent.some(s => s.includes('gate_mode') && s.includes('aec_only'))",
                                    timeout=5000,
                                )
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
