"""M276/M277 (zero API): Playwright check at 320x640 and 390x844 with 200% text + wide-font pass."""

from __future__ import annotations

import asyncio
from pathlib import Path
import sys
import tempfile
import time
import unittest

from aiohttp import web
from playwright.async_api import async_playwright

APP_DIR = Path(__file__).resolve().parent.parent
if str(APP_DIR) not in sys.path:
    sys.path.insert(0, str(APP_DIR))

from calls_translator import autotalk, config, server  # noqa: E402
from calls_translator.memory import CallMemory, CareReminder  # noqa: E402
from test_m247_large_text_pw import MOCK_INIT  # noqa: E402

WIDE_FONT_CSS = '* { font-family: Verdana, "DejaVu Sans", sans-serif !important; letter-spacing: .02em !important; }'

CHECK_320_JS = """(vw) => {
  const issues = [];
  if (document.documentElement.scrollWidth > document.documentElement.clientWidth) {
    issues.push(`horizontal scroll: ${document.documentElement.scrollWidth} > ${document.documentElement.clientWidth}`);
  }
  const isVisible = (el) => {
    if (!el || el.nodeType !== 1) return false;
    const st = getComputedStyle(el);
    if (st.display === 'none' || st.visibility === 'hidden' || st.opacity === '0') return false;
    const r = el.getBoundingClientRect();
    return r.width > 0 && r.height > 0;
  };
  for (const el of document.querySelectorAll('button, a, input[type="checkbox"], select')) {
    if (!isVisible(el)) continue;
    const r = el.getBoundingClientRect();
    const label = el.id ? `#${el.id}` : (el.textContent || '').trim().slice(0, 30);
    if (r.right > vw + 1 || r.left < -1) {
      issues.push(`out of viewport: ${label}`);
    }
    if (r.width < 44 || r.height < 44) {
      issues.push(`tap target <44px (${Math.round(r.width)}x${Math.round(r.height)}): ${label}`);
    }
  }
  return issues;
}"""


CHECK_HERO_JS = """() => {
  const errs = [];
  const nameEl = document.querySelector('#peerName');
  if (nameEl) {
    const walker = document.createTreeWalker(nameEl, NodeFilter.SHOW_TEXT);
    let node;
    while ((node = walker.nextNode())) {
      const txt = node.nodeValue || '';
      const re = /\\S+/g;
      let m;
      while ((m = re.exec(txt)) !== null) {
        const range = document.createRange();
        range.setStart(node, m.index);
        range.setEnd(node, m.index + m[0].length);
        const rects = Array.from(range.getClientRects()).filter((r) => r.width > 0 && r.height > 0);
        const ys = new Set(rects.map((r) => Math.round(r.top)));
        if (ys.size > 1) {
          errs.push(`word split across lines in .contact-name: ${m[0]}`);
        }
      }
    }
  }
  const sub = document.querySelector('.contact-sub');
  if (sub) {
    for (const child of sub.children) {
      const st = getComputedStyle(child);
      if (st.display === 'none' || st.visibility === 'hidden') continue;
      const t = (child.textContent || '').trim();
      if (t.startsWith('·')) {
        errs.push(`orphan dot at start of .contact-sub child: ${t}`);
      }
    }
  }
  return errs;
}"""


async def _check_both_fonts(page, vw: int, label: str) -> None:
    issues = await page.evaluate(CHECK_320_JS, vw)
    if issues:
        raise AssertionError(f"{label} (default font) at {vw}px had issues: {issues}")
    if label == "/call":
        hero_errs = await page.evaluate(CHECK_HERO_JS)
        if hero_errs:
            raise AssertionError(f"{label} hero (default font) at {vw}px had issues: {hero_errs}")
    await page.add_style_tag(content=WIDE_FONT_CSS)
    wide_issues = await page.evaluate(CHECK_320_JS, vw)
    if wide_issues:
        raise AssertionError(f"{label} (wide font) at {vw}px had issues: {wide_issues}")
    if label == "/call":
        wide_hero_errs = await page.evaluate(CHECK_HERO_JS)
        if wide_hero_errs:
            raise AssertionError(f"{label} hero (wide font) at {vw}px had issues: {wide_hero_errs}")


