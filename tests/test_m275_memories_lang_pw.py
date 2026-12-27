"""M275 (zero API): Playwright check that /memories?lang=kn-IN hides English tech labels."""

from __future__ import annotations

import asyncio
from pathlib import Path
import sys
import tempfile
import time
import unittest

from aiohttp import web
import pytest
pytest.importorskip("playwright")  # skip (not error) when Playwright is missing, even if the file is named on the command line
from playwright.async_api import async_playwright

APP_DIR = Path(__file__).resolve().parent.parent
if str(APP_DIR) not in sys.path:
    sys.path.insert(0, str(APP_DIR))

from calls_translator import config, server  # noqa: E402
from calls_translator.memory import CallMemory, CareReminder  # noqa: E402


class TestM275MemoriesLangPW(unittest.TestCase):
    def test_non_english_memories_hides_tech_labels_and_english_keeps_them(self) -> None:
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
                mem_store = app[server.MEMORY_KEY].store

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
                                # Obtain ct_owner cookie first so seeded items match this browser
                                await page.goto(f"{base}/memories", wait_until="domcontentloaded")
                                cookies = await ctx.cookies()
                                owner = next((c["value"] for c in cookies if c["name"] == "ct_owner"), "")
                                self.assertTrue(owner, "ct_owner cookie should be set")

                                mem_store.put_memory(CallMemory(
                                    memory_id="m275_mem_1",
                                    room_id="r275",
                                    date_ist="2026-12-27",
                                    created_at=time.time(),
                                    lang_a="en-IN",
                                    lang_b="kn-IN",
                                    source="call",
                                    summary_a="Discussed BP tablets.",
                                    summary_b="ಬಿಪಿ ಮಾತ್ರೆ ಬಗ್ಗೆ ಮಾತನಾಡಿದೆವು.",
                                    used_llm=True,
                                    owner=owner,
                                ))
                                mem_store.add_reminder(CareReminder(
                                    reminder_id="m275_rem_1",
                                    memory_id="m275_mem_1",
                                    text="Take BP tablet after lunch",
                                    category="health",
                                    owner=owner,
                                ))

                                # Non-English view (?lang=kn-IN): no "[", "LLM", "template", "-IN"; date kept
                                await page.goto(f"{base}/memories?lang=kn-IN", wait_until="domcontentloaded")
                                await page.wait_for_selector("#remList button", timeout=5000)
                                await page.wait_for_selector("#memList .card", timeout=5000)

                                rem_txt = (await page.locator("#remList").text_content() or "")
                                mem_txt = (await page.locator("#memList").text_content() or "")
                                self.assertIn("Take BP tablet after lunch", rem_txt)
                                self.assertNotIn("[", rem_txt)
                                self.assertIn("2026-12-27", mem_txt)
                                for bad in ("[", "LLM", "template", "-IN"):
                                    self.assertNotIn(bad, mem_txt, f"Unexpected {bad!r} in kn-IN memory card")
                                self.assertEqual(await page.locator("#memList .pill").count(), 0)

                                # English view: unchanged, still shows [health], LLM, and -IN
                                await page.goto(f"{base}/memories", wait_until="domcontentloaded")
                                await page.wait_for_selector("#remList button", timeout=5000)
                                await page.wait_for_selector("#memList .card", timeout=5000)

                                rem_en = (await page.locator("#remList").text_content() or "")
                                mem_en = (await page.locator("#memList").text_content() or "")
                                self.assertIn("[health]", rem_en)
                                self.assertIn("LLM", mem_en)
                                self.assertIn("en-IN ⇄ kn-IN", mem_en)
                            finally:
                                await ctx.close()
                        finally:
                            await browser.close()
                finally:
                    await runner.cleanup()

        asyncio.run(run())


if __name__ == "__main__":
    unittest.main()
