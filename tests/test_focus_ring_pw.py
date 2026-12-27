"""M326 follow-up (zero API): text inputs and selects show a visible focus ring for keyboard users."""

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


class TestFormFocusRingPW(unittest.TestCase):
    def test_keyboard_focus_on_inputs_and_selects_draws_a_ring(self) -> None:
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
                            page = await browser.new_page(viewport={"width": 1280, "height": 800})
                            await page.goto(f"{base}/", wait_until="domcontentloaded")
                            for sel in ("#langA", "#langB", "#nameA", "#nameB"):
                                await page.focus(sel)
                                ring = await page.evaluate(
                                    """(s) => { const cs = getComputedStyle(document.querySelector(s));
                                      return {outline: cs.outlineStyle, shadow: cs.boxShadow}; }""",
                                    sel,
                                )
                                visible = ring["outline"] not in ("none", "") or ring["shadow"] not in ("none", "")
                                self.assertTrue(visible, f"{sel} has no visible focus ring: {ring}")
                        finally:
                            await browser.close()
                finally:
                    await runner.cleanup()

        asyncio.run(run())
