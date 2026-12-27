"""M314 #1 (zero API): Playwright proof that /autotalk shows no lang_a/lang_b code names."""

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


class TestM314AutotalkPW(unittest.TestCase):
    def test_autotalk_hides_lang_a_lang_b_code_names(self) -> None:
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
                            ctx = await browser.new_context(viewport={"width": 1280, "height": 800})
                            page = await ctx.new_page()
                            await page.goto(f"{base}/autotalk", wait_until="networkidle")
                            text = await page.locator("body").inner_text()
                            self.assertNotIn("lang_a", text)
                            self.assertNotIn("lang_b", text)
                            await ctx.close()
                        finally:
                            await browser.close()
                finally:
                    await runner.cleanup()

        asyncio.run(run())


if __name__ == "__main__":
    unittest.main()
