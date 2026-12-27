"""M188 (zero API): Playwright test ensuring peer own_voice updates never hide my revoke button."""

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


_FAKE_MEDIA_INIT = """
  window.AudioContext = class FakeAC {
    constructor() { this.sampleRate = 16000; this.state = 'running'; this.currentTime = 0; this.destination = {}; }
    async resume() {}
    async close() {}
    async decodeAudioData() { return { duration: 0.1 }; }
    createOscillator() { return { type: '', frequency: { setValueAtTime() {} }, connect() {}, start() {}, stop() {} }; }
    createGain() { return { gain: { setValueAtTime() {}, exponentialRampToValueAtTime() {} }, connect() {} }; }
    createBuffer(c, l, r) { return { duration: l / r, copyToChannel() {} }; }
    createBufferSource() { return { buffer: null, connect() {}, start() {}, stop() {} }; }
    createMediaStreamSource() { return { connect() {}, disconnect() {} }; }
    createScriptProcessor() { return { connect() {}, disconnect() {}, onaudioprocess: null }; }
  };
  Object.defineProperty(navigator, 'mediaDevices', {
    value: { getUserMedia: async () => ({ getTracks: () => [{ stop() {} }] }) },
  });
"""


class TestOwnVoiceSeparateStateM188PW(unittest.TestCase):
    def test_peer_own_voice_off_keeps_my_revoke_button_and_shows_unavailable_copy(self):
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
                            ctx = await browser.new_context(viewport={"width": 390, "height": 844})
                            await ctx.add_init_script(_FAKE_MEDIA_INIT)
                            try:
                                r = await ctx.request.post(
                                    f"{base}/api/rooms",
                                    data={"lang_a": "en-IN", "lang_b": "kn-IN", "clone_voice": True},
                                )
                                self.assertEqual(r.status, 201)
                                rid = (await r.json())["room_id"]
                                room = app[server.MANAGER_KEY].get(rid)
                                self.assertIsNotNone(room)

                                page = await ctx.new_page()
                                await page.goto(
                                    f"{base}/call/{rid}?role=callee&lang=kn-IN",
                                    wait_until="domcontentloaded",
                                )
                                await page.wait_for_function("() => document.documentElement.lang === 'kn'", timeout=5000)
                                await page.locator("#answerBtn").click()
                                await page.locator("#activeControls").wait_for(state="visible", timeout=5000)

                                kn = await page.evaluate("() => window.CT_GET_LOCALE('kn-IN')")
                                # My own voice turns on -> revoke button visible
                                await room.broadcast_json({"type": "own_voice", "role": "callee", "status": "on"})
                                await page.locator("#ownVoiceOff").wait_for(state="visible", timeout=5000)
                                self.assertEqual(
                                    (await page.locator("#ownVoiceText").text_content() or "").strip(),
                                    kn["ownVoiceMineOn"],
                                )

                                # Peer clone fails (unavailable) -> peer note updates, my revoke button MUST stay visible
                                await room.broadcast_json(
                                    {"type": "own_voice", "role": "caller", "status": "off", "reason": "unavailable"}
                                )
                                await page.locator("#peerOwnVoiceNote").wait_for(state="visible", timeout=5000)
                                self.assertEqual(
                                    (await page.locator("#peerOwnVoiceText").text_content() or "").strip(),
                                    kn["ownVoicePeerUnavailable"],
                                )
                                self.assertTrue(await page.locator("#ownVoiceOff").is_visible())
                                self.assertEqual(
                                    (await page.locator("#ownVoiceText").text_content() or "").strip(),
                                    kn["ownVoiceMineOn"],
                                )

                                # My own voice also unavailable -> my text switches and revoke hides
                                await room.broadcast_json(
                                    {"type": "own_voice", "role": "callee", "status": "off", "reason": "unavailable"}
                                )
                                await page.wait_for_function(
                                    "(txt) => document.getElementById('ownVoiceText').textContent.trim() === txt",
                                    arg=kn["ownVoiceMineUnavailable"],
                                    timeout=5000,
                                )
                                self.assertTrue(await page.locator("#ownVoiceOff").is_hidden())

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
