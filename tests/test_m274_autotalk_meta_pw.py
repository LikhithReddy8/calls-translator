"""M274 (zero API): Playwright check that elder Auto-Talk view hides English tech meta lines."""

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

from calls_translator import autotalk, config, server  # noqa: E402


class TestM274AutoTalkMetaPW(unittest.TestCase):
    def test_callee_view_hides_english_meta_and_caller_keeps_it(self) -> None:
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
                svc = app[server.AUTOTALK_KEY]
                msg = autotalk.AutoTalkMessage(
                    msg_id="m274_kn_replied_1",
                    owner="owner-m274-1",
                    lang_a="en-IN",
                    lang_b="kn-IN",
                    status="replied",
                    created_at=10.0,
                    caller_text="Did you take your tablet?",
                    outgoing_text="ನೀವು ಮಾತ್ರೆ ತಗೊಂಡ್ರಾ?",
                    outgoing_audio_ready=True,
                    outgoing_latency_ms=812,
                    reply_text="Yes, I took it.",
                    reply_audio_ready=True,
                    reply_latency_ms=645,
                )
                svc.store.put(msg)
                svc.store.save_audio(msg.msg_id, "outgoing", b"RIFF" + b"\x00" * 44)
                svc.store.save_audio(msg.msg_id, "reply", b"RIFF" + b"\x00" * 44)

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

                                # Elder / callee view: meta lines hidden and empty
                                await page.goto(
                                    f"{base}/autotalk/{msg.msg_id}?for=callee&lang=kn-IN",
                                    wait_until="domcontentloaded",
                                )
                                await page.wait_for_selector("#detailCard:not(.hidden)", timeout=5000)
                                await page.wait_for_selector("#replyResult:not(.hidden)", timeout=5000)

                                for meta_id in ("callerMeta", "outMeta", "replyMeta"):
                                    loc = page.locator(f"#{meta_id}")
                                    self.assertFalse(await loc.is_visible(), f"#{meta_id} should be hidden")
                                    txt = (await loc.text_content() or "").strip()
                                    self.assertEqual(txt, "", f"#{meta_id} text should be empty, got {txt!r}")
                                    self.assertNotIn("ms", txt)

                                # Caller view: meta lines still shown
                                await page.goto(
                                    f"{base}/autotalk/{msg.msg_id}",
                                    wait_until="domcontentloaded",
                                )
                                await page.wait_for_selector("#detailCard:not(.hidden)", timeout=5000)
                                await page.wait_for_selector("#replyResult:not(.hidden)", timeout=5000)

                                self.assertIn(
                                    "caller ·",
                                    (await page.locator("#callerMeta").text_content() or ""),
                                )
                                self.assertIn(
                                    "translated ·",
                                    (await page.locator("#outMeta").text_content() or ""),
                                )
                                self.assertIn(
                                    "reply ·",
                                    (await page.locator("#replyMeta").text_content() or ""),
                                )
                            finally:
                                await ctx.close()
                        finally:
                            await browser.close()
                finally:
                    await runner.cleanup()

        asyncio.run(run())


if __name__ == "__main__":
    unittest.main()
