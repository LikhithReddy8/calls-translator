"""M217 (zero API): Playwright check for /autotalk live_ready=false banner and disabled Send."""

from __future__ import annotations

import asyncio
import json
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


class TestM217AutotalkPW(unittest.TestCase):
    def test_autotalk_shows_banner_and_disables_send_when_live_ready_false(self) -> None:
        async def run() -> None:
            with tempfile.TemporaryDirectory() as td:
                cfg = config.Settings(
                    sarvam_api_key="dummy-key",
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
                                # 1. Intercept /api/status to return live_ready: false
                                page = await ctx.new_page()

                                async def stub_status(route):
                                    await route.fulfill(
                                        status=200,
                                        content_type="application/json",
                                        body=json.dumps({"live_ready": False}),
                                    )

                                await page.route("**/api/status", stub_status)
                                await page.goto(f"{base}/autotalk", wait_until="domcontentloaded")
                                await page.locator("#atNoKeyBanner").wait_for(state="visible", timeout=5000)
                                self.assertTrue(await page.locator("#sendOutBtn").is_disabled())

                                # 2. Without stub (live_ready: true) -> banner stays hidden and Send enabled
                                await page.unroute("**/api/status")
                                await page.goto(f"{base}/autotalk", wait_until="networkidle")
                                self.assertTrue(await page.locator("#atNoKeyBanner").is_hidden())
                                self.assertFalse(await page.locator("#sendOutBtn").is_disabled())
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
