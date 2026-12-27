"""M245 (zero API): Playwright check for stray English on the elder's call screen in all 10 non-English UI languages."""

from __future__ import annotations

import asyncio
from pathlib import Path
import re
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

NON_EN_LANGS = [
    ("hi-IN", "hi"),
    ("kn-IN", "kn"),
    ("ta-IN", "ta"),
    ("te-IN", "te"),
    ("ml-IN", "ml"),
    ("mr-IN", "mr"),
    ("bn-IN", "bn"),
    ("gu-IN", "gu"),
    ("pa-IN", "pa"),
    ("od-IN", "or"),
]

# Allowed ASCII tokens on an elder's call screen (brand names, "AI", numbers/punctuation/emoji).
ALLOW_TOKENS = re.compile(r"\b(AI|Sarvam|Bulbul)\b")
ASCII_WORD = re.compile(r"[A-Za-z]{2,}")

# Strings intentionally kept English with reasons:
ALLOW_EXACT: dict[str, str] = {}


def _is_stray_english(text: str) -> bool:
    s = text.strip()
    if not s or s in ALLOW_EXACT:
        return False
    cleaned = ALLOW_TOKENS.sub("", s)
    return bool(ASCII_WORD.search(cleaned))


class TestM245NoStrayEnglishPW(unittest.TestCase):
    def test_elder_call_screen_has_no_stray_english_in_10_languages(self) -> None:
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
                              window.__ws = null;
                              window.WebSocket = class MockWS {
                                constructor(url) {
                                  this.url = url;
                                  this.readyState = 1;
                                  this.binaryType = 'arraybuffer';
                                  window.__ws = this;
                                  setTimeout(() => this.onopen && this.onopen(), 10);
                                }
                                send() {}
                                close() { this.readyState = 3; }
                              };
                              window.WebSocket.OPEN = 1;
                              window.AudioContext = class FakeAC {
                                constructor() { this.sampleRate = 16000; this.state = 'running'; this.currentTime = 0; this.destination = {}; }
                                async resume() {}
                                async close() {}
                                async decodeAudioData() { return { duration: 0.1 }; }
                                createOscillator() { return { type: '', frequency: { setValueAtTime() {} }, connect() {}, start() {}, stop() {} }; }
                                createGain() { return { gain: { setValueAtTime() {}, exponentialRampToValueAtTime() {} }, connect() {} }; }
                                createBuffer(c, l, r) { return { duration: l / r, copyToChannel() {} }; }
                                createBufferSource() { return { buffer: null, connect() {}, start() {}, stop() {}, onended: null }; }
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
                                findings: dict[str, list[str]] = {}
                                for lang, html_lang in NON_EN_LANGS:

                                    page = await ctx.new_page()
                                    await page.goto(
                                        f"{base}/call/{rid}?role=callee&lang={lang}",
                                        wait_until="domcontentloaded",
                                    )
                                    await page.wait_for_function(
                                        "expected => document.documentElement.lang === expected",
                                        arg=html_lang,
                                        timeout=5000,
                                    )
                                    collect_js = """() => {
                                      const out = [];
                                      const isVisible = (el) => {
                                        if (!el || el.nodeType !== 1) return false;
                                        const st = getComputedStyle(el);
                                        if (st.display === 'none' || st.visibility === 'hidden' || st.opacity === '0') return false;
                                        const r = el.getBoundingClientRect();
                                        return r.width > 0 && r.height > 0;
                                      };
                                      const w = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
                                      let n;
                                      while ((n = w.nextNode())) {
                                        const txt = (n.nodeValue || '').trim();
                                        if (!txt) continue;
                                        const el = n.parentElement;
                                        if (el && isVisible(el)) out.push(el.id ? `#${el.id}: ${txt}` : txt);
                                      }
                                      for (const el of document.querySelectorAll('[aria-label]')) {
                                        if (isVisible(el)) {
                                          const al = (el.getAttribute('aria-label') || '').trim();
                                          if (al) out.push((el.id ? `#${el.id}` : el.tagName.toLowerCase()) + `[aria-label]: ${al}`);
                                        }
                                      }
                                      return out;
                                    }"""
                                    items_pre = await page.evaluate(collect_js)
                                    await page.locator("#answerBtn").click()
                                    await page.wait_for_function("() => window.__ws !== null", timeout=5000)
                                    await page.evaluate(
                                        """(srcLang) => {
                                      window.__ws.onmessage({ data: JSON.stringify({
                                        type: 'ready', src_lang: srcLang, tgt_lang: 'en-IN', tgt_label: 'English', gate_mode: 'aec+gate'
                                      }) });
                                      window.__ws.onmessage({ data: JSON.stringify({ type: 'state', speaker: 'caller', status: 'playing' }) });
                                      window.__ws.onmessage({ data: new Int16Array(320).buffer });
                                      const btn = document.getElementById('resumeAudioBtn');
                                      if (btn) btn.classList.remove('hidden');
                                      const box = document.getElementById('captions');
                                      if (box) {
                                        box.classList.remove('hidden');
                                        const b = document.createElement('div');
                                        b.className = 'bubble peer bubble-latest';
                                        const p = document.createElement('p');
                                        p.textContent = 'ಕನ್ನಡ ಸಾಲು';
                                        b.appendChild(p);
                                        box.appendChild(b);
                                      }
                                    }""",
                                        lang,
                                    )

                                    items_post = await page.evaluate(collect_js)
                                    stray = [item for item in (items_pre + items_post) if _is_stray_english(item.split(": ", 1)[-1])]
                                    if stray:
                                        findings[lang] = stray
                                    await page.close()
                                self.assertEqual(findings, {}, f"Stray English on elder call screen: {findings}")
                            finally:
                                await ctx.close()
                        finally:
                            await browser.close()
                finally:
                    await runner.cleanup()

        asyncio.run(run())


if __name__ == "__main__":
    unittest.main()
