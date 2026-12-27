"""M298 (zero API): Playwright proof of 60 s reconnect grace and 4404 on reopened ended links."""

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
from test_m287_room_risky_paths import _fake_tts_factory  # noqa: E402

AUDIO_MEDIA_MOCK = """
  window.AudioContext = class FakeAC {
    constructor() { this.sampleRate = 16000; this.state = 'running'; this.currentTime = 0; this.destination = {}; }
    async resume() {}
    async close() {}
    createOscillator() { return { type: '', frequency: { setValueAtTime() {} }, connect() {}, start() {}, stop() {} }; }
    createGain() { return { gain: { setValueAtTime() {}, exponentialRampToValueAtTime() {} }, connect() {} }; }
    createMediaStreamSource() { return { connect() {}, disconnect() {} }; }
    createScriptProcessor() { return { connect() {}, disconnect() {}, onaudioprocess: null }; }
  };
  Object.defineProperty(navigator, 'mediaDevices', {
    value: { getUserMedia: async () => ({ getTracks: () => [{ stop() {} }] }) },
  });
"""


class _FakeSTT:
    def __init__(self, *_a, **_kw):
        pass

    async def connect(self):
        return None

    async def send_audio(self, _d: bytes):
        return None

    async def finish(self):
        return None

    async def close(self, note: str = ""):
        return None

    def flush_usage(self, note=""):
        return None

    async def events(self):
        if False:
            yield {}


