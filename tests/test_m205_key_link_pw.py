"""M205 (zero API): Playwright check that /?key= unlocks fresh browsers and share links carry the key."""

from __future__ import annotations

import asyncio
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

from aiohttp import web
import pytest
pytest.importorskip("playwright")  # skip (not error) when Playwright is missing, even if the file is named on the command line
from playwright.async_api import async_playwright

APP_DIR = Path(__file__).resolve().parent.parent
if str(APP_DIR) not in sys.path:
    sys.path.insert(0, str(APP_DIR))

from calls_translator import access, config, server  # noqa: E402

TUNNEL_HDR = {"X-Forwarded-For": "203.0.113.7"}
TEST_KEY = "judge-m205-key"


class TestM205KeyLinkPW(unittest.TestCase):
    def test_key_link_unlocks_fresh_caller_and_callee_browsers_and_403_is_friendly(self) -> None:
        async def run() -> None:
            with tempfile.TemporaryDirectory() as td, patch.dict("os.environ", {"ACCESS_KEY": TEST_KEY}):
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
                            # 1. Fresh context without key -> friendly 403, no traceback, no key echoed
                            ctx_locked = await browser.new_context(extra_http_headers=TUNNEL_HDR)
                            try:
                                p_locked = await ctx_locked.new_page()
                                resp = await p_locked.goto(f"{base}/", wait_until="domcontentloaded")
                                self.assertIsNotNone(resp)
                                self.assertEqual(resp.status, 403)
                                body = await p_locked.content()
                                self.assertIn("This demo is private.", body)
                                self.assertIn("Ask the sender for the full link.", body)
                                self.assertNotIn(TEST_KEY, body)
                                self.assertNotIn("Traceback", body)
                                await p_locked.close()
                            finally:
                                await ctx_locked.close()

                            # 2. Fresh judge context opens /?key=<k> -> cookie set, key stripped, /try + /call work
                            ctx_caller = await browser.new_context(extra_http_headers=TUNNEL_HDR)
                            share_url = ""
                            try:
                                page = await ctx_caller.new_page()
                                await page.goto(f"{base}/?key={TEST_KEY}", wait_until="domcontentloaded")
                                self.assertNotIn("key=", page.url)
                                cookies = await ctx_caller.cookies(base)
                                access_cookie = next((c for c in cookies if c["name"] == access.ACCESS_COOKIE), None)
                                self.assertIsNotNone(access_cookie)
                                self.assertTrue(access_cookie["httpOnly"])  # type: ignore[index]

                                # /try works with cookie
                                try_resp = await page.goto(f"{base}/try", wait_until="domcontentloaded")
                                self.assertEqual(try_resp.status, 200)  # type: ignore[union-attr]
                                self.assertTrue(await page.locator("#startBtn").is_visible())

                                # Create room from / and verify share link carries ?key=
                                await page.goto(f"{base}/", wait_until="domcontentloaded")
                                await page.locator("button[type='submit']").click()
                                await page.locator("#shareUrlText").wait_for(state="visible", timeout=5000)
                                share_url = (await page.locator("#shareUrlText").text_content() or "").strip()
                                self.assertIn(f"key={TEST_KEY}", share_url)

                                # Caller opens their room link without key in URL
                                await page.locator("#callerLink").click()
                                await page.wait_for_url("**/call/**role=caller**", timeout=5000)
                                self.assertTrue(await page.locator("#joinBtn").is_visible())
                                await page.close()
                            finally:
                                await ctx_caller.close()

                            # 3. Second fresh context (callee phone) opens the share link -> unlocks in 1 tap
                            ctx_callee = await browser.new_context(extra_http_headers=TUNNEL_HDR)
                            try:
                                p_callee = await ctx_callee.new_page()
                                resp_c = await p_callee.goto(share_url, wait_until="domcontentloaded")
                                self.assertEqual(resp_c.status, 200)  # type: ignore[union-attr]
                                self.assertNotIn("key=", p_callee.url)
                                self.assertTrue(await p_callee.locator("#incomingCallScreen").is_visible())
                                await p_callee.close()
                            finally:
                                await ctx_callee.close()
                        finally:
                            await browser.close()
                finally:
                    await runner.cleanup()

        asyncio.run(run())


if __name__ == "__main__":
    unittest.main()
