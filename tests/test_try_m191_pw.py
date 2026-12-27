"""M191 (zero API): Playwright test for /try session controls, reset, and AI-voice badges."""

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

from calls_translator import config, server  # noqa: E402


class _FakeSTT:
    def __init__(self, *a, **k) -> None:
        pass

    async def connect(self) -> None:
        return None

    async def send_audio(self, _data: bytes) -> None:
        return None

    async def finish(self) -> None:
        return None

    def flush_usage(self, note: str = "") -> None:
        return None

    async def close(self, note: str = "") -> None:
        return None

    async def events(self):
        await asyncio.sleep(30)
        if False:
            yield {}


class _FakeTTS:
    def __init__(self, *a, **k) -> None:
        pass

    async def connect(self) -> None:
        return None

    async def close(self) -> None:
        return None


_FAKE_AUDIO_INIT = """
  window.AudioContext = class FakeAC {
    constructor() { this.sampleRate = 16000; this.state = 'running'; this.currentTime = 0; this.destination = {}; }
    async resume() {}
    async close() {}
    createBuffer(c, l, r) { return { duration: l / r, copyToChannel() {} }; }
    createBufferSource() { return { buffer: null, connect() {}, start() {}, stop() {} }; }
  };
"""


class TestTryPageM191PW(unittest.TestCase):
    def test_try_labels_disables_langs_shows_ai_badges_and_resets_on_limit_or_close(self):
        async def run():
            with tempfile.TemporaryDirectory() as td, \
                 patch("calls_translator.room.PersistentSTTStream", _FakeSTT), \
                 patch("calls_translator.room.PersistentTTSStream", _FakeTTS):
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
                            ctx = await browser.new_context(viewport={"width": 1280, "height": 800})
                            await ctx.add_init_script(_FAKE_AUDIO_INIT)
                            try:
                                page = await ctx.new_page()
                                await page.goto(f"{base}/try", wait_until="domcontentloaded")
                                await page.wait_for_function("() => document.getElementById('langA').options.length > 0", timeout=5000)

                                # (6) AI-voice disclosure badge on both panels
                                for bid in ("#callerAiBadge", "#calleeAiBadge"):
                                    badge = page.locator(bid)
                                    self.assertTrue(await badge.is_visible())
                                    self.assertEqual((await badge.text_content() or "").strip(), "AI voice")
                                    self.assertEqual(await badge.get_attribute("aria-label"), "AI voice")

                                # (2) Sample buttons carry real language names
                                self.assertIn("Play sample (English)", (await page.locator("#sampleCallerBtn").text_content() or ""))
                                self.assertIn("Play sample (Kannada)", (await page.locator("#sampleCalleeBtn").text_content() or ""))

                                # No dash placeholders: latency chips stay hidden until a real reading arrives
                                self.assertTrue(await page.locator("#callerChip").is_hidden())
                                self.assertTrue(await page.locator("#calleeChip").is_hidden())

                                # Start call -> Start swaps for End call; languages stay switchable; nothing to save yet
                                await page.locator("#startBtn").click()
                                await page.locator("#resetBtn").wait_for(state="visible", timeout=5000)
                                self.assertEqual((await page.locator("#resetBtn").text_content() or "").strip(), "End call")
                                self.assertTrue(await page.locator("#startBtn").is_hidden())
                                self.assertFalse(await page.locator("#langA").is_disabled())
                                self.assertFalse(await page.locator("#langB").is_disabled())
                                self.assertTrue(await page.locator("#saveMemBtn").is_hidden())
                                self.assertTrue(await page.locator("#sampleCallerBtn").is_disabled())
                                self.assertTrue(await page.locator("#sampleCalleeBtn").is_disabled())
                                self.assertNotIn("Both legs connected", await page.locator("#tryStatus").text_content() or "")

                                # Wait for both legs to register and send ready -> sample buttons enable & status updates
                                mgr = app[server.MANAGER_KEY]
                                room = None
                                for _ in range(40):
                                    if mgr.rooms:
                                        room = next(iter(mgr.rooms.values()))
                                        if "caller" in room.sockets and "callee" in room.sockets:
                                            break
                                    await asyncio.sleep(0.05)
                                self.assertIsNotNone(room)
                                await page.wait_for_function(
                                    "() => !document.getElementById('sampleCallerBtn').disabled && !document.getElementById('sampleCalleeBtn').disabled",
                                    timeout=5000,
                                )
                                self.assertIn("Both legs connected", await page.locator("#tryStatus").text_content() or "")
                                self.assertIn("Live", await page.locator("#linePillText").text_content() or "")
                                self.assertEqual((await page.locator("#callerLeg").text_content() or "").strip(), "Connected")

                                # (3) limit_reached shows clear message + big Start again button, and resets without reload
                                await room.broadcast_json({"type": "limit_reached", "message": "Demo time limit reached."})
                                await page.wait_for_function("() => document.getElementById('resetBtn').textContent.trim() === 'Start again'", timeout=5000)
                                err_text = (await page.locator("#tryError").text_content() or "").strip()
                                self.assertIn("limit", err_text.lower())
                                rbox = await page.locator("#resetBtn").bounding_box()
                                self.assertGreaterEqual(rbox["height"], 48)

                                await page.locator("#resetBtn").click()
                                await page.locator("#resetBtn").wait_for(state="hidden", timeout=5000)
                                self.assertFalse(await page.locator("#langA").is_disabled())
                                self.assertFalse(await page.locator("#langB").is_disabled())
                                self.assertFalse(await page.locator("#startBtn").is_disabled())
                                self.assertTrue(await page.locator("#tryError").is_hidden())
                                self.assertTrue(await page.locator("#sampleCallerBtn").is_disabled())

                                # Also verify ws.onclose path shows Start again
                                await page.locator("#startBtn").click()
                                await page.locator("#resetBtn").wait_for(state="visible", timeout=5000)
                                for _ in range(40):
                                    rooms_list = list(mgr.rooms.values())
                                    if len(rooms_list) >= 2 and "caller" in rooms_list[-1].sockets:
                                        await rooms_list[-1].sockets["caller"].close()
                                        break
                                    await asyncio.sleep(0.05)
                                await page.wait_for_function("() => document.getElementById('resetBtn').textContent.trim() === 'Start again'", timeout=5000)
                                self.assertIn("disconnected", (await page.locator("#tryError").text_content() or "").lower())
                                self.assertEqual(await page.locator("#linePill").get_attribute("data-state"), "ended")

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
