"""M155 (zero API): Playwright check that callee controls render Kannada i18n strings, not English."""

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


class TestCalleeI18nM155PW(unittest.TestCase):
    def test_callee_kn_in_own_voice_roman_and_captions_aria_are_kannada(self):
        async def run():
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
                                r = await ctx.request.post(
                                    f"{base}/api/rooms",
                                    data={"lang_a": "en-IN", "lang_b": "kn-IN", "clone_voice": True},
                                )
                                self.assertEqual(r.status, 201)
                                rid = (await r.json())["room_id"]

                                page = await ctx.new_page()
                                await page.goto(
                                    f"{base}/call/{rid}?role=callee&lang=kn-IN",
                                    wait_until="domcontentloaded",
                                )
                                # Wait for applyLocale('kn-IN') to run
                                await page.wait_for_function(
                                    "() => document.documentElement.lang === 'kn'",
                                    timeout=5000,
                                )

                                kn = await page.evaluate("() => window.CT_GET_LOCALE('kn-IN')")
                                en = await page.evaluate("() => window.CT_GET_LOCALE('en-IN')")

                                checks = (
                                    ("ownVoiceAskText", "ownVoiceAsk", "text"),
                                    ("ownVoiceYes", "ownVoiceYes", "text"),
                                    ("romanToggle", "romanToggle", "text"),
                                    ("captions", "captionsAria", "aria-label"),
                                )
                                for elem_id, key, kind in checks:
                                    if kind == "text":
                                        got = (await page.locator(f"#{elem_id}").text_content() or "").strip()
                                    else:
                                        got = (await page.locator(f"#{elem_id}").get_attribute("aria-label") or "").strip()
                                    self.assertEqual(got, kn[key], f"{elem_id} ({key}) did not match kn-IN")
                                    self.assertNotEqual(got, en[key], f"{elem_id} ({key}) still English")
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
