"""M200 (zero API): Playwright check for callee after-call home link & localized /memories?lang=."""

from __future__ import annotations

import asyncio
from pathlib import Path
import sys
import tempfile
import unittest

from aiohttp import web
import pytest
pytest.importorskip("playwright")  # skip (not error) when Playwright is missing, even if the file is named on the command line
from playwright.async_api import async_playwright

APP_DIR = Path(__file__).resolve().parent.parent
if str(APP_DIR) not in sys.path:
    sys.path.insert(0, str(APP_DIR))

from calls_translator import config, server  # noqa: E402


class TestM200MemoryI18nPW(unittest.TestCase):
    def test_callee_after_call_home_keeps_kannada_and_localizes_memories(self) -> None:
        async def run() -> None:
            with tempfile.TemporaryDirectory() as td:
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
                            await ctx.add_init_script("""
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
                            """)
                            try:
                                r = await ctx.request.post(
                                    f"{base}/api/rooms",
                                    data={"lang_a": "en-IN", "lang_b": "kn-IN", "clone_voice": False},
                                )
                                self.assertEqual(r.status, 201)
                                rid = (await r.json())["room_id"]

                                page = await ctx.new_page()
                                await page.goto(
                                    f"{base}/call/{rid}?role=callee&lang=kn-IN",
                                    wait_until="domcontentloaded",
                                )
                                await page.wait_for_function(
                                    "() => document.documentElement.lang === 'kn'",
                                    timeout=5000,
                                )

                                kn = await page.evaluate("() => window.CT_GET_LOCALE('kn-IN')")
                                en = await page.evaluate("() => window.CT_GET_LOCALE('en-IN')")

                                # Answer and hang up to reach after-call state
                                await page.locator("#answerBtn").click()
                                await page.locator("#hangupBtn").wait_for(state="visible", timeout=5000)
                                await page.locator("#hangupBtn").click()

                                home_btn = page.locator("#afterCallHomeBtn")
                                await home_btn.wait_for(state="visible", timeout=5000)
                                href = await home_btn.get_attribute("href")
                                self.assertEqual(href, "/memories?lang=kn-IN")
                                self.assertEqual((await home_btn.text_content() or "").strip(), kn["memTitle"])

                                # Follow the localized link to /memories?lang=kn-IN
                                await home_btn.click()
                                await page.wait_for_url("**/memories?lang=kn-IN", timeout=5000)
                                await page.wait_for_function(
                                    "() => document.documentElement.lang === 'kn'",
                                    timeout=5000,
                                )

                                checks = (
                                    ("memBackLink", "memBack"),
                                    ("memHeading", "memTitle"),
                                    ("memSubtitle", "memSubtitle"),
                                    ("lblStreakCurrent", "memStreakCurrent"),
                                    ("lblStreakLongest", "memStreakLongest"),
                                    ("lblStreakWeek", "memStreakWeek"),
                                    ("lblStreakNext", "memStreakNext"),
                                    ("remHeading", "memRemindersTitle"),
                                    ("memHeadingTimeline", "memTimelineTitle"),
                                )
                                for elem_id, key in checks:
                                    got = (await page.locator(f"#{elem_id}").text_content() or "").strip()
                                    self.assertEqual(got, kn[key], f"{elem_id} ({key}) did not match kn-IN")
                                    self.assertNotEqual(got, en[key], f"{elem_id} ({key}) still English")

                                # Default /memories without ?lang= stays English
                                await page.goto(f"{base}/memories", wait_until="domcontentloaded")
                                self.assertEqual(
                                    (await page.locator("#memHeading").text_content() or "").strip(),
                                    en["memTitle"],
                                )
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
