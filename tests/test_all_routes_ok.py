"""M106 (zero API): Every registered static GET route returns < 500 with and without gzip."""

from __future__ import annotations

import asyncio
from pathlib import Path
import sys
import tempfile
import unittest

from aiohttp.test_utils import TestClient, TestServer

APP_DIR = Path(__file__).resolve().parent.parent
if str(APP_DIR) not in sys.path:
    sys.path.insert(0, str(APP_DIR))

from calls_translator import config, server  # noqa: E402


def _cfg(td: str) -> config.Settings:
    return config.Settings(
        sarvam_api_key="test-key",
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
        max_calls_per_ip_day=10,
        demo_disabled=False,
        usage_path=Path(td) / "usage.jsonl",
        cache_dir=Path(td) / "caches",
    )


def _static_get_paths(app) -> list[str]:
    paths: set[str] = set()
    for route in app.router.routes():
        if route.method != "GET":
            continue
        info = route.resource.get_info()
        path = info.get("path")
        if not path or "{" in path:
            continue
        if path.startswith("/ws/") or path.startswith("/twilio/ws/"):
            continue
        paths.add(path)
    return sorted(paths)


class TestAllRoutesOk(unittest.TestCase):
    def test_all_registered_get_routes_no_5xx_with_and_without_gzip(self):
        async def run():
            with tempfile.TemporaryDirectory() as td:
                cfg = _cfg(td)
                app = server.create_app(cfg)
                paths = _static_get_paths(app)
                self.assertIn("/", paths)
                self.assertIn("/sw.js", paths)
                self.assertIn("/manifest.json", paths)

                async with TestClient(TestServer(app)) as client:
                    for path in paths:
                        for enc in ("gzip", "identity"):
                            resp = await client.get(
                                path, headers={"Accept-Encoding": enc}
                            )
                            body = await resp.read()
                            self.assertLess(
                                resp.status,
                                500,
                                f"{path} (Accept-Encoding: {enc}) returned {resp.status}: {body[:200]!r}",
                            )

        asyncio.run(run())

    def test_web_static_assets_no_5xx_with_and_without_gzip(self):
        async def run():
            with tempfile.TemporaryDirectory() as td:
                cfg = _cfg(td)
                app = server.create_app(cfg)
                web_dir = APP_DIR / "web"
                assets = sorted(
                    f"/static/{p.name}"
                    for p in web_dir.iterdir()
                    if p.is_file() and p.suffix in (".js", ".css")
                )
                self.assertTrue(assets, "expected JS/CSS assets under app/web")

                async with TestClient(TestServer(app)) as client:
                    for path in assets:
                        for enc in ("gzip", "identity"):
                            resp = await client.get(
                                path, headers={"Accept-Encoding": enc}
                            )
                            await resp.read()
                            self.assertEqual(
                                resp.status,
                                200,
                                f"{path} (Accept-Encoding: {enc}) returned {resp.status}",
                            )

        asyncio.run(run())


if __name__ == "__main__":
    unittest.main()
