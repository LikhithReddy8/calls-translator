"""Stranger-test fixes (zero API): /try keeps the home page languages, switches pair mid-call,
shows Save memory only after speech, hides empty latency chips, offers own voice; home shows the invite."""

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


def _settings(td: str) -> config.Settings:
    return config.Settings(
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


async def _wait_rooms(mgr, n: int):
    for _ in range(80):
        rooms = list(mgr.rooms.values())
        if len(rooms) >= n and "caller" in rooms[-1].sockets and "callee" in rooms[-1].sockets:
            return rooms[-1]
        await asyncio.sleep(0.05)
    raise AssertionError(f"expected {n} rooms with both legs, have {len(mgr.rooms)}")


class TestStrangerTestFixesPW(unittest.TestCase):
    def _run(self, scenario):
        async def run():
            with tempfile.TemporaryDirectory() as td, \
                 patch("calls_translator.room.PersistentSTTStream", _FakeSTT), \
                 patch("calls_translator.room.PersistentTTSStream", _FakeTTS):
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
                            ctx = await browser.new_context(viewport={"width": 1280, "height": 800})
                            await ctx.add_init_script(_FAKE_AUDIO_INIT)
                            try:
                                await scenario(app, base, await ctx.new_page())
                            finally:
                                await ctx.close()
                        finally:
                            await browser.close()
                finally:
                    await runner.cleanup()

        asyncio.run(run())

    def test_try_uses_languages_from_link_and_switches_pair_mid_call(self):
        async def scenario(app, base, page):
            mgr = app[server.MANAGER_KEY]
            await page.goto(f"{base}/try?a=hi-IN&b=ta-IN", wait_until="domcontentloaded")
            await page.wait_for_function("() => document.getElementById('langA').value === 'hi-IN'", timeout=5000)
            self.assertEqual(await page.locator("#langB").input_value(), "ta-IN")
            self.assertIn("Speak as Caller", await page.locator("#micCallerBtn").text_content() or "")
            # The bundled samples are English/Kannada only, so they are not offered for this pair.
            self.assertTrue(await page.locator("#sampleCallerRow").is_hidden())
            self.assertTrue(await page.locator("#sampleCalleeRow").is_hidden())

            await page.locator("#startBtn").click()
            first = await _wait_rooms(mgr, 1)
            self.assertEqual(first.leg_languages("caller")[0], "hi-IN")

            # Changing a language mid-call starts a new call with the new pair (no dead dropdown).
            await page.locator("#langB").select_option("kn-IN")
            second = await _wait_rooms(mgr, 2)
            self.assertIsNot(first, second)
            self.assertEqual(second.leg_languages("callee")[0], "kn-IN")
            self.assertTrue(await page.locator("#sampleCalleeRow").is_visible())

            # The pair is remembered for the next visit.
            await page.goto(f"{base}/try", wait_until="domcontentloaded")
            await page.wait_for_function("() => document.getElementById('langB').value === 'kn-IN'", timeout=5000)
            self.assertEqual(await page.locator("#langA").input_value(), "hi-IN")
        self._run(scenario)

    def test_save_memory_and_latency_chip_appear_only_with_real_content(self):
        async def scenario(app, base, page):
            mgr = app[server.MANAGER_KEY]
            await page.goto(f"{base}/try", wait_until="domcontentloaded")
            await page.wait_for_function("() => document.getElementById('langA').options.length > 0", timeout=5000)
            await page.locator("#startBtn").click()
            room = await _wait_rooms(mgr, 1)
            await page.wait_for_function("() => !document.getElementById('micCallerBtn').disabled", timeout=5000)
            self.assertTrue(await page.locator("#saveMemBtn").is_hidden())
            self.assertTrue(await page.locator("#calleeChip").is_hidden())

            await room.send_json("callee", {"type": "caption", "tgt_text": "ಊಟ ಆಯ್ತಾ?", "src_text": "Did you eat?"})
            await room.send_json("callee", {"type": "latency", "hud": {"last": {"eos_to_first_audio_ms": 640, "direction": "translate", "tgt_lang": "kn-IN"}}})
            await page.locator("#saveMemBtn").wait_for(state="visible", timeout=5000)
            await page.locator("#calleeChip").wait_for(state="visible", timeout=5000)
            self.assertEqual((await page.locator("#calleeChip").text_content() or "").strip(), "⚡ 640 ms")
            self.assertTrue(await page.locator("#callerChip").is_hidden())
        self._run(scenario)

    def test_own_voice_toggle_creates_cloning_room_and_gives_consent(self):
        async def scenario(app, base, page):
            mgr = app[server.MANAGER_KEY]
            await page.goto(f"{base}/try", wait_until="domcontentloaded")
            await page.wait_for_function("() => document.getElementById('langA').options.length > 0", timeout=5000)
            await page.locator("#ownVoiceToggle").click()
            self.assertEqual(await page.locator("#ownVoiceToggle").get_attribute("aria-pressed"), "true")
            self.assertTrue(await page.locator("#ownVoiceNote").is_visible())
            await page.locator("#startBtn").click()
            room = await _wait_rooms(mgr, 1)
            self.assertTrue(room.clone_voice)
            for _ in range(60):
                if room.voice_consent == {"caller", "callee"}:
                    break
                await asyncio.sleep(0.05)
            self.assertEqual(room.voice_consent, {"caller", "callee"})
            # The badge on the listening panel says whose voice it will be.
            await page.wait_for_function("() => document.getElementById('calleeAiBadge').textContent.includes('Caller')", timeout=5000)
        self._run(scenario)

    def test_own_voice_mid_call_keeps_the_call_and_shows_progress(self):
        async def scenario(app, base, page):
            mgr = app[server.MANAGER_KEY]
            await page.goto(f"{base}/try", wait_until="domcontentloaded")
            await page.wait_for_function("() => document.getElementById('langA').options.length > 0", timeout=5000)
            await page.locator("#startBtn").click()
            room = await _wait_rooms(mgr, 1)
            await page.wait_for_function("() => !document.getElementById('micCallerBtn').disabled", timeout=5000)
            self.assertEqual(room.voice_consent, set())  # nothing is sampled until the switch is on
            self.assertTrue(await page.locator("#voicePanel").is_hidden())

            await page.locator("#ownVoiceToggle").click()
            for _ in range(60):
                if room.voice_consent == {"caller", "callee"}:
                    break
                await asyncio.sleep(0.05)
            self.assertEqual(room.voice_consent, {"caller", "callee"})
            self.assertEqual(len(mgr.rooms), 1)  # same call, no restart
            self.assertTrue(await page.locator("#voicePanel").is_visible())

            async def shows(role, text):
                await page.wait_for_function(
                    "([id, t]) => document.getElementById(id).textContent.includes(t)", arg=[f"{role}VoiceText", text], timeout=5000)

            await shows("caller", "Speak as Caller")
            await room.broadcast_json({"type": "own_voice", "role": "caller", "status": "learning", "have": 2.0, "need": 4.0})
            await shows("caller", "2 of 4 seconds")
            self.assertEqual(await page.locator("#callerVoiceBar").get_attribute("aria-valuenow"), "50")
            await shows("callee", "Speak as Callee")  # each side is learnt separately
            await room.broadcast_json({"type": "own_voice", "role": "caller", "status": "on"})
            await shows("caller", "Ready")
            await room.broadcast_json({"type": "own_voice", "role": "callee", "status": "off", "reason": "unavailable"})
            await shows("callee", "not available")

            await page.locator("#ownVoiceToggle").click()
            await page.locator("#voicePanel").wait_for(state="hidden", timeout=5000)
        self._run(scenario)

    def test_home_remembers_languages_links_try_and_shows_invite(self):
        async def scenario(app, base, page):
            await page.goto(f"{base}/", wait_until="domcontentloaded")
            await page.wait_for_function("() => document.getElementById('langA').options.length > 0", timeout=5000)
            await page.locator("#langA").select_option("hi-IN")
            await page.locator("#langB").select_option("ta-IN")
            self.assertEqual(await page.locator("#tryLink").get_attribute("href"), "/try?a=hi-IN&b=ta-IN")

            await page.set_viewport_size({"width": 390, "height": 700})
            await page.locator("#createBtn").click()
            await page.locator("#linksCard").wait_for(state="visible", timeout=5000)
            await page.wait_for_function("() => document.activeElement && document.activeElement.id === 'callerLink'", timeout=5000)
            await page.wait_for_function(
                "() => { const r = document.getElementById('linksCard').getBoundingClientRect(); return r.top < innerHeight && r.bottom > 0; }",
                timeout=5000,
            )

            await page.reload(wait_until="domcontentloaded")
            await page.wait_for_function("() => document.getElementById('langA').value === 'hi-IN'", timeout=5000)
            self.assertEqual(await page.locator("#langB").input_value(), "ta-IN")
        self._run(scenario)

    def test_language_switch_keeps_what_was_said_and_end_call_clears_it(self):
        async def scenario(app, base, page):
            mgr = app[server.MANAGER_KEY]
            await page.goto(f"{base}/try", wait_until="domcontentloaded")
            await page.wait_for_function("() => document.getElementById('langA').options.length > 0", timeout=5000)
            await page.locator("#startBtn").click()
            room = await _wait_rooms(mgr, 1)
            await page.wait_for_function("() => !document.getElementById('micCallerBtn').disabled", timeout=5000)
            await room.send_json("callee", {"type": "caption", "tgt_text": "ಊಟ ಆಯ್ತಾ?", "src_text": "Did you eat?"})
            await page.locator("#calleeCaptions .bubble").first.wait_for(timeout=5000)

            await page.locator("#langB").select_option("ta-IN")
            await _wait_rooms(mgr, 2)
            await page.locator("#calleeCaptions .switch-divider").wait_for(timeout=5000)
            self.assertIn("ಊಟ ಆಯ್ತಾ?", await page.locator("#calleeCaptions").inner_text())
            self.assertIn("Tamil", await page.locator("#calleeCaptions .switch-divider").inner_text())
            # The panel with nothing said yet gets no divider.
            self.assertEqual(await page.locator("#callerCaptions .switch-divider").count(), 0)

            # End call is a real reset: the history goes.
            await page.locator("#resetBtn").click()
            await page.locator("#startBtn").wait_for(state="visible", timeout=5000)
            self.assertEqual(await page.locator("#calleeCaptions .bubble").count(), 0)
            self.assertEqual(await page.locator("#calleeCaptions .switch-divider").count(), 0)
        self._run(scenario)


if __name__ == "__main__":
    unittest.main()
