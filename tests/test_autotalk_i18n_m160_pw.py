"""M160 (zero API): Playwright check that /autotalk/{msg_id} recipient view renders kn-IN i18n."""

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

from calls_translator import autotalk, config, server  # noqa: E402


class TestAutoTalkI18nM160PW(unittest.TestCase):
    def test_recipient_view_kn_in_localized_and_sender_stays_english(self):
        async def run():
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
                svc = app[server.AUTOTALK_KEY]
                msg = autotalk.AutoTalkMessage(
                    msg_id="m160_kn_msg_1234",
                    owner="owner-m160-1234",
                    lang_a="en-IN",
                    lang_b="kn-IN",
                    status="pending_reply",
                    created_at=10.0,
                    caller_text="Did you eat?",
                    outgoing_text="ಊಟ ಆಯ್ತಾ?",
                    outgoing_audio_ready=True,
                    outgoing_latency_ms=120,
                )
                svc.store.put(msg)
                svc.store.save_audio(msg.msg_id, "outgoing", b"RIFF" + b"\x00" * 44)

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
                            try:
                                page = await ctx.new_page()
                                await page.goto(
                                    f"{base}/autotalk/{msg.msg_id}?for=callee",
                                    wait_until="domcontentloaded",
                                )
                                await page.wait_for_function(
                                    "() => document.documentElement.lang === 'kn'",
                                    timeout=5000,
                                )

                                kn = await page.evaluate("() => window.CT_GET_LOCALE('kn-IN')")
                                en = await page.evaluate("() => window.CT_GET_LOCALE('en-IN')")

                                checks = (
                                    ("detailBadge", "atWaitingReply", "text"),
                                    ("outAiVoiceBadge", "aiVoice", "text"),
                                    ("deleteMsgBtn", "atDelete", "text"),
                                    ("replyHeading", "atTalkBack", "text"),
                                    ("recReplyBtn", "atRecordReply", "text"),
                                    ("sendReplyBtn", "atSendReply", "text"),
                                    ("outAudio", "atPlayMsg", "aria-label"),
                                )
                                for elem_id, key, kind in checks:
                                    if kind == "text":
                                        got = (await page.locator(f"#{elem_id}").text_content() or "").strip()
                                    else:
                                        got = (await page.locator(f"#{elem_id}").get_attribute("aria-label") or "").strip()
                                    self.assertEqual(got, kn[key], f"{elem_id} ({key}) did not match kn-IN")
                                    self.assertNotEqual(got, en[key], f"{elem_id} ({key}) stayed English")

                                # Sender/create card stays English
                                composer_h2 = (await page.locator("#composerCard h2").text_content() or "").strip()
                                self.assertEqual(composer_h2, "Send an async translated message")

                                # Without ?for=callee (sender checking reply), page stays English
                                await page.goto(
                                    f"{base}/autotalk/{msg.msg_id}",
                                    wait_until="domcontentloaded",
                                )
                                await page.wait_for_selector("#detailCard:not(.hidden)", timeout=5000)
                                html_lang = await page.evaluate("() => document.documentElement.lang")
                                self.assertEqual(html_lang, "en")
                                self.assertEqual(
                                    (await page.locator("#detailBadge").text_content() or "").strip(),
                                    "Waiting for reply",
                                )
                                self.assertEqual(
                                    (await page.locator("#replyHeading").text_content() or "").strip(),
                                    "Talk back (Callee reply)",
                                )
                                self.assertEqual(
                                    (await page.locator("#recReplyBtn").text_content() or "").strip(),
                                    "Record Reply",
                                )
                                self.assertEqual(
                                    (await page.locator("#sendReplyBtn").text_content() or "").strip(),
                                    "Send Reply",
                                )
                                self.assertEqual(
                                    (await page.locator("#deleteMsgBtn").text_content() or "").strip(),
                                    "Delete",
                                )

                                # Bad id with ?for=callee&lang=kn-IN shows localized not-found error before load
                                await page.goto(
                                    f"{base}/autotalk/does_not_exist_m171?for=callee&lang=kn-IN",
                                    wait_until="domcontentloaded",
                                )
                                await page.locator("#errBox").wait_for(state="visible", timeout=5000)
                                self.assertEqual(
                                    await page.evaluate("() => document.documentElement.lang"),
                                    "kn",
                                )
                                err_txt = (await page.locator("#errBox").text_content() or "").strip()
                                self.assertEqual(err_txt, kn["atNotFound"])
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
