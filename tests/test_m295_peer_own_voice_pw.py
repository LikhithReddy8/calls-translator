"""M295 (zero API): Playwright test that ready.peer_own_voice updates #aiVoiceBadge in kn-IN."""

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
from test_m247_large_text_pw import MOCK_INIT  # noqa: E402


class TestM295PeerOwnVoicePW(unittest.TestCase):
    def test_ready_peer_own_voice_shows_cloned_label_in_kn(self) -> None:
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
                            await ctx.add_init_script(MOCK_INIT)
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
                                await page.wait_for_function("() => document.documentElement.lang === 'kn'", timeout=5000)

                                await page.locator("#answerBtn").click()
                                await page.wait_for_function("() => window.__ws !== null", timeout=5000)
                                await page.evaluate("""() => {
                                  window.__ws.onmessage({ data: JSON.stringify({
                                    type: 'ready',
                                    src_lang: 'kn-IN',
                                    tgt_lang: 'en-IN',
                                    tgt_label: 'English',
                                    gate_mode: 'aec+gate',
                                    own_voice_offered: true,
                                    own_voice_consent: false,
                                    peer_own_voice: true
                                  }) });
                                }""")
                                kn = await page.evaluate("() => window.CT_GET_LOCALE('kn-IN')")
                                badge_txt = (await page.locator("#aiVoiceBadge").text_content() or "").strip()
                                self.assertEqual(badge_txt, kn["aiVoiceCloned"])
                            finally:
                                await ctx.close()
                        finally:
                            await browser.close()
                finally:
                    await runner.cleanup()

        asyncio.run(run())


if __name__ == "__main__":
    unittest.main()
