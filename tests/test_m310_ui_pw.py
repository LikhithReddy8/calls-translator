"""M310 #2 & #3 (zero API): Playwright proof for #gateToggleText contrast >= 4.5:1 and post-join emptyHint."""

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


class TestM310UIPW(unittest.TestCase):
    def test_gate_toggle_contrast_and_joined_empty_hint(self) -> None:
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
                                caller_url = base + data["caller_url"]
                                callee_url = base + data["callee_url"]

                                # Caller pre-join -> contrast + pre-join hint
                                await page_a.goto(caller_url, wait_until="domcontentloaded")
                                pre_hint_a = (await page_a.locator("#emptyHint").inner_text()).strip()
                                contrast = await page_a.evaluate("""() => {
                                  function parseRgb(s) {
                                    const m = s.match(/rgba?\\((\\d+),\\s*(\\d+),\\s*(\\d+)/);
                                    return m ? [+m[1], +m[2], +m[3]] : [255, 255, 255];
                                  }
                                  function lum([r, g, b]) {
                                    const c = [r, g, b].map(v => {
                                      v /= 255;
                                      return v <= 0.03928 ? v / 12.92 : Math.pow((v + 0.055) / 1.055, 2.4);
                                    });
                                    return 0.2126 * c[0] + 0.7152 * c[1] + 0.0722 * c[2];
                                  }
                                  const fg = parseRgb(getComputedStyle(document.querySelector('#gateToggleText')).color);
                                  let el = document.querySelector('#gateToggleRow');
                                  let bg = [255, 255, 255];
                                  while (el) {
                                    const cs = getComputedStyle(el).backgroundColor;
                                    if (cs && cs !== 'rgba(0, 0, 0, 0)' && cs !== 'transparent') { bg = parseRgb(cs); break; }
                                    el = el.parentElement;
                                  }
                                  const l1 = lum(fg), l2 = lum(bg);
                                  return (Math.max(l1, l2) + 0.05) / (Math.min(l1, l2) + 0.05);
                                }""")
                                self.assertGreaterEqual(contrast, 4.5)

                                # Caller joins -> hint updates
                                await page_a.locator("#joinBtn").click()
                                await page_a.locator("#hangupBtn").wait_for(state="visible", timeout=5000)
                                post_hint_a = (await page_a.locator("#emptyHint").inner_text()).strip()
                                self.assertNotEqual(post_hint_a, pre_hint_a)

                                # Callee (kn-IN) joins -> hint updates from pre-join text too
                                await page_b.goto(callee_url, wait_until="domcontentloaded")
                                await page_b.locator("#answerBtn").click()
                                await page_b.locator("#hangupBtn").wait_for(state="visible", timeout=5000)
                                post_hint_b = (await page_b.locator("#emptyHint").inner_text()).strip()
                                self.assertNotIn("ಕೆಳಗಿನ ಬಟನ್", post_hint_b)

                                await ctx_a.close()
                                await ctx_b.close()
                            finally:
                                await browser.close()
                    finally:
                        await runner.cleanup()

        asyncio.run(run())


if __name__ == "__main__":
    unittest.main()
