"""M247 (zero API): Playwright check at 390x844 with 200% root font-size on elder call screens and /memories?lang=kn-IN."""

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

MOCK_INIT = """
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
"""

CHECK_LAYOUT_JS = """() => {
  const issues = [];
  const docW = document.documentElement.scrollWidth;
  if (docW > 390) {
    issues.push(`horizontal scroll: documentElement.scrollWidth=${docW} > 390`);
  }
  const isVisible = (el) => {
    if (!el || el.nodeType !== 1) return false;
    const st = getComputedStyle(el);
    if (st.display === 'none' || st.visibility === 'hidden' || st.opacity === '0') return false;
    const r = el.getBoundingClientRect();
    return r.width > 0 && r.height > 0;
  };
  const controls = [];
  for (const el of document.querySelectorAll('button, a')) {
    if (!isVisible(el)) continue;
    const r = el.getBoundingClientRect();
    const label = el.id ? `#${el.id}` : (el.textContent || '').trim().slice(0, 30);
    if (r.right > 391 || r.left < -1) {
      issues.push(`out of viewport (${Math.round(r.left)}..${Math.round(r.right)}): ${label}`);
    }
    if (el.scrollWidth > el.clientWidth + 1) {
      issues.push(`clipped width (scrollWidth=${el.scrollWidth} > clientWidth=${el.clientWidth}): ${label}`);
    }
    if (el.scrollHeight > el.clientHeight + 2) {
      issues.push(`clipped height (scrollHeight=${el.scrollHeight} > clientHeight=${el.clientHeight}): ${label}`);
    }
    controls.push({ label, r });
  }
  for (let i = 0; i < controls.length; i++) {
    for (let j = i + 1; j < controls.length; j++) {
      const a = controls[i].r;
      const b = controls[j].r;
      const ox = Math.min(a.right, b.right) - Math.max(a.left, b.left);
      const oy = Math.min(a.bottom, b.bottom) - Math.max(a.top, b.top);
      if (ox > 2 && oy > 2) {
        issues.push(`overlap (${Math.round(ox)}x${Math.round(oy)}): ${controls[i].label} & ${controls[j].label}`);
      }
    }
  }
  return issues;
}"""


class TestM247LargeTextPW(unittest.TestCase):
    def test_elder_screens_hold_up_at_200_percent_text_size(self) -> None:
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
                            await ctx.add_init_script(MOCK_INIT)
                            try:
                                r = await ctx.request.post(
                                    f"{base}/api/rooms",
                                    data={"lang_a": "en-IN", "lang_b": "kn-IN", "clone_voice": False},
                                )
                                self.assertEqual(r.status, 201)
                                rid = (await r.json())["room_id"]

                                all_issues: dict[str, list[str]] = {}

                                # 1. Incoming call screen at 200% root font-size
                                page = await ctx.new_page()
                                await page.goto(f"{base}/call/{rid}?role=callee&lang=kn-IN", wait_until="domcontentloaded")
                                await page.wait_for_function("() => document.documentElement.lang === 'kn'", timeout=5000)
                                await page.evaluate("() => { document.documentElement.style.fontSize = '200%'; }")
                                issues = await page.evaluate(CHECK_LAYOUT_JS)
                                if issues:
                                    all_issues["incoming"] = issues

                                # 2. Answered screen with M244 states at 200% root font-size
                                await page.locator("#answerBtn").click()
                                await page.wait_for_function("() => window.__ws !== null", timeout=5000)
                                await page.evaluate("""() => {
                                  window.__ws.onmessage({ data: JSON.stringify({
                                    type: 'ready', src_lang: 'kn-IN', tgt_lang: 'en-IN', tgt_label: 'English', gate_mode: 'aec+gate'
                                  }) });
                                  window.__ws.onmessage({ data: JSON.stringify({ type: 'state', speaker: 'caller', status: 'playing' }) });
                                  window.__ws.onmessage({ data: new Int16Array(320).buffer });
                                  const btn = document.getElementById('resumeAudioBtn');
                                  if (btn) btn.classList.remove('hidden');
                                  const box = document.getElementById('captions');
                                  if (box) {
                                    box.classList.remove('hidden');
                                    const b = document.createElement('div');
                                    b.className = 'bubble peer bubble-latest';
                                    const p = document.createElement('p');
                                    p.textContent = 'ಕನ್ನಡ ಸಾಲು';
                                    b.appendChild(p);
                                    box.appendChild(b);
                                  }
                                }""")
                                self.assertTrue(await page.locator("#resumeAudioBtn").is_visible())
                                self.assertTrue(await page.locator("#stateText").is_visible())
                                issues = await page.evaluate(CHECK_LAYOUT_JS)
                                if issues:
                                    all_issues["answered"] = issues
                                await page.close()

                                # 3. /memories?lang=kn-IN at 200% root font-size
                                page = await ctx.new_page()
                                await page.goto(f"{base}/memories?lang=kn-IN", wait_until="domcontentloaded")
                                await page.wait_for_function("() => document.documentElement.lang === 'kn'", timeout=5000)
                                await page.evaluate("() => { document.documentElement.style.fontSize = '200%'; }")
                                issues = await page.evaluate(CHECK_LAYOUT_JS)
                                if issues:
                                    all_issues["memories"] = issues
                                await page.close()

                                self.assertEqual(all_issues, {}, f"200% text-size layout issues: {all_issues}")
                            finally:
                                await ctx.close()
                        finally:
                            await browser.close()
                finally:
                    await runner.cleanup()

        asyncio.run(run())


if __name__ == "__main__":
    unittest.main()
