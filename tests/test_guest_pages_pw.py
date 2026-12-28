"""Guest pages in a real browser (zero API): /test options, call link without the key, recording, Home."""

from __future__ import annotations

import asyncio
import base64
import dataclasses
import math
from pathlib import Path
import struct
import sys
import tempfile
from unittest.mock import patch

from aiohttp import web
import pytest
pytest.importorskip("playwright")  # skip (not error) when Playwright is missing
from playwright.async_api import async_playwright  # noqa: E402

sys.path.insert(0, str(Path(__file__).resolve().parent))
import test_stranger_fixes_pw as base_pw  # noqa: E402

from calls_translator import server  # noqa: E402

KEY = "guest-page-key"
TONE = b"".join(struct.pack("<h", int(9000 * math.sin(i / 6))) for i in range(16000))


def _run(scenario):
    async def run():
        with tempfile.TemporaryDirectory() as td, patch.dict("os.environ", {"ACCESS_KEY": KEY}), \
             patch("calls_translator.room.PersistentSTTStream", base_pw._FakeSTT), \
             patch("calls_translator.room.PersistentTTSStream", base_pw._FakeTTS):
            app = server.create_app(dataclasses.replace(base_pw._settings(td), guest_daily_calls=15))
            runner = web.AppRunner(app)
            await runner.setup()
            site = web.TCPSite(runner, "127.0.0.1", 0)
            await site.start()
            base = f"http://127.0.0.1:{site._server.sockets[0].getsockname()[1]}"
            try:
                async with async_playwright() as p:
                    browser = await p.chromium.launch(args=[
                        "--use-fake-ui-for-media-stream", "--use-fake-device-for-media-stream",
                        "--autoplay-policy=no-user-gesture-required"])
                    ctx = await browser.new_context(
                        viewport={"width": 390, "height": 844}, extra_http_headers={"CF-Connecting-IP": "203.0.113.7"})
                    page = await ctx.new_page()
                    errors = []
                    page.on("pageerror", lambda e: errors.append(str(e)))
                    try:
                        await scenario(app, base, page)
                        assert errors == []
                    finally:
                        await browser.close()
            finally:
                await runner.cleanup()
    asyncio.run(run())


def test_guest_tests_alone_records_and_goes_back_to_the_options():
    async def scenario(app, base, page):
        mgr = app[server.MANAGER_KEY]
        await page.goto(f"{base}/test")
        await page.wait_for_function("() => document.getElementById('limitsText').textContent.includes('15 left')", timeout=5000)
        assert await page.evaluate("document.documentElement.scrollWidth <= innerWidth")
        await page.locator("#langB").select_option("te-IN")
        await page.locator("#soloLink").click()
        await page.wait_for_function("() => document.getElementById('langB')?.value === 'te-IN'", timeout=5000)
        assert "Test options" in (await page.locator("#homeLink").text_content() or "")
        assert await page.locator("#recBtn").is_disabled()

        await page.locator("#startBtn").click()
        room = await base_pw._wait_rooms(mgr, 1)
        assert room.guest
        await page.wait_for_function("() => !document.getElementById('recBtn').disabled", timeout=5000)
        await page.locator("#recBtn").click()
        await page.locator("#micCallerBtn").click()
        await room.send_json("callee", {"type": "caption", "tgt_text": "తిన్నావా?", "src_text": "Did you eat?"})
        await room.send_audio("callee", TONE)
        await asyncio.sleep(1.5)
        assert await page.locator("#saveMemBtn").is_hidden()  # guests have no saved memories

        await page.locator("#resetBtn").click()  # ending the call finishes the recording
        await page.locator("#recResult").wait_for(state="visible", timeout=5000)
        async with page.expect_download() as dl:
            await page.locator("#recDownload").click()
        got = await dl.value
        assert got.suggested_filename.startswith("calls-translator-test.")
        assert Path(await got.path()).stat().st_size > 1000
        # The recording really contains the translated audio, not silence.
        clip = base64.b64encode(Path(await got.path()).read_bytes()).decode()
        peak = await page.evaluate("""async (b64) => {
          const bytes = Uint8Array.from(atob(b64), (c) => c.charCodeAt(0));
          const audio = await new AudioContext().decodeAudioData(bytes.buffer);
          return audio.getChannelData(0).reduce((m, v) => Math.max(m, Math.abs(v)), 0);
        }""", clip)
        assert peak > 0.1
        for _ in range(60):
            if room.ended:
                break
            await asyncio.sleep(0.05)
        assert room.ended  # the slot is free right away for the next tester

        await page.locator("#homeLink").click()
        await page.wait_for_url(f"{base}/test", timeout=5000)
        assert await page.locator("#langB").input_value() == "te-IN"

    _run(scenario)


def test_guest_call_link_has_no_key_and_opens_for_a_friend():
    async def scenario(app, base, page):
        await page.goto(f"{base}/test")
        await page.wait_for_function("() => document.getElementById('langA').options.length > 0", timeout=5000)
        await page.locator("#friendBtn").click()
        await page.locator("#friendBox").wait_for(state="visible", timeout=5000)
        url = await page.locator("#friendUrl").text_content() or ""
        assert "/call/" in url and "key" not in url and KEY not in await page.content()
        friend = await page.context.browser.new_context(extra_http_headers={"CF-Connecting-IP": "203.0.113.8"})
        fp = await friend.new_page()
        await fp.goto(url)
        await fp.locator("#answerBtn").wait_for(state="visible", timeout=5000)

    _run(scenario)


@pytest.mark.parametrize("path,button", [("/try", "#startBtn"), ("/test", "#friendBtn"), ("/", "#createBtn")])
def test_a_call_cannot_start_before_the_languages_have_loaded(path, button):
    """Pressed early, the call had no 'their language' and English came back untranslated."""
    async def scenario(app, base, page):
        gate = asyncio.Event()

        async def slow(route):
            await gate.wait()
            await route.continue_()

        if path == "/":
            await page.goto(f"{base}/?key={KEY}")
        else:
            await page.goto(f"{base}/test")
        await page.route("**/api/languages", slow)
        await page.goto(f"{base}{path}", wait_until="domcontentloaded")
        await asyncio.sleep(0.3)
        assert await page.locator(button).is_disabled()
        gate.set()
        await page.wait_for_function("(s) => !document.querySelector(s).disabled", arg=button, timeout=5000)
        await page.locator(button).click()
        for _ in range(60):
            rooms = list(app[server.MANAGER_KEY].rooms.values())
            if rooms:
                break
            await asyncio.sleep(0.05)
        assert (rooms[0].lang_a, rooms[0].lang_b) == ("en-IN", "kn-IN")

    _run(scenario)
