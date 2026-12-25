"""Tests for Roman-script caption transliteration (M40): client, room follow-up, CSP & 48px UI."""

from __future__ import annotations

from pathlib import Path
import re
import sys
import tempfile
import unittest
from unittest.mock import AsyncMock, MagicMock

APP_DIR = Path(__file__).resolve().parent.parent
if str(APP_DIR) not in sys.path:
    sys.path.insert(0, str(APP_DIR))

from calls_translator import config, room, transliterate  # noqa: E402


class TestTransliterateClient(unittest.IsolatedAsyncioTestCase):
    async def test_skips_english_and_ascii_without_http_call(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            cfg = config.Settings(
                **{
                    **config.Settings.from_env().__dict__,
                    "sarvam_api_key": "test-key",
                    "usage_path": Path(td) / "usage.jsonl",
                }
            )
            client = transliterate.TransliterateClient(cfg)
            client._http.post = AsyncMock()
            try:
                self.assertEqual(await client.transliterate_to_roman("Hello grandma", "en-IN"), "")
                self.assertEqual(await client.transliterate_to_roman("Dolo 650", "kn-IN"), "")
                self.assertEqual(await client.transliterate_to_roman("", "hi-IN"), "")
                client._http.post.assert_not_awaited()
            finally:
                await client.close()

    async def test_caches_per_lang_and_text_and_handles_failure(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            cfg = config.Settings(
                **{
                    **config.Settings.from_env().__dict__,
                    "sarvam_api_key": "test-key",
                    "usage_path": Path(td) / "usage.jsonl",
                }
            )
            client = transliterate.TransliterateClient(cfg)
            ok_resp = MagicMock()
            ok_resp.status_code = 200
            ok_resp.json.return_value = {"transliterated_text": "Namaste maa"}
            client._http.post = AsyncMock(return_value=ok_resp)
            try:
                r1 = await client.transliterate_to_roman("नमस्ते माँ", "hi-IN")
                r2 = await client.transliterate_to_roman("नमस्ते माँ", "hi-IN")
                self.assertEqual(r1, "Namaste maa")
                self.assertEqual(r2, "Namaste maa")
                self.assertEqual(client._http.post.await_count, 1)

                # HTTP error returns "" cleanly without raising
                err_resp = MagicMock()
                err_resp.status_code = 500
                client._http.post = AsyncMock(return_value=err_resp)
                self.assertEqual(await client.transliterate_to_roman("வணக்கம்", "ta-IN"), "")

                # Network exception returns "" cleanly
                client._http.post = AsyncMock(side_effect=RuntimeError("timeout"))
                self.assertEqual(await client.transliterate_to_roman("ಹೌದು", "kn-IN"), "")
            finally:
                await client.close()

    async def test_room_roman_followup_respects_toggle_and_english_skip(self) -> None:
        fake_tr = MagicMock()
        fake_tr.transliterate_to_roman = AsyncMock(return_value="Ajji, oota aayta?")
        cfg = config.Settings(**{**config.Settings.from_env().__dict__, "sarvam_api_key": ""})
        call = room.CallRoom("rm1", "en-IN", "kn-IN", cfg, MagicMock(), transliterator=fake_tr)
        sent = []

        async def _capture(role, payload):
            sent.append((role, payload))

        call.send_json = _capture  # type: ignore[method-assign]

        # OFF by default -> does not call API or emit event
        await call._send_roman_followup("callee", "c1", "ಅಜ್ಜಿ, ಊಟ ಆಯ್ತಾ?", "kn-IN")
        fake_tr.transliterate_to_roman.assert_not_awaited()
        self.assertEqual(sent, [])

        # ON -> emits caption_roman with matching caption_id
        call.roman_enabled.add("callee")
        await call._send_roman_followup("callee", "c1", "ಅಜ್ಜಿ, ಊಟ ಆಯ್ತಾ?", "kn-IN")
        self.assertEqual(sent, [("callee", {"type": "caption_roman", "caption_id": "c1", "roman": "Ajji, oota aayta?"})])


class TestRomanToggleUI(unittest.TestCase):
    def test_call_html_css_and_app_js_are_csp_safe_and_48px(self) -> None:
        call_html = (APP_DIR / "web" / "call.html").read_text(encoding="utf-8")
        style_css = (APP_DIR / "web" / "style.css").read_text(encoding="utf-8")
        app_js = (APP_DIR / "web" / "app.js").read_text(encoding="utf-8")

        self.assertIn("Show in English letters", call_html)
        self.assertIn('id="romanToggle"', call_html)
        self.assertIsNone(re.search(r"\bon[a-z]+\s*=", call_html, flags=re.IGNORECASE))
        self.assertIn(".roman-toggle", style_css)
        self.assertIn("min-height: 48px", style_css)
        self.assertIn("ct_roman_captions", app_js)
        self.assertIn("localStorage", app_js)
        self.assertIn("caption_roman", app_js)
        # Uses textContent (never innerHTML) for Roman transliteration
        self.assertIn("pr.textContent = romanText", app_js)
        self.assertNotIn("innerHTML", app_js)


if __name__ == "__main__":
    unittest.main()
