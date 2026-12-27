"""M237 (zero API): Playwright check for #replayBtn ('Say that again') with mocked WS audio."""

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


class TestM237SayAgainPW(unittest.TestCase):
    def test_replay_btn_disabled_until_line_plays_replays_exact_pcm_and_pauses_mic(self) -> None:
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
                              window.__playedBuffers = [];
                              window.__activeSources = [];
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
                                createBuffer(c, l, r) {
                                  const ch = new Float32Array(l);
                                  return {
                                    duration: l / r,
                                    copyToChannel(src) { ch.set(src); },
                                    _ch: ch,
                                  };
                                }
                                createBufferSource() {
                                  const src = {
                                    buffer: null,
                                    connect() {},
                                    start() { window.__playedBuffers.push(Array.from(this.buffer._ch.slice(0, 4))); },
                                    stop() {},
                                    onended: null,
                                  };
                                  window.__activeSources.push(src);
                                  return src;
                                }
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
                                }""")

                                replay_btn = page.locator("#replayBtn")
                                await replay_btn.wait_for(state="visible", timeout=5000)
                                self.assertTrue(await replay_btn.is_disabled())
                                self.assertEqual((await replay_btn.text_content() or "").strip(), kn["sayAgain"])
                                self.assertEqual(await replay_btn.get_attribute("aria-label"), kn["sayAgainAria"])
                                box = await replay_btn.bounding_box()
                                self.assertIsNotNone(box)
                                self.assertGreaterEqual(box["height"], 48)

                                # Deliver 1 translated PCM chunk -> disabled while playing, then enabled on end
                                await page.evaluate("""() => {
                                  window.__playedBuffers = [];
                                  window.__ws.onmessage({ data: JSON.stringify({ type: 'state', status: 'translating' }) });
                                  const pcm = new Int16Array(320);
                                  pcm[0] = 1600; pcm[1] = 3200; pcm[2] = -1600; pcm[3] = 800;
                                  window.__ws.onmessage({ data: pcm.buffer });
                                }""")
                                self.assertTrue(await replay_btn.is_disabled())
                                await page.evaluate("() => { window.__activeSources.forEach(s => s.onended && s.onended()); window.__activeSources = []; }")
                                self.assertFalse(await replay_btn.is_disabled())

                                # Click replay -> plays same PCM, disables button, blocks mic frames during replay
                                await replay_btn.click()
                                self.assertTrue(await replay_btn.is_disabled())
                                self.assertEqual(await page.evaluate("() => window.__playedBuffers.length"), 2)
                                self.assertEqual(
                                    await page.evaluate("() => window.__playedBuffers[0]"),
                                    await page.evaluate("() => window.__playedBuffers[1]"),
                                )

                                # Simulate mic frame during replay -> must NOT be sent
                                before_sent = await page.evaluate("() => window.__binarySent")
                                await page.evaluate("""() => {
                                  const inp = new Float32Array(320).fill(0.2);
                                  window.__processor.onaudioprocess({ inputBuffer: { getChannelData: () => inp } });
                                }""")
                                self.assertEqual(await page.evaluate("() => window.__binarySent"), before_sent)

                                # End replay -> after 250 ms resume delay, button re-enables and mic frames send again
                                await page.evaluate("() => { window.__activeSources.forEach(s => s.onended && s.onended()); window.__activeSources = []; }")
                                await page.wait_for_function("() => !document.getElementById('replayBtn').disabled", timeout=3000)
                                await page.evaluate("""() => {
                                  const inp = new Float32Array(320).fill(0.2);
                                  window.__processor.onaudioprocess({ inputBuffer: { getChannelData: () => inp } });
                                }""")
                                self.assertGreater(await page.evaluate("() => window.__binarySent"), before_sent)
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
