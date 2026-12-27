"""M323 (zero API): prove axe_audit's gradient-contrast check catches #e6eef0 on #gateToggleText."""

from __future__ import annotations

import asyncio
from pathlib import Path
import sys
import tempfile
import unittest

import pytest

pytest.importorskip("playwright")
from aiohttp import web  # noqa: E402
from playwright.async_api import async_playwright  # noqa: E402

APP_DIR = Path(__file__).resolve().parent.parent
if str(APP_DIR) not in sys.path:
    sys.path.insert(0, str(APP_DIR))

from calls_translator import config, server  # noqa: E402
from scripts.axe_audit import CALL_STATES_SETUP, CONTRAST_ON_GRADIENT_JS  # noqa: E402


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


class TestM323AxeGradientContrastPW(unittest.TestCase):
    def test_gradient_contrast_check_passes_now_and_catches_reverted_toggle(self) -> None:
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
                            await page.goto(f"{base}/call/axe-room", wait_until="load")
                            await page.evaluate(CALL_STATES_SETUP)
                            await page.evaluate(
                                "() => { const r = document.getElementById('gateToggleRow'); if (r) r.classList.remove('hidden'); }"
                            )

                            # Current CSS passes
                            self.assertEqual(await page.evaluate(CONTRAST_ON_GRADIENT_JS), [])

                            # Reverting .toggle to #e6eef0 via add_style_tag must be caught
                            await page.add_style_tag(content=".toggle { color: #e6eef0 !important; }")
                            bad = await page.evaluate(CONTRAST_ON_GRADIENT_JS)
                            targets = [item["target"] for item in bad]
                            self.assertIn("#gateToggleText", targets)

                            await ctx.close()
                        finally:
                            await browser.close()
                finally:
                    await runner.cleanup()

        asyncio.run(run())


if __name__ == "__main__":
    unittest.main()
