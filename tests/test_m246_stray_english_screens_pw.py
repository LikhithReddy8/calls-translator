"""M246 (zero API): Playwright check for stray English on declined, after-call, peer-left, mic-help, reconnect toast, and /memories?lang=X in 10 non-English languages."""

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

ALLOW_TOKENS = re.compile(r"\b(AI|Sarvam|Bulbul)\b")
# OS/browser UI labels & protocol names that must stay English so elders can match the phone's settings menu:
ALLOW_MIC_HELP_TOKENS = re.compile(
    r"\b(iPhone|Safari|aA|Website|Settings|Microphone|Allow|Android|Chrome|Permissions|HTTPS)\b"
)
ASCII_WORD = re.compile(r"[A-Za-z]{2,}")

# Strings intentionally kept English with reasons:
ALLOW_EXACT: dict[str, str] = {}

COLLECT_JS = """() => {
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

MOCK_CALL_INIT = """
  window.__ws = null;
  window.__micReject = false;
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
    value: {
      getUserMedia: async () => {
        if (window.__micReject) {
          throw Object.assign(new Error('Permission denied'), { name: 'NotAllowedError' });
        }
        return { getTracks: () => [{ stop() {} }] };
      },
    },
  });
"""


def _is_stray_english(text: str, elem_prefix: str = "") -> bool:
    s = text.strip()
    if not s or s in ALLOW_EXACT:
        return False
    cleaned = ALLOW_TOKENS.sub("", s)
    if elem_prefix in ("#micIosTip", "#micAndroidTip", "#micHttpsTip"):
        cleaned = ALLOW_MIC_HELP_TOKENS.sub("", cleaned)
    return bool(ASCII_WORD.search(cleaned))


def _scan(items: list[str]) -> list[str]:
    out = []
    for item in items:
        prefix, _, body = item.partition(": ")
        if not _:
            body, prefix = item, ""
        if _is_stray_english(body, prefix):
            out.append(item)
    return out


class TestM246StrayEnglishScreensPW(unittest.TestCase):
    def test_other_elder_screens_have_no_stray_english_in_10_languages(self) -> None:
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
                            await ctx.add_init_script(MOCK_CALL_INIT)
                            try:
                                r = await ctx.request.post(
                                    f"{base}/api/rooms",
                                    data={"lang_a": "en-IN", "lang_b": "kn-IN", "clone_voice": False},
                                )
                                self.assertEqual(r.status, 201)
                                rid = (await r.json())["room_id"]

                                findings: dict[str, list[str]] = {}

                                for lang, html_lang in NON_EN_LANGS:
                                    # 1. Declined screen (#declinedScreen)
                                    page = await ctx.new_page()
                                    await page.route(
                                        f"**/api/rooms/{rid}/decline",
                                        lambda route: route.fulfill(status=200, content_type="application/json", body='{"ok":true}'),
                                    )
                                    await page.goto(f"{base}/call/{rid}?role=callee&lang={lang}", wait_until="domcontentloaded")
                                    await page.wait_for_function("exp => document.documentElement.lang === exp", arg=html_lang, timeout=5000)
                                    await page.locator("#declineBtn").click()
                                    await page.locator("#declinedScreen").wait_for(state="visible", timeout=5000)
                                    self.assertTrue(await page.locator("#declinedScreen").is_visible())
                                    stray = _scan(await page.evaluate(COLLECT_JS))
                                    if stray:
                                        findings[f"{lang} declined"] = stray
                                    await page.close()

                                    # 2. Peer-left banner + After-call home button
                                    page = await ctx.new_page()
                                    await page.goto(f"{base}/call/{rid}?role=callee&lang={lang}", wait_until="domcontentloaded")
                                    await page.wait_for_function("exp => document.documentElement.lang === exp", arg=html_lang, timeout=5000)
                                    await page.locator("#answerBtn").click()
                                    await page.wait_for_function("() => window.__ws !== null", timeout=5000)
                                    await page.evaluate(
                                        """(srcLang) => {
                                          window.__ws.onmessage({ data: JSON.stringify({ type: 'ready', src_lang: srcLang, tgt_lang: 'en-IN', tgt_label: 'English', gate_mode: 'aec+gate' }) });
                                          window.__ws.onmessage({ data: JSON.stringify({ type: 'participants', roles: ['caller', 'callee'] }) });
                                          window.__ws.onmessage({ data: JSON.stringify({ type: 'participants', roles: ['callee'] }) });
                                        }""",
                                        lang,
                                    )
                                    self.assertTrue(await page.locator("#peerLeftBanner").is_visible())
                                    stray = _scan(await page.evaluate(COLLECT_JS))
                                    if stray:
                                        findings[f"{lang} peerLeft"] = stray

                                    # After-call card (#afterCallHomeBtn)
                                    await page.locator("#hangupBtn").click()
                                    self.assertTrue(await page.locator("#afterCallHomeBtn").is_visible())
                                    stray = _scan(await page.evaluate(COLLECT_JS))
                                    if stray:
                                        findings[f"{lang} afterCall"] = stray
                                    await page.close()

                                    # 2b. Reconnect -> connectionLost toast
                                    page = await ctx.new_page()
                                    await page.goto(f"{base}/call/{rid}?role=callee&lang={lang}", wait_until="domcontentloaded")
                                    await page.wait_for_function("exp => document.documentElement.lang === exp", arg=html_lang, timeout=5000)
                                    await page.locator("#answerBtn").click()
                                    await page.wait_for_function("() => window.__ws !== null", timeout=5000)
                                    await page.evaluate(
                                        """(srcLang) => {
                                          window.__ws.onmessage({ data: JSON.stringify({ type: 'ready', src_lang: srcLang, tgt_lang: 'en-IN', tgt_label: 'English', gate_mode: 'aec+gate' }) });
                                          for (let i = 0; i < 6; i++) {
                                            if (window.__ws && window.__ws.onclose) window.__ws.onclose();
                                          }
                                        }""",
                                        lang,
                                    )
                                    self.assertTrue(await page.locator("#toast").is_visible())
                                    stray = _scan(await page.evaluate(COLLECT_JS))
                                    if stray:
                                        findings[f"{lang} reconnectToast"] = stray
                                    await page.close()

                                    # 3. Mic-help card (#micHelpCard)
                                    page = await ctx.new_page()
                                    await page.goto(f"{base}/call/{rid}?role=callee&lang={lang}", wait_until="domcontentloaded")
                                    await page.wait_for_function("exp => document.documentElement.lang === exp", arg=html_lang, timeout=5000)
                                    await page.evaluate("() => { window.__micReject = true; }")
                                    await page.locator("#answerBtn").click()
                                    await page.locator("#micHelpCard").wait_for(state="visible", timeout=5000)
                                    self.assertTrue(await page.locator("#micHelpCard").is_visible())
                                    self.assertTrue(await page.locator("#toast").is_visible())
                                    stray = _scan(await page.evaluate(COLLECT_JS))
                                    if stray:
                                        findings[f"{lang} micHelp"] = stray
                                    await page.close()

                                    # 4. /memories?lang=X
                                    page = await ctx.new_page()
                                    await page.goto(f"{base}/memories?lang={lang}", wait_until="domcontentloaded")
                                    await page.wait_for_function("exp => document.documentElement.lang === exp", arg=html_lang, timeout=5000)
                                    stray = _scan(await page.evaluate(COLLECT_JS))
                                    if stray:
                                        findings[f"{lang} memories"] = stray
                                    await page.close()

                                self.assertEqual(findings, {}, f"Stray English found: {findings}")
                            finally:
                                await ctx.close()
                        finally:
                            await browser.close()
                finally:
                    await runner.cleanup()

        asyncio.run(run())


if __name__ == "__main__":
    unittest.main()
