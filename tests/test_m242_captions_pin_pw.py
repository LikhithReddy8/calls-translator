"""M242 (zero API): Playwright check at 390x844 that #captions stays pinned at bottom unless user scrolled up."""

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


class TestM242CaptionsPinPW(unittest.TestCase):
    def test_captions_stay_pinned_at_bottom_and_do_not_yank_when_scrolled_up(self) -> None:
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
                                await page.goto(
                                    f"{base}/call/{rid}?role=callee&lang=kn-IN",
                                    wait_until="domcontentloaded",
                                )
                                await page.wait_for_function("() => document.documentElement.lang === 'kn'", timeout=5000)

                                await page.locator("#answerBtn").click()
                                await page.wait_for_function("() => window.__ws !== null", timeout=5000)
                                await page.evaluate("""() => {
                                  window.__ws.onmessage({ data: JSON.stringify({
                                    type: 'ready', src_lang: 'kn-IN', tgt_lang: 'en-IN', tgt_label: 'English', gate_mode: 'aec+gate'
                                  }) });
                                }""")
                                await page.locator("#romanToggle").click()

                                # Inject 6 caption + caption_roman messages -> #captions stays pinned at bottom
                                await page.evaluate("""() => {
                                  for (let i = 1; i <= 6; i++) {
                                    const cid = 'c' + i;
                                    window.__ws.onmessage({ data: JSON.stringify({
                                      type: 'caption',
                                      caption_id: cid,
                                      src_text: 'Source line ' + i + ' with enough text to wrap on mobile.',
                                      tgt_text: 'Translated line ' + i + ' with enough text to wrap cleanly.'
                                    }) });
                                    window.__ws.onmessage({ data: JSON.stringify({
                                      type: 'caption_roman',
                                      caption_id: cid,
                                      roman: 'Romanized line ' + i + ' expanding bubble height.'
                                    }) });
                                  }
                                }""")

                                metrics = await page.evaluate("""() => {
                                  const b = document.getElementById('captions');
                                  const latest = b.querySelector('.bubble.peer.bubble-latest');
                                  return {
                                    gap: b.scrollHeight - b.scrollTop - b.clientHeight,
                                    scrollTop: b.scrollTop,
                                    hasLatest: Boolean(latest && latest.dataset.captionId === 'c6'),
                                  };
                                }""")
                                self.assertLessEqual(metrics["gap"], 2)
                                self.assertGreater(metrics["scrollTop"], 0)
                                self.assertTrue(metrics["hasLatest"])

                                # Scroll up to reread -> inject 7th caption + roman -> must NOT yank scrollTop down
                                await page.evaluate("() => { document.getElementById('captions').scrollTop = 0; }")
                                await page.evaluate("""() => {
                                  window.__ws.onmessage({ data: JSON.stringify({
                                    type: 'caption',
                                    caption_id: 'c7',
                                    src_text: 'Source line 7',
                                    tgt_text: 'Translated line 7'
                                  }) });
                                  window.__ws.onmessage({ data: JSON.stringify({
                                    type: 'caption_roman',
                                    caption_id: 'c7',
                                    roman: 'Romanized line 7'
                                  }) });
                                }""")
                                self.assertEqual(
                                    await page.evaluate("() => document.getElementById('captions').scrollTop"),
                                    0,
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
