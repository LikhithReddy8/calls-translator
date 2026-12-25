"""M107 (zero API): Every POST/DELETE /api/* route handles empty/malformed bodies without 5xx."""

from __future__ import annotations

import asyncio
from pathlib import Path
import re
import sys
import tempfile
import unittest
from unittest.mock import AsyncMock, patch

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
        max_daily_calls=50,
        max_calls_per_ip_day=50,
        demo_disabled=False,
        usage_path=Path(td) / "usage.jsonl",
        cache_dir=Path(td) / "caches",
    )


def _api_mutating_routes(app) -> list[tuple[str, str]]:
    found: set[tuple[str, str]] = set()
    for route in app.router.routes():
        if route.method not in ("POST", "DELETE"):
            continue
        info = route.resource.get_info()
        pattern = info.get("path") or info.get("formatter") or ""
        if not pattern.startswith("/api/"):
            continue
        concrete = re.sub(r"\{[^}]+\}", "missing-id", pattern)
        found.add((route.method, concrete))
    return sorted(found)


class TestApiBadBodies(unittest.TestCase):
    def test_post_delete_api_empty_and_malformed_bodies_never_5xx(self):
        async def run():
            with tempfile.TemporaryDirectory() as td:
                cfg = _cfg(td)
                app = server.create_app(cfg)
                routes = _api_mutating_routes(app)
                self.assertIn(("POST", "/api/rooms"), routes)
                self.assertIn(("POST", "/api/autotalk"), routes)
                self.assertIn(("DELETE", "/api/autotalk/missing-id"), routes)
                self.assertIn(("POST", "/api/memories"), routes)
                self.assertIn(("DELETE", "/api/memories/missing-id"), routes)

                payloads = [
                    ("empty", b""),
                    ("bad_json", b"{not-json"),
                    ("json_list", b"[]"),
                ]
                failures: list[str] = []

                with patch(
                    "calls_translator.server.run_scripted_demo",
                    AsyncMock(return_value={"ok": True}),  # the demo button sends no body; never call Sarvam here
                ):
                    async with TestClient(TestServer(app)) as client:
                        for method, path in routes:
                            for label, body in payloads:
                                req_fn = client.post if method == "POST" else client.delete
                                resp = await req_fn(
                                    path,
                                    data=body,
                                    headers={"Content-Type": "application/json"},
                                )
                                txt = await resp.text()
                                if resp.status >= 500 or "Traceback" in txt:
                                    failures.append(
                                        f"{method} {path} [{label}] -> {resp.status}: {txt[:200]!r}"
                                    )
                                elif path == "/api/demo/run":
                                    # By design the demo button ignores the body; a stubbed run must succeed.
                                    if resp.status != 200:
                                        failures.append(f"{method} {path} [{label}] -> {resp.status}")
                                elif path == "/api/rooms" and label in ("empty", "bad_json"):
                                    # By design an empty/unparseable body creates a room with default languages.
                                    if resp.status != 201:
                                        failures.append(f"{method} {path} [{label}] -> {resp.status}")
                                elif not (400 <= resp.status < 500):
                                    failures.append(
                                        f"{method} {path} [{label}] -> expected 4xx, got {resp.status}: {txt[:120]!r}"
                                    )

                self.assertEqual(failures, [], "\n".join(failures))

        asyncio.run(run())


if __name__ == "__main__":
    unittest.main()
