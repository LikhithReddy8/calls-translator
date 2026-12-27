"""Zero-credit Playwright + unit tests for M23 (elder-first callee screen, i18n, a11y, greeting cache).

Run from workspace root:
    python3 -m unittest app/tests/test_m23_callee_a11y_pw.py -v
"""

from __future__ import annotations

import asyncio
from pathlib import Path
import sys
import tempfile
import unittest
import wave

from aiohttp import web
import pytest
pytest.importorskip("playwright")  # skip (not error) when Playwright is missing, even if the file is named on the command line
from playwright.async_api import async_playwright

APP_DIR = Path(__file__).resolve().parent.parent
if str(APP_DIR) not in sys.path:
    sys.path.insert(0, str(APP_DIR))

from calls_translator import config, server  # noqa: E402
from calls_translator.greetings import GREETING_TEXTS, INDIC_GREETING_LANGS  # noqa: E402


def _make_tiny_wav(path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(path), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(16000)
        wf.writeframes(b"\x00\x00" * 1600)


_CONTRAST_JS = r"""
(selectors) => {
  function parseRgb(str) {
    const m = (str || '').match(/rgba?\((\d+),\s*(\d+),\s*(\d+)(?:,\s*([0-9.]+))?\)/);
    if (!m) return null;
    return [Number(m[1]), Number(m[2]), Number(m[3]), m[4] === undefined ? 1 : Number(m[4])];
  }
  function effectiveBg(el) {
    let cur = el;
    while (cur && cur !== document.documentElement) {
      const bg = parseRgb(getComputedStyle(cur).backgroundColor);
      if (bg && bg[3] > 0.85) return bg;
      cur = cur.parentElement;
    }
    return [244, 247, 246, 1];
  }
  function lum([r, g, b]) {
    const a = [r, g, b].map((v) => {
      const s = v / 255;
      return s <= 0.03928 ? s / 12.92 : Math.pow((s + 0.055) / 1.055, 2.4);
    });
    return 0.2126 * a[0] + 0.7152 * a[1] + 0.0722 * a[2];
  }
  function ratio(fg, bg) {
    const l1 = lum(fg), l2 = lum(bg);
    return (Math.max(l1, l2) + 0.05) / (Math.min(l1, l2) + 0.05);
  }
  const results = [];
  for (const sel of selectors) {
    const el = document.querySelector(sel);
    if (!el || el.offsetParent === null) continue;
    const cs = getComputedStyle(el);
    const fg = parseRgb(cs.color);
    const bg = effectiveBg(el);
    if (!fg || !bg) continue;
    const fs = parseFloat(cs.fontSize) || 16;
    const fw = parseInt(cs.fontWeight, 10) || 400;
    const isLarge = fs >= 24 || (fs >= 18.66 && fw >= 700);
    results.push({ sel, ratio: Number(ratio(fg, bg).toFixed(2)), min: isLarge ? 3.0 : 4.5, fs });
  }
  return results;
}
"""

_TAP_TARGETS_JS = r"""
() => {
  const issues = [];
  const els = document.querySelectorAll('a, button, select, input');
  for (const el of els) {
    const cs = getComputedStyle(el);
    if (el.offsetParent === null || cs.visibility === 'hidden' || cs.display === 'none') continue;
    const r = el.getBoundingClientRect();
    if (r.width === 0 || r.height === 0) continue;
    if (r.height < 48 || r.width < 48) {
      issues.push({ id: el.id || el.tagName, text: (el.textContent || '').trim().slice(0, 24), w: Math.round(r.width), h: Math.round(r.height) });
    }
    const label = (el.getAttribute('aria-label') || el.textContent || '').trim();
    if (!label && el.tagName !== 'SELECT') {
      issues.push({ id: el.id || el.tagName, error: 'missing_accessible_name' });
    }
  }
  return issues;
}
"""


class TestM23CalleeExperienceAndA11y(unittest.TestCase):
    def test_greeting_texts_cover_all_10_indic_langs_without_nickname(self):
        self.assertEqual(len(INDIC_GREETING_LANGS), 10)
        for code in INDIC_GREETING_LANGS:
            txt = GREETING_TEXTS[code]
            self.assertTrue(len(txt) >= 10, f"Too short greeting for {code}")
            self.assertNotIn("ajji", txt.lower())

    def test_callee_incoming_i18n_a11y_and_try_page(self):
        async def run():
            with tempfile.TemporaryDirectory() as td:
                cfg = config.Settings(
                    sarvam_api_key="",
                    host="127.0.0.1",
                    port=0,
                    vad_silence_ms=200,
                    echo_hangover_ms=250,
                    speculative_min_stable=2,
                    enable_speculative=True,
                    enable_clause_tts=True,
                    translator_engine="llm_stream",
                    utterance_merge_ms=600,
                    max_call_seconds=180,
                    max_daily_calls=20,
                    max_calls_per_ip_day=20,
                    demo_disabled=False,
                    usage_path=Path(td) / "u.jsonl",
                    cache_dir=Path(td),
                )
                # Seed cached greeting WAVs so zero live calls are ever made.
                for lang in INDIC_GREETING_LANGS:
                    _make_tiny_wav(Path(td) / "greetings" / f"{lang}.wav")

                app = server.create_app(cfg)
                runner = web.AppRunner(app)
                await runner.setup()
                site = web.TCPSite(runner, "127.0.0.1", 0)
                await site.start()
                base = f"http://127.0.0.1:{site._server.sockets[0].getsockname()[1]}"
                errors: list[str] = []

                try:
                    # 0. Verify cached greeting endpoint returns X-Greeting-Cache: hit
                    import aiohttp
                    async with aiohttp.ClientSession() as session:
                        async with session.get(f"{base}/api/greeting/kn-IN") as r:
                            self.assertEqual(r.status, 200)
                            self.assertEqual(r.headers.get("X-Greeting-Cache"), "hit")
                            self.assertEqual(r.content_type, "audio/wav")

                    async with async_playwright() as p:
                        browser = await p.chromium.launch(headless=True)

                        # 1. Create a real room (en-IN -> kn-IN) and check incoming-call screen
                        ctx = await browser.new_context(viewport={"width": 390, "height": 844}, reduced_motion="reduce")
                        page = await ctx.new_page()
                        page.on("pageerror", lambda e: errors.append(str(e)))
                        greeting_hits: list[str] = []
                        ext_audio_reqs: list[str] = []
                        page.on("request", lambda req: (
                            greeting_hits.append(req.url) if "/api/greeting/" in req.url else None,
                            ext_audio_reqs.append(req.url) if req.url.endswith(".mp3") else None,
                        ))
                        await page.add_init_script("""
                          window.__ringOsc = 0;
                          window.__wsOpens = 0;
                          window.AudioContext = class FakeAC {
                            constructor() { this.sampleRate = 16000; this.state = 'running'; this.currentTime = 0; this.destination = {}; }
                            async resume() {}
                            async close() {}
                            async decodeAudioData() { return { duration: 0.2 }; }
                            createOscillator() { window.__ringOsc += 1; return { type: '', frequency: { setValueAtTime() {} }, connect() {}, start() {}, stop() {} }; }
                            createGain() { return { gain: { setValueAtTime() {}, exponentialRampToValueAtTime() {} }, connect() {} }; }
                            createBuffer(c, l, r) { return { duration: l / r, copyToChannel() {} }; }
                            createBufferSource() { return { buffer: null, connect() {}, start() {}, stop() {} }; }
                            createMediaStreamSource() { return { connect() {}, disconnect() {} }; }
                            createScriptProcessor() { return { connect() {}, disconnect() {}, onaudioprocess: null }; }
                          };
                          Object.defineProperty(navigator, 'mediaDevices', {
                            value: { getUserMedia: async () => ({ getTracks: () => [{ stop() {} }] }) },
                            configurable: true,
                          });
                          window.WebSocket = class FakeWS {
                            static OPEN = 1;
                            constructor() {
                              window.__wsOpens += 1;
                              this.readyState = 1;
                              setTimeout(() => {
                                if (this.onopen) this.onopen();
                                if (this.onmessage) this.onmessage({ data: JSON.stringify({ type: 'ready', src_lang: 'kn-IN', tgt_lang: 'en-IN', targets_ms: { direct: 500, translate: 800, tts_ttfa: 120 } }) });
                              }, 15);
                            }
                            send() {}
                            close() { this.readyState = 3; }
                          };
                        """)

                        # Test Decline flow first (kn-IN)
                        await page.goto(f"{base}/call/r1?role=callee&peer=Rohan&lang=kn-IN", wait_until="networkidle")
                        self.assertTrue(await page.locator("#incomingCallScreen").is_visible())
                        self.assertIn("Rohan", await page.locator("#incomingTitle").text_content() or "")
                        self.assertEqual(await page.evaluate("document.documentElement.lang"), "kn")
                        self.assertGreaterEqual(await page.evaluate("window.__ringOsc"), 1)
                        self.assertEqual(ext_audio_reqs, [])

                        # Reduced motion collapses animation duration
                        anim_dur = await page.evaluate("getComputedStyle(document.getElementById('incomingAvatar'), '::after').animationDuration")
                        self.assertIn(anim_dur, ("0.000001s", "0.001ms", "1e-06s", "0s"))

                        # Check tap targets >= 48px and AA contrast on incoming call screen
                        self.assertEqual(await page.evaluate(_TAP_TARGETS_JS), [])
                        for c in await page.evaluate(_CONTRAST_JS, ["#homeLink", "#incomingEyebrow", "#incomingTitle", "#incomingSub", "#declineBtn", "#answerBtn"]):
                            self.assertGreaterEqual(c["ratio"], c["min"], f"Low contrast on incoming {c}")

                        await page.click("#declineBtn")
                        self.assertTrue(await page.locator("#declinedScreen").is_visible())
                        self.assertEqual(await page.evaluate("window.__wsOpens"), 0)

                        # Test Answer flow + greeting fetched exactly once
                        await page.goto(f"{base}/call/r2?role=callee&peer=Rohan&lang=kn-IN", wait_until="networkidle")
                        await page.click("#answerBtn")
                        await page.wait_for_selector("#activeControls:not(.hidden)", timeout=3000)
                        await page.wait_for_timeout(120)
                        self.assertEqual(len(greeting_hits), 1)
                        self.assertTrue(greeting_hits[0].endswith("/api/greeting/kn-IN"))
                        self.assertEqual(await page.evaluate("window.__wsOpens"), 1)
                        self.assertEqual(await page.evaluate(_TAP_TARGETS_JS), [])

                        # Check full i18n across all 10 Indic languages (no hardcoded English leaks!)
                        banned_en = ("Incoming call", "is calling you", "Tap green to answer", "Answer", "Decline", "Start speaking", "Translated call", "Ready to join", "Dev stats")
                        for code in INDIC_GREETING_LANGS:
                            await page.goto(f"{base}/call/langtest?role=callee&peer=Rohan&lang={code}", wait_until="networkidle")
                            vis_txt = await page.evaluate("document.getElementById('incomingCallScreen').innerText")
                            for eng in banned_en:
                                self.assertNotIn(eng, vis_txt, f"English leak {eng!r} found for {code}: {vis_txt!r}")
                            self.assertNotIn("ajji", vis_txt.lower(), f"Forbidden nickname in {code}")
                            html_lang = await page.evaluate("document.documentElement.lang")
                            self.assertNotEqual(html_lang, "en", f"html lang stayed 'en' for {code}")
                        await ctx.close()

                        # 2. Accessibility check on /try
                        tctx = await browser.new_context(viewport={"width": 1280, "height": 800})
                        tpage = await tctx.new_page()
                        tpage.on("pageerror", lambda e: errors.append(f"try: {e}"))
                        await tpage.goto(f"{base}/try", wait_until="networkidle")
                        self.assertEqual(await tpage.locator("h1").count(), 1)
                        self.assertEqual(await tpage.evaluate(_TAP_TARGETS_JS), [])
                        for c in await tpage.evaluate(_CONTRAST_JS, ["a.chip-link", "h1", "#startBtn", "#tryStatus", ".panel-title", ".empty-hint"]):
                            self.assertGreaterEqual(c["ratio"], c["min"], f"Low contrast on /try {c}")
                        await tctx.close()
                        await browser.close()
                finally:
                    await runner.cleanup()

                self.assertEqual(errors, [], f"Browser JS errors: {errors}")

        asyncio.run(run())


if __name__ == "__main__":
    unittest.main()
