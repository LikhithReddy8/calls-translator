"""M276 (zero API): Playwright check at 320x640 and 390x844 with 200% text on /call and /privacy."""

from __future__ import annotations

import asyncio
from pathlib import Path
import sys
import tempfile
import unittest

from aiohttp import web
from playwright.async_api import async_playwright

APP_DIR = Path(__file__).resolve().parent.parent
if str(APP_DIR) not in sys.path:
    sys.path.insert(0, str(APP_DIR))

from calls_translator import config, server  # noqa: E402
from test_m247_large_text_pw import MOCK_INIT  # noqa: E402

CHECK_320_JS = """(vw) => {
  const issues = [];
  if (document.documentElement.scrollWidth > document.documentElement.clientWidth) {
    issues.push(`horizontal scroll: ${document.documentElement.scrollWidth} > ${document.documentElement.clientWidth}`);
  }
  const isVisible = (el) => {
    if (!el || el.nodeType !== 1) return false;
    const st = getComputedStyle(el);
    if (st.display === 'none' || st.visibility === 'hidden' || st.opacity === '0') return false;
    const r = el.getBoundingClientRect();
    return r.width > 0 && r.height > 0;
  };
  for (const el of document.querySelectorAll('button, a, input[type="checkbox"], select')) {
    if (!isVisible(el)) continue;
    const r = el.getBoundingClientRect();
    const label = el.id ? `#${el.id}` : (el.textContent || '').trim().slice(0, 30);
    if (r.right > vw + 1 || r.left < -1) {
      issues.push(`out of viewport: ${label}`);
    }
    if (r.width < 44 || r.height < 44) {
      issues.push(`tap target <44px (${Math.round(r.width)}x${Math.round(r.height)}): ${label}`);
    }
  }
  return issues;
}"""


class TestM276SmallScreenPW(unittest.TestCase):
    def test_call_and_privacy_no_overflow_at_320px_and_390px_200pct(self) -> None:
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
                            for vw, vh in ((320, 640), (390, 844)):
                                ctx = await browser.new_context(viewport={"width": vw, "height": vh})
                                await ctx.add_init_script(MOCK_INIT)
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
                                      document.documentElement.style.fontSize = '200%';
                                      window.__ws.onmessage({ data: JSON.stringify({
                                        type: 'ready', src_lang: 'kn-IN', tgt_lang: 'en-IN', tgt_label: 'English', gate_mode: 'aec+gate'
                                      }) });
                                      window.__ws.onmessage({ data: JSON.stringify({ type: 'state', speaker: 'caller', status: 'playing' }) });
                                    }""")
                                    call_issues = await page.evaluate(CHECK_320_JS, vw)
                                    self.assertEqual(call_issues, [], f"/call at {vw}px had issues: {call_issues}")

                                    await page.goto(f"{base}/privacy?lang=kn-IN", wait_until="domcontentloaded")
                                    await page.evaluate("() => { document.documentElement.style.fontSize = '200%'; }")
                                    priv_issues = await page.evaluate(CHECK_320_JS, vw)
                                    self.assertEqual(priv_issues, [], f"/privacy at {vw}px had issues: {priv_issues}")
                                finally:
                                    await ctx.close()
                        finally:
                            await browser.close()
                finally:
                    await runner.cleanup()

        asyncio.run(run())


if __name__ == "__main__":
    unittest.main()
