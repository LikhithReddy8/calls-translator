"""M240 (zero API): Playwright check for speakerphone turn cue (aec+gate vs aec_only)."""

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


class TestM240TurnCuePW(unittest.TestCase):
    def test_turn_cue_shows_during_speakerphone_playback_and_not_in_aec_only(self) -> None:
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
                              window.__activeSources = [];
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
                              window.AudioContext = class FakeAC {
                                constructor() { this.sampleRate = 16000; this.state = 'running'; this.currentTime = 0; this.destination = {}; }
                                async resume() {}
                                async close() {}
                                async decodeAudioData() { return { duration: 0.1 }; }
                                createOscillator() { return { type: '', frequency: { setValueAtTime() {} }, connect() {}, start() {}, stop() {} }; }
                                createGain() { return { gain: { setValueAtTime() {}, exponentialRampToValueAtTime() {} }, connect() {} }; }
                                createBuffer(c, l, r) { return { duration: l / r, copyToChannel() {} }; }
                                createBufferSource() {
                                  const src = { buffer: null, connect() {}, start() {}, stop() {}, onended: null };
                                  window.__activeSources.push(src);
                                  return src;
                                }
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

                                # 1. Callee in kn-IN with speakerphone (aec+gate) -> shows waitTurn during playback + 250ms hangover
                                page = await ctx.new_page()
                                await page.goto(
                                    f"{base}/call/{rid}?role=callee&lang=kn-IN",
                                    wait_until="domcontentloaded",
                                )
                                await page.wait_for_function("() => document.documentElement.lang === 'kn'", timeout=5000)
                                kn = await page.evaluate("() => window.CT_GET_LOCALE('kn-IN')")

                                await page.locator("#answerBtn").click()
                                await page.wait_for_function("() => window.__ws !== null", timeout=5000)
                                await page.evaluate("""() => {
                                  window.__ws.onmessage({ data: JSON.stringify({
                                    type: 'ready', src_lang: 'kn-IN', tgt_lang: 'en-IN', tgt_label: 'English', gate_mode: 'aec+gate'
                                  }) });
                                  window.__ws.onmessage({ data: JSON.stringify({ type: 'state', speaker: 'caller', status: 'playing' }) });
                                  window.__ws.onmessage({ data: new Int16Array(320).buffer });
                                }""")
                                self.assertEqual((await page.locator("#stateText").text_content() or "").strip(), kn["waitTurn"])

                                # Finish playback + server listening -> stays waitTurn during 250ms hangover, then flips to listening
                                await page.evaluate("""() => {
                                  window.__activeSources.forEach(s => s.onended && s.onended());
                                  window.__activeSources = [];
                                  window.__ws.onmessage({ data: JSON.stringify({ type: 'state', speaker: 'caller', status: 'listening' }) });
                                }""")
                                self.assertEqual((await page.locator("#stateText").text_content() or "").strip(), kn["waitTurn"])
                                await page.wait_for_function(
                                    "exp => document.getElementById('stateText').textContent.trim() === exp",
                                    arg=kn["listening"],
                                    timeout=3000,
                                )
                                await page.close()

                                # 2. Caller with headphones (aec_only) -> keeps standard ui.speaking, NOT waitTurn
                                page2 = await ctx.new_page()
                                await page2.goto(
                                    f"{base}/call/{rid}?role=caller",
                                    wait_until="domcontentloaded",
                                )
                                en = await page2.evaluate("() => window.CT_GET_LOCALE('en-IN')")
                                await page2.locator("#joinBtn").click()
                                await page2.wait_for_function("() => window.__ws !== null", timeout=5000)
                                await page2.evaluate("""() => {
                                  window.__ws.onmessage({ data: JSON.stringify({
                                    type: 'ready', src_lang: 'en-IN', tgt_lang: 'kn-IN', tgt_label: 'Kannada', gate_mode: 'aec_only'
                                  }) });
                                  window.__ws.onmessage({ data: JSON.stringify({ type: 'participants', roles: ['caller', 'callee'] }) });
                                  window.__ws.onmessage({ data: JSON.stringify({ type: 'state', speaker: 'callee', status: 'playing' }) });
                                  window.__ws.onmessage({ data: new Int16Array(320).buffer });
                                }""")
                                self.assertEqual((await page2.locator("#stateText").text_content() or "").strip(), en["speaking"])
                                self.assertNotEqual((await page2.locator("#stateText").text_content() or "").strip(), en["waitTurn"])

                                # 3. Room-wide gate_mode broadcast flips the cue live (both directions)
                                await page2.evaluate("""() => {
                                  window.__ws.onmessage({ data: JSON.stringify({ type: 'gate_mode', mode: 'aec+gate' }) });
                                }""")
                                self.assertEqual((await page2.locator("#stateText").text_content() or "").strip(), en["waitTurn"])
                                await page2.evaluate("""() => {
                                  window.__ws.onmessage({ data: JSON.stringify({ type: 'gate_mode', mode: 'aec_only' }) });
                                }""")
                                self.assertNotEqual((await page2.locator("#stateText").text_content() or "").strip(), en["waitTurn"])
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
