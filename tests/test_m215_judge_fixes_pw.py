"""M215 (zero API): Playwright check for /try live_ready banner and callee #homeLink / #declinedHomeBtn."""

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


class TestM215JudgeFixesPW(unittest.TestCase):
    def test_try_no_key_banner_and_callee_home_links(self) -> None:
        async def run() -> None:
            with tempfile.TemporaryDirectory() as td:
                # 1. Server with empty key -> /try shows #tryNoKeyBanner, callee hides #homeLink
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
                                await page.goto(f"{base}/try", wait_until="domcontentloaded")
                                await page.locator("#tryNoKeyBanner").wait_for(state="visible", timeout=5000)

                                r = await ctx.request.post(
                                    f"{base}/api/rooms",
                                    data={"lang_a": "en-IN", "lang_b": "kn-IN", "clone_voice": False},
                                )
                                self.assertEqual(r.status, 201)
                                rid = (await r.json())["room_id"]

                                # Callee: #homeLink hidden, #declinedHomeBtn localized to /memories?lang=kn-IN
                                await page.goto(f"{base}/call/{rid}?role=callee&lang=kn-IN", wait_until="domcontentloaded")
                                await page.wait_for_function("() => document.documentElement.lang === 'kn'", timeout=5000)
                                kn = await page.evaluate("() => window.CT_GET_LOCALE('kn-IN')")
                                self.assertTrue(await page.locator("#homeLink").is_hidden())
                                self.assertEqual(
                                    await page.locator("#declinedHomeBtn").get_attribute("href"),
                                    "/memories?lang=kn-IN",
                                )
                                self.assertEqual(
                                    (await page.locator("#declinedHomeBtn").text_content() or "").strip(),
                                    kn["memTitle"],
                                )

                                # Caller: #homeLink still visible and points to /
                                await page.goto(f"{base}/call/{rid}?role=caller", wait_until="domcontentloaded")
                                self.assertTrue(await page.locator("#homeLink").is_visible())
                                self.assertEqual(await page.locator("#homeLink").get_attribute("href"), "/")
                                await page.close()
                            finally:
                                await ctx.close()
                        finally:
                            await browser.close()
                finally:
                    await runner.cleanup()

                # 2. Server with dummy key -> /try keeps #tryNoKeyBanner hidden
                cfg_key = config.Settings(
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
                    usage_path=Path(td) / "usage2.jsonl",
                    cache_dir=Path(td) / "caches2",
                )
                app2 = server.create_app(cfg_key)
                runner2 = web.AppRunner(app2)
                await runner2.setup()
                site2 = web.TCPSite(runner2, "127.0.0.1", 0)
                await site2.start()
                base2 = f"http://127.0.0.1:{site2._server.sockets[0].getsockname()[1]}"
                try:
                    async with async_playwright() as p:
                        browser = await p.chromium.launch(headless=True)
                        try:
                            ctx = await browser.new_context(viewport={"width": 390, "height": 844})
                            try:
                                page = await ctx.new_page()
                                await page.goto(f"{base2}/try", wait_until="networkidle")
                                self.assertTrue(await page.locator("#tryNoKeyBanner").is_hidden())
                                await page.close()
                            finally:
                                await ctx.close()
                        finally:
                            await browser.close()
                finally:
                    await runner2.cleanup()

        asyncio.run(run())


if __name__ == "__main__":
    unittest.main()