class TestM298ReconnectGracePW(unittest.TestCase):
    def test_caller_alone_drop_auto_reconnects_and_callee_joins(self) -> None:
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
                manager = app[server.MANAGER_KEY]
                fake_tts = _fake_tts_factory()

                runner = web.AppRunner(app)
                await runner.setup()
                site = web.TCPSite(runner, "127.0.0.1", 0)
                await site.start()
                base = f"http://127.0.0.1:{site._server.sockets[0].getsockname()[1]}"
                try:
                    with patch("calls_translator.room.PersistentSTTStream", _FakeSTT), \
                         patch("calls_translator.room.PersistentTTSStream", return_value=fake_tts):
                        async with async_playwright() as p:
                            browser = await p.chromium.launch(headless=True)
                            try:
                                ctx = await browser.new_context(viewport={"width": 390, "height": 844})
                                await ctx.add_init_script(AUDIO_MEDIA_MOCK)
                                try:
                                    r = await ctx.request.post(
                                        f"{base}/api/rooms",
                                        data={"lang_a": "en-IN", "lang_b": "kn-IN", "clone_voice": False},
                                    )
                                    self.assertEqual(r.status, 201)
                                    rid = (await r.json())["room_id"]
                                    room = manager.get(rid)

                                    caller_page = await ctx.new_page()
                                    await caller_page.goto(f"{base}/call/{rid}?role=caller", wait_until="domcontentloaded")
                                    await caller_page.locator("#joinBtn").click()
                                    await caller_page.wait_for_function(
                                        "() => (document.querySelector('#stateText')?.textContent || '').includes('Waiting')",
                                        timeout=5000,
                                    )

                                    # Drop caller's server socket unexpectedly (no hangup)
                                    first_ws = room.sockets.get("caller")
                                    self.assertIsNotNone(first_ws)
                                    await first_ws.close(code=1006, message=b"network blip")

                                    # Room stays alive and app.js auto-reconnects back to waiting state
                                    for _ in range(80):
                                        cur_ws = room.sockets.get("caller")
                                        if cur_ws is not None and cur_ws is not first_ws and not cur_ws.closed:
                                            break
                                        await asyncio.sleep(0.05)
                                    self.assertIsNotNone(room.sockets.get("caller"))
                                    self.assertIsNot(room.sockets.get("caller"), first_ws)
                                    self.assertFalse(room.ended)
                                    await caller_page.wait_for_function(
                                        "() => (document.querySelector('#stateText')?.textContent || '').includes('Waiting')",
                                        timeout=5000,
                                    )

                                    # Callee joins and both see Listening
                                    callee_page = await ctx.new_page()
                                    await callee_page.goto(
                                        f"{base}/call/{rid}?role=callee&lang=kn-IN",
                                        wait_until="domcontentloaded",
                                    )
                                    await callee_page.wait_for_function(
                                        "() => document.documentElement.lang === 'kn'",
                                        timeout=5000,
                                    )
                                    await callee_page.locator("#answerBtn").click()

                                    await caller_page.wait_for_function(
                                        "() => (document.querySelector('#stateText')?.textContent || '').trim() === 'Listening'",
                                        timeout=5000,
                                    )
                                    kn = await callee_page.evaluate("() => window.CT_GET_LOCALE('kn-IN')")
                                    await callee_page.wait_for_function(
                                        "(exp) => (document.querySelector('#stateText')?.textContent || '').trim() === exp",
                                        arg=kn["listening"],
                                        timeout=5000,
                                    )
                                    self.assertEqual(sorted(room.sockets.keys()), ["callee", "caller"])
                                finally:
                                    await ctx.close()
                            finally:
                                await browser.close()
                finally:
                    await runner.cleanup()

        asyncio.run(run())

    def test_end_button_closes_room_and_reopened_link_shows_call_link_ended_in_kn(self) -> None:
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
                manager = app[server.MANAGER_KEY]
                fake_tts = _fake_tts_factory()

                runner = web.AppRunner(app)
                await runner.setup()
                site = web.TCPSite(runner, "127.0.0.1", 0)
                await site.start()
                base = f"http://127.0.0.1:{site._server.sockets[0].getsockname()[1]}"
                try:
                    with patch("calls_translator.room.PersistentSTTStream", _FakeSTT), \
                         patch("calls_translator.room.PersistentTTSStream", return_value=fake_tts):
                        async with async_playwright() as p:
                            browser = await p.chromium.launch(headless=True)
                            try:
                                ctx = await browser.new_context(viewport={"width": 390, "height": 844})
                                await ctx.add_init_script(AUDIO_MEDIA_MOCK)
                                try:
                                    r = await ctx.request.post(
                                        f"{base}/api/rooms",
                                        data={"lang_a": "en-IN", "lang_b": "kn-IN", "clone_voice": False},
                                    )
                                    self.assertEqual(r.status, 201)
                                    rid = (await r.json())["room_id"]
                                    room = manager.get(rid)

                                    caller_page = await ctx.new_page()
                                    await caller_page.goto(f"{base}/call/{rid}?role=caller", wait_until="domcontentloaded")
                                    await caller_page.locator("#joinBtn").click()
                                    await caller_page.wait_for_selector("#activeControls:not(.hidden)", timeout=5000)

                                    # Deliberate End closes the room immediately
                                    await caller_page.locator("#hangupBtn").click()
                                    for _ in range(40):
                                        if room.ended:
                                            break
                                        await asyncio.sleep(0.05)
                                    self.assertTrue(room.ended)

                                    # Reopen the same link as callee in kn-IN -> 4404 -> callLinkEnded
                                    callee_page = await ctx.new_page()
                                    await callee_page.goto(
                                        f"{base}/call/{rid}?role=callee&lang=kn-IN",
                                        wait_until="domcontentloaded",
                                    )
                                    await callee_page.wait_for_function(
                                        "() => document.documentElement.lang === 'kn'",
                                        timeout=5000,
                                    )
                                    kn = await callee_page.evaluate("() => window.CT_GET_LOCALE('kn-IN')")
                                    await callee_page.locator("#answerBtn").click()
                                    await callee_page.wait_for_function(
                                        "(exp) => (document.querySelector('#stateText')?.textContent || '').trim() === exp",
                                        arg=kn["callLinkEnded"],
                                        timeout=5000,
                                    )
                                    self.assertEqual(
                                        (await callee_page.locator("#toast").text_content() or "").strip(),
                                        kn["callLinkEnded"],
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