class TestM276SmallScreenPW(unittest.TestCase):
    def test_call_and_privacy_no_overflow_at_320px_and_390px_200pct(self) -> None:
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
                at_svc = app[server.AUTOTALK_KEY]
                mem_store = app[server.MEMORY_KEY].store
                msg = autotalk.AutoTalkMessage(
                    msg_id="m277_kn_replied_1",
                    owner="owner-m277-1",
                    lang_a="en-IN",
                    lang_b="kn-IN",
                    status="replied",
                    created_at=10.0,
                    caller_text="Did you take your tablet?",
                    outgoing_text="ನೀವು ಮಾತ್ರೆ ತಗೊಂಡ್ರಾ?",
                    outgoing_audio_ready=True,
                    outgoing_latency_ms=812,
                    reply_text="Yes, I took it.",
                    reply_audio_ready=True,
                    reply_latency_ms=645,
                )
                at_svc.store.put(msg)
                at_svc.store.save_audio(msg.msg_id, "outgoing", b"RIFF" + b"\x00" * 44)
                at_svc.store.save_audio(msg.msg_id, "reply", b"RIFF" + b"\x00" * 44)

                runner = web.AppRunner(app)
                await runner.setup()
                site = web.TCPSite(runner, "127.0.0.1", 0)
                await site.start()
                base = f"http://127.0.0.1:{site._server.sockets[0].getsockname()[1]}"
                try:
                    async with async_playwright() as p:
                        browser = await p.chromium.launch(headless=True)
                        try:
                            for vw, vh in ((320, 640), (390, 844)):
                                ctx = await browser.new_context(viewport={"width": vw, "height": vh})
                                await ctx.add_init_script(MOCK_INIT)
                                try:
                                    r = await ctx.request.post(
                                        f"{base}/api/rooms",
                                        data={"lang_a": "en-IN", "lang_b": "kn-IN", "clone_voice": False},
                                    )
                                    self.assertEqual(r.status, 201)
                                    rid = (await r.json())["room_id"]

                                    page = await ctx.new_page()
                                    # Seed memory + reminder for this browser's ct_owner cookie
                                    await page.goto(f"{base}/memories?lang=kn-IN", wait_until="domcontentloaded")
                                    cookies = await ctx.cookies()
                                    owner = next((c["value"] for c in cookies if c["name"] == "ct_owner"), "")
                                    self.assertTrue(owner, "ct_owner cookie should be set")
                                    mem_store.put_memory(CallMemory(
                                        memory_id=f"m277_mem_{vw}",
                                        room_id="r277",
                                        date_ist="2026-12-27",
                                        created_at=time.time(),
                                        lang_a="en-IN",
                                        lang_b="kn-IN",
                                        source="call",
                                        summary_a="Discussed BP tablets.",
                                        summary_b="ಬಿಪಿ ಮಾತ್ರೆ ಬಗ್ಗೆ ಮಾತನಾಡಿದೆವು.",
                                        used_llm=True,
                                        owner=owner,
                                    ))
                                    mem_store.add_reminder(CareReminder(
                                        reminder_id=f"m277_rem_{vw}",
                                        memory_id=f"m277_mem_{vw}",
                                        text="Take BP tablet after lunch",
                                        category="health",
                                        owner=owner,
                                    ))

                                    # 1. /call in-call
                                    await page.goto(
                                        f"{base}/call/{rid}?role=callee&lang=kn-IN",
                                        wait_until="domcontentloaded",
                                    )
                                    await page.wait_for_function("() => document.documentElement.lang === 'kn'", timeout=5000)
                                    await page.locator("#answerBtn").click()
                                    await page.wait_for_function("() => window.__ws !== null", timeout=5000)
                                    await page.evaluate("""() => {
                                      document.documentElement.style.fontSize = '200%';
                                      window.__ws.onmessage({ data: JSON.stringify({
                                        type: 'ready', src_lang: 'kn-IN', tgt_lang: 'en-IN', tgt_label: 'English', gate_mode: 'aec+gate'
                                      }) });
                                      window.__ws.onmessage({ data: JSON.stringify({ type: 'state', speaker: 'caller', status: 'playing' }) });
                                    }""")
                                    await _check_both_fonts(page, vw, "/call")

                                    # 2. /autotalk callee
                                    await page.goto(
                                        f"{base}/autotalk/{msg.msg_id}?for=callee&lang=kn-IN",
                                        wait_until="domcontentloaded",
                                    )
                                    await page.wait_for_selector("#detailCard:not(.hidden)", timeout=5000)
                                    await page.evaluate("() => { document.documentElement.style.fontSize = '200%'; }")
                                    await _check_both_fonts(page, vw, "/autotalk")

                                    # 3. /memories?lang=kn-IN
                                    await page.goto(f"{base}/memories?lang=kn-IN", wait_until="domcontentloaded")
                                    await page.wait_for_selector("#memList .card", timeout=5000)
                                    await page.evaluate("() => { document.documentElement.style.fontSize = '200%'; }")
                                    await _check_both_fonts(page, vw, "/memories")

                                    # 4. /privacy?lang=kn-IN
                                    await page.goto(f"{base}/privacy?lang=kn-IN", wait_until="domcontentloaded")
                                    await page.evaluate("() => { document.documentElement.style.fontSize = '200%'; }")
                                    await _check_both_fonts(page, vw, "/privacy")
                                finally:
                                    await ctx.close()
                        finally:
                            await browser.close()
                finally:
                    await runner.cleanup()

        asyncio.run(run())


if __name__ == "__main__":
    unittest.main()
