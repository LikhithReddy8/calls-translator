"""Call page (zero API): learning progress shows on the speaker's own note, never as "standard voice"."""

from __future__ import annotations

from pathlib import Path
import sys

import pytest
pytest.importorskip("playwright")  # skip (not error) when Playwright is missing
from playwright.async_api import async_playwright  # noqa: E402,F401  (marks this as a browser test file)

sys.path.insert(0, str(Path(__file__).resolve().parent))
import test_stranger_fixes_pw as base_pw  # noqa: E402

from calls_translator import server  # noqa: E402

_FAKE_MIC = """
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


def test_call_page_shows_learning_progress():
    async def scenario(app, base, page):
        mgr = app[server.MANAGER_KEY]
        await page.context.add_init_script(_FAKE_MIC)
        r = await page.context.request.post(
            f"{base}/api/rooms", data={"lang_a": "en-IN", "lang_b": "kn-IN", "clone_voice": True})
        rid = (await r.json())["room_id"]
        await page.goto(f"{base}/call/{rid}?role=caller&lang=en-IN", wait_until="domcontentloaded")
        await page.locator("#joinBtn").click()
        await page.locator("#ownVoiceYes").click(timeout=5000)
        room = mgr.rooms[rid]

        async def shows(sel, part):
            await page.wait_for_function(
                "([s, t]) => document.querySelector(s).textContent.includes(t)", arg=[sel, part], timeout=5000)

        await shows("#ownVoiceText", "talked for a few seconds")
        await room.broadcast_json({"type": "own_voice", "role": "caller", "status": "learning", "have": 2.5, "need": 4.0})
        await shows("#ownVoiceText", "2.5 / 4 s")
        assert "not cloned" not in (await page.locator("#ownVoiceText").text_content() or "")
        await room.broadcast_json({"type": "own_voice", "role": "callee", "status": "consented"})
        await room.broadcast_json({"type": "own_voice", "role": "callee", "status": "learning", "have": 1.0, "need": 4.0})
        await room.broadcast_json({"type": "own_voice", "role": "caller", "status": "on"})
        await shows("#ownVoiceText", "now hears")
        assert "agreed" in (await page.locator("#peerOwnVoiceText").text_content() or "")

    base_pw.TestStrangerTestFixesPW()._run(scenario)
