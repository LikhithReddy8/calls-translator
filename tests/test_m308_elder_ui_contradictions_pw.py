"""M308 (zero API): Playwright proof that ended screens hide call-only controls and peer-left clears translating/listening."""

from __future__ import annotations

import asyncio
import json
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


class TestM308ElderUIContradictionsPW(unittest.TestCase):
    def test_link_ended_and_peer_left_do_not_contradict(self) -> None:
        async def run() -> None:
            with tempfile.TemporaryDirectory() as td:
                with (
                    patch("calls_translator.room.PersistentSTTStream", _FakeSTT),
                    patch("calls_translator.room.PersistentTTSStream", _fake_tts_factory()),
                ):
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
                                ctx_a = await browser.new_context(viewport={"width": 390, "height": 844})
                                await ctx_a.add_init_script(AUDIO_MEDIA_MOCK)
                                page_a = await ctx_a.new_page()

                                ctx_b = await browser.new_context(viewport={"width": 390, "height": 844})
                                await ctx_b.add_init_script(AUDIO_MEDIA_MOCK)
                                page_b = await ctx_b.new_page()

                                resp = await page_a.request.post(
                                    f"{base}/api/rooms",
                                    data=json.dumps({"lang_a": "en-IN", "lang_b": "kn-IN"}),
                                    headers={"Content-Type": "application/json"},
                                )
                                data = await resp.json()
                                rid = data["room_id"]
                                caller_url = base + data["caller_url"]
                                callee_url = base + data["callee_url"]

                                await page_b.goto(callee_url, wait_until="domcontentloaded")
                                await page_b.locator("#answerBtn").click()
                                await page_b.locator("#hangupBtn").wait_for(state="visible", timeout=5000)

                                await page_a.goto(caller_url, wait_until="domcontentloaded")
                                await page_a.locator("#joinBtn").click()
                                await page_a.locator("#hangupBtn").wait_for(state="visible", timeout=5000)

                                # 1. Peer talking -> Translating… on elder screen
                                room = app[server.MANAGER_KEY].get(rid)
                                await room.send_json("callee", {"type": "state", "speaker": "caller", "status": "translating"})
                                await page_b.wait_for_function(
                                    "() => (document.querySelector('#stateText')?.textContent || '').includes('ಅನುವಾದಿಸುತ್ತಿದೆ')",
                                    timeout=5000,
                                )

                                # 2. Caller hangs up -> peer-left banner appears and #stateText must NOT stay translating/listening
                                await page_a.locator("#hangupBtn").click()
                                await page_b.locator("#peerLeftBanner").wait_for(state="visible", timeout=5000)
                                state_text = (await page_b.locator("#stateText").inner_text()).strip()
                                self.assertNotIn("ಅನುವಾದಿಸುತ್ತಿದೆ", state_text)
                                self.assertNotIn("ಕೇಳುತ್ತಿದ್ದೇನೆ", state_text)

                                # 3. Elder ends call -> call-only controls hidden
                                await page_b.locator("#peerLeftHangupBtn").click()
                                await page_b.locator("#afterCallHomeBtn").wait_for(state="visible", timeout=5000)
                                self.assertFalse(await page_b.locator("#emptyHint").is_visible())
                                self.assertFalse(await page_b.locator("#replayBtn").is_visible())
                                self.assertFalse(await page_b.locator(".caption-toggles").is_visible())

                                # 4. Elder reopens ended link -> 4404 link ended has no "tap the button below" or replay/toggles
                                await page_b.goto(callee_url, wait_until="domcontentloaded")
                                await page_b.locator("#answerBtn").click()
                                await page_b.wait_for_function(
                                    "() => (document.querySelector('#stateText')?.textContent || '').includes('ಈ ಕರೆ ಲಿಂಕ್ ಮುಗಿದಿದೆ')",
                                    timeout=5000,
                                )
                                self.assertFalse(await page_b.locator("#emptyHint").is_visible())
                                self.assertFalse(await page_b.locator("#replayBtn").is_visible())
                                self.assertFalse(await page_b.locator(".caption-toggles").is_visible())

                                await ctx_a.close()
                                await ctx_b.close()
                            finally:
                                await browser.close()
                    finally:
                        await runner.cleanup()

        asyncio.run(run())


if __name__ == "__main__":
    unittest.main()
