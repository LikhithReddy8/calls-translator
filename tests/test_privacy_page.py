"""Tests for the plain /privacy page, security headers, CSP hygiene, and footer links (M37)."""

from __future__ import annotations

import re
from pathlib import Path
import sys
import unittest

from aiohttp.test_utils import TestClient, TestServer

APP_DIR = Path(__file__).resolve().parent.parent
if str(APP_DIR) not in sys.path:
    sys.path.insert(0, str(APP_DIR))

from calls_translator import config, server  # noqa: E402


class TestPrivacyPage(unittest.IsolatedAsyncioTestCase):
    async def test_privacy_returns_200_with_security_headers_and_csp_safe_html(self) -> None:
        cfg = config.Settings(
            **{
                **config.Settings.from_env().__dict__,
                "sarvam_api_key": "",
            }
        )
        app = server.create_app(cfg)
        async with TestClient(TestServer(app)) as client:
            resp = await client.get("/privacy")
            self.assertEqual(resp.status, 200)
            self.assertIn("text/html", resp.headers.get("Content-Type", ""))
            # Security headers set by security_headers_middleware
            self.assertIn("Content-Security-Policy", resp.headers)
            self.assertEqual(resp.headers.get("X-Frame-Options"), "DENY")
            self.assertEqual(resp.headers.get("X-Content-Type-Options"), "nosniff")
            self.assertEqual(resp.headers.get("Referrer-Policy"), "no-referrer")
            self.assertIn("Cross-Origin-Opener-Policy", resp.headers)

            body = await resp.text()
            # No inline event handlers or external assets
            self.assertIsNone(re.search(r"\bon[a-z]+\s*=", body, flags=re.IGNORECASE))
            # Only empty same-origin /static/*.js script tags allowed (no inline JS)
            for tag, inner in re.findall(r"(<script\b[^>]*>)(.*?)</script>", body, flags=re.IGNORECASE | re.DOTALL):
                self.assertRegex(tag, r'\bsrc="/static/[A-Za-z0-9_.-]+\.js"')
                self.assertEqual(inner.strip(), "")
            self.assertNotIn("http://", body.lower())
            self.assertNotIn("https://", body.lower())
            # Key factual disclosures match current code
            self.assertIn("ct_owner", body)
            self.assertIn("ct_access", body)
            self.assertIn("never written to disk", body)
            self.assertIn("DELETE /api/memories/{id}", body)
            self.assertIn("DELETE /api/autotalk/{id}", body)

            # Footer links exist on index.html and call.html (and outside #audioRouteHint, which i18n overwrites)
            for page_url in ("/", "/call/testroom?role=caller"):
                r = await client.get(page_url)
                self.assertEqual(r.status, 200)
                html_txt = await r.text()
                self.assertIn('href="/privacy"', html_txt)
                if "/call/" in page_url:
                    hint_m = re.search(r'id="audioRouteHint"[^>]*>([\s\S]*?)</p>', html_txt)
                    self.assertIsNotNone(hint_m)
                    self.assertNotIn("/privacy", hint_m.group(1))


if __name__ == "__main__":
    unittest.main()
