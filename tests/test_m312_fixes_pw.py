"""M312 (zero API): Playwright proof for honest home subtitle and no-name elder incoming screen."""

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


def _settings(td: str) -> config.Settings:
    return config.Settings(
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


class TestM312FixesPW(unittest.TestCase):
    def test_home_subtitle_and_kn_incoming_no_name_vs_named(self) -> None:
        async def run() -> None:
            with tempfile.TemporaryDirectory() as td:
                app = server.create_app(_settings(td))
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
                            page = await ctx.new_page()

                            # 1. Home subtitle must not claim "milliseconds"
                            await page.goto(f"{base}/", wait_until="domcontentloaded")
                            sub = (await page.locator(".subtitle").inner_text()).lower()
                            self.assertNotIn("milliseconds", sub)

                            # 2. Callee in kn-IN with no caller name -> no callerDefault, phone icon avatar
                            resp = await page.request.post(
                                f"{base}/api/rooms",
                                data=json.dumps({"lang_a": "en-IN", "lang_b": "kn-IN"}),
                                headers={"Content-Type": "application/json"},
                            )
                            data = await resp.json()
                            callee_url = base + data["callee_url"]

                            await page.goto(callee_url, wait_until="domcontentloaded")
                            title_no_name = (await page.locator("#incomingTitle").inner_text()).strip()
                            avatar_no_name = (await page.locator("#incomingAvatar").inner_text()).strip()
                            self.assertNotIn("ಕರೆ ಮಾಡುವವರು", title_no_name)
                            self.assertEqual(avatar_no_name, "☎")

                            # 3. Callee in kn-IN with ?peer=Ananya -> contains Ananya
                            await page.goto(f"{callee_url}&peer=Ananya", wait_until="domcontentloaded")
                            title_named = (await page.locator("#incomingTitle").inner_text()).strip()
                            self.assertIn("Ananya", title_named)

                            await ctx.close()
                        finally:
                            await browser.close()
                finally:
                    await runner.cleanup()

        asyncio.run(run())


if __name__ == "__main__":
    unittest.main()
