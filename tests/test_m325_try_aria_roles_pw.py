"""M325 (zero API): /try must have no aria-label on role-less div/span (aria-prohibited-attr)."""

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


class TestM325TryAriaRolesPW(unittest.TestCase):
    def test_try_and_call_have_no_aria_label_on_roleless_div_or_span(self) -> None:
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
                            for path in ("/try", "/call/m325-room"):
                                await page.goto(f"{base}{path}", wait_until="domcontentloaded")
                                bad = await page.evaluate("""() => {
                                  return [...document.querySelectorAll('div[aria-label], span[aria-label]')]
                                    .filter(el => !el.getAttribute('role'))
                                    .map(el => el.id || el.className || el.tagName);
                                }""")
                                self.assertEqual(bad, [], f"{path} has aria-label on role-less div/span: {bad}")

                            axe_path = Path("/tmp/axe.min.js")
                            if axe_path.exists():
                                await page.goto(f"{base}/try", wait_until="load")
                                await page.add_script_tag(content=axe_path.read_text(encoding="utf-8"))
                                prohibited = await page.evaluate("""async()=>{
                                  const r = await axe.run(document, {runOnly:['wcag2a','wcag2aa']});
                                  return [...r.violations, ...r.incomplete]
                                    .filter(x => x.id === 'aria-prohibited-attr')
                                    .flatMap(x => x.nodes.map(n => n.target));
                                }""")
                                self.assertEqual(prohibited, [])

                            await ctx.close()
                        finally:
                            await browser.close()
                finally:
                    await runner.cleanup()

        asyncio.run(run())


if __name__ == "__main__":
    unittest.main()
