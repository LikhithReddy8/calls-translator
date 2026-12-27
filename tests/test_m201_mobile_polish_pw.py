"""M201 (zero API): Playwright check for /memories?lang= hidden back link and /try 390px caption stability."""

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


class TestM201MobilePolishPW(unittest.TestCase):
    def test_memories_hides_back_link_on_lang_and_try_buttons_stay_still_at_390px(self) -> None:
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
                            try:
                                page = await ctx.new_page()

                                # 1. /memories?lang=kn-IN hides #memBackLink; /memories keeps it visible
                                await page.goto(f"{base}/memories?lang=kn-IN", wait_until="domcontentloaded")
                                await page.wait_for_function(
                                    "() => document.documentElement.lang === 'kn'",
                                    timeout=5000,
                                )
                                self.assertTrue(await page.locator("#memBackLink").is_hidden())

                                await page.goto(f"{base}/memories", wait_until="domcontentloaded")
                                self.assertTrue(await page.locator("#memBackLink").is_visible())

                                # 2. /try at 390x844: buttons stay at the same y before & after captions arrive
                                await page.goto(f"{base}/try", wait_until="domcontentloaded")
                                caller_box_before = await page.locator("#sampleCallerBtn").bounding_box()
                                callee_box_before = await page.locator("#sampleCalleeBtn").bounding_box()
                                self.assertIsNotNone(caller_box_before)
                                self.assertIsNotNone(callee_box_before)

                                await page.evaluate("""() => {
                                  for (const id of ['callerCaptions', 'calleeCaptions']) {
                                    const box = document.getElementById(id);
                                    box.innerHTML = '';
                                    for (let i = 0; i < 6; i++) {
                                      const d = document.createElement('div');
                                      d.className = 'bubble';
                                      d.textContent = 'Sample translated caption line ' + i + ' with enough text to wrap on a 390px phone screen.';
                                      box.appendChild(d);
                                    }
                                  }
                                }""")

                                caller_box_after = await page.locator("#sampleCallerBtn").bounding_box()
                                callee_box_after = await page.locator("#sampleCalleeBtn").bounding_box()
                                self.assertEqual(caller_box_before["y"], caller_box_after["y"])
                                self.assertEqual(callee_box_before["y"], callee_box_after["y"])

                                await page.screenshot(path="/tmp/m201_try_390.png", full_page=True)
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
