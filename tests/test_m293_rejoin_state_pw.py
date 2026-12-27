"""M293 (zero API): Playwright test that rejoining after a dropped call resets stale turn state."""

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

REJOIN_MOCK_INIT = """
  window.__wsList = [];
  window.__failReconnects = false;
  const origSetTimeout = window.setTimeout;
  window.setTimeout = function(fn, delay, ...args) {
    const d = (typeof delay === 'number' && delay >= 400) ? 15 : delay;
    return origSetTimeout.call(window, fn, d, ...args);
  };
  window.WebSocket = class MockWS {
    constructor(url) {
      this.url = url;
      this.readyState = 1;
      this.binaryType = 'arraybuffer';
      window.__wsList.push(this);
      window.__ws = this;
      origSetTimeout(() => {
        if (window.__failReconnects) {
          this.readyState = 3;
          this.onclose && this.onclose({ code: 1006, reason: 'drop' });
        } else {
          this.onopen && this.onopen();
        }
      }, 5);
    }
    send() {}
    close() { this.readyState = 3; }
  };
  window.WebSocket.OPEN = 1;
  window.AudioContext = class FakeAC {
    constructor() { this.sampleRate = 16000; this.state = 'running'; this.currentTime = 0; this.destination = {}; }
    async resume() {}
    async close() {}
    createMediaStreamSource() { return { connect() {}, disconnect() {} }; }
    createScriptProcessor() { return { connect() {}, disconnect() {}, onaudioprocess: null }; }
  };
  Object.defineProperty(navigator, 'mediaDevices', {
    value: { getUserMedia: async () => ({ getTracks: () => [{ stop() {} }] }) },
  });
"""


class TestM293RejoinStatePW(unittest.TestCase):
    def test_rejoin_after_drop_does_not_show_stale_wait_turn_cue(self) -> None:
        async def run() -> None:
            with tempfile.TemporaryDirectory() as td:
                cfg = config.Settings(
                    sarvam_api_key="dummy",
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
                            await ctx.add_init_script(REJOIN_MOCK_INIT)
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

                                await page.locator("#answerBtn").click()
                                await page.wait_for_function("() => window.__wsList.length === 1", timeout=5000)

                                # 1. Peer is speaking -> waitTurn cue appears
                                await page.evaluate("""() => {
                                  window.__ws.onmessage({ data: JSON.stringify({
                                    type: 'ready', src_lang: 'kn-IN', tgt_lang: 'en-IN', tgt_label: 'English', gate_mode: 'aec+gate'
                                  }) });
                                  window.__ws.onmessage({ data: JSON.stringify({
                                    type: 'state', speaker: 'caller', status: 'playing'
                                  }) });
                                }""")
                                kn = await page.evaluate("() => window.CT_GET_LOCALE('kn-IN')")
                                self.assertEqual(
                                    (await page.locator("#stateText").text_content() or "").strip(),
                                    kn["waitTurn"],
                                )

                                # 2. Drop WS and fail 5 reconnects until #joinBtn is enabled again
                                await page.evaluate("""() => {
                                  window.__failReconnects = true;
                                  window.__ws.readyState = 3;
                                  window.__ws.onclose({ code: 1006, reason: 'drop' });
                                }""")
                                await page.wait_for_selector("#joinBtn:not(.hidden):not([disabled])", timeout=5000)

                                # 3. Rejoin via #joinBtn without any new state message -> must NOT show waitTurn
                                prev_len = await page.evaluate("() => window.__wsList.length")
                                await page.evaluate("() => { window.__failReconnects = false; }")
                                await page.locator("#joinBtn").click()
                                await page.wait_for_function(
                                    f"() => window.__wsList.length > {prev_len}",
                                    timeout=5000,
                                )
                                await page.evaluate("""() => {
                                  window.__ws.onmessage({ data: JSON.stringify({
                                    type: 'ready', src_lang: 'kn-IN', tgt_lang: 'en-IN', tgt_label: 'English', gate_mode: 'aec+gate'
                                  }) });
                                  window.__ws.onmessage({ data: JSON.stringify({
                                    type: 'gate_mode', mode: 'aec+gate'
                                  }) });
                                }""")
                                status_after = (await page.locator("#stateText").text_content() or "").strip()
                                self.assertNotEqual(status_after, kn["waitTurn"])
                                self.assertEqual(status_after, kn["listening"])
                            finally:
                                await ctx.close()
                        finally:
                            await browser.close()
                finally:
                    await runner.cleanup()

        asyncio.run(run())


if __name__ == "__main__":
    unittest.main()
