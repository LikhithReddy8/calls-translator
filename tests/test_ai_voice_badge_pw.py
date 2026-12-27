"""M114 (zero API): Playwright check for #aiVoiceBadge on /call/<room> at 390x844."""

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

EXPECTED_BADGES = (
    ("en-IN", "AI voice"),
    ("kn-IN", "AI ಧ್ವನಿ"),
    ("hi-IN", "AI आवाज़"),
)


class TestAiVoiceBadgePW(unittest.TestCase):
    def test_ai_voice_badge_visible_localized_aria_and_no_overlap(self):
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
                                    data={"lang_a": "en-IN", "lang_b": "kn-IN"},
                                )
                                self.assertEqual(r.status, 201)
                                rid = (await r.json())["room_id"]

                                page = await ctx.new_page()
                                for lang, expected_text in EXPECTED_BADGES:
                                    await page.goto(
                                        f"{base}/call/{rid}?lang={lang}",
                                        wait_until="domcontentloaded",
                                    )
                                    badge = page.locator("#aiVoiceBadge")
                                    captions = page.locator("#captions")
                                    await badge.wait_for(state="visible", timeout=5000)

                                    text = (await badge.text_content() or "").strip()
                                    i18n_val = await page.evaluate(
                                        "(l) => (window.CT_GET_LOCALE(l) || {}).aiVoice || ''",
                                        lang,
                                    )
                                    self.assertEqual(i18n_val, expected_text)
                                    self.assertEqual(text, i18n_val)

                                    aria = (await badge.get_attribute("aria-label") or "").strip()
                                    self.assertEqual(aria, expected_text)

                                    b_box = await badge.bounding_box()
                                    c_box = await captions.bounding_box()
                                    self.assertIsNotNone(b_box)
                                    self.assertIsNotNone(c_box)
                                    self.assertLessEqual(
                                        b_box["y"] + b_box["height"],
                                        c_box["y"] + 0.5,
                                        f"{lang}: badge overlaps captions ({b_box} vs {c_box})",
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
