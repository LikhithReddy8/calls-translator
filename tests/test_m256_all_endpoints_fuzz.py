"""M256 (zero API): Fuzz every POST/DELETE route in server.py with junk bodies and unknown IDs."""

from __future__ import annotations

import asyncio
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import AsyncMock, MagicMock, patch

from aiohttp.test_utils import TestClient, TestServer

APP_DIR = Path(__file__).resolve().parent.parent
if str(APP_DIR) not in sys.path:
    sys.path.insert(0, str(APP_DIR))

from calls_translator import config, server  # noqa: E402


def _cfg(td: str) -> config.Settings:
    return config.Settings(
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
        max_daily_calls=50,
        max_calls_per_ip_day=50,
        api_ip_rpm=500,
        demo_disabled=False,
        usage_path=Path(td) / "usage.jsonl",
        cache_dir=Path(td) / "caches",
    )


class TestM256AllEndpointsFuzz(unittest.TestCase):
    def test_all_mutating_routes_never_return_500_or_stack_traces(self) -> None:
        async def run() -> None:
            with tempfile.TemporaryDirectory() as td, \
                 patch("calls_translator.server.TranslateClient") as mock_tr, \
                 patch("calls_translator.server.StreamingLLMTranslator") as mock_llm, \
                 patch("calls_translator.server.TransliterateClient") as mock_tl, \
                 patch("calls_translator.server.run_scripted_demo", new=AsyncMock(return_value={"ok": True})), \
                 patch("calls_translator.room.PersistentSTTStream") as mock_stt, \
                 patch("calls_translator.room.PersistentTTSStream") as mock_tts, \
                 patch("calls_translator.autotalk.PersistentSTTStream"), \
                 patch("calls_translator.autotalk.PersistentTTSStream"):
                mock_tr.return_value = MagicMock(translate=AsyncMock(return_value=("ok", 1.0, [])), close=AsyncMock())
                mock_llm.return_value = MagicMock(translate=AsyncMock(return_value=("ok", 1.0, [])), warm_route=AsyncMock(), close=AsyncMock())
                mock_tl.return_value = MagicMock(transliterate_to_roman=AsyncMock(return_value="ok"), close=AsyncMock())
                mock_stt.return_value = MagicMock(connect=AsyncMock(), send_audio=AsyncMock(), finish=AsyncMock(), flush_usage=MagicMock(), close=AsyncMock())
                mock_tts.return_value = MagicMock(connect=AsyncMock(), stream_text=AsyncMock(return_value=(0, 0.0)), close=AsyncMock())

                app = server.create_app(_cfg(td))
                async with TestClient(TestServer(app)) as client:
                    # Create one valid room so {room} endpoints can be fuzzed on a live room as well as unknown rooms
                    r = await client.post("/api/rooms", json={"lang_a": "en-IN", "lang_b": "kn-IN"})
                    self.assertEqual(r.status, 201)
                    rid = (await r.json())["room_id"]

                    routes = [
                        ("POST", "/api/rooms"),
                        ("POST", f"/api/rooms/{rid}/decline"),
                        ("POST", "/api/rooms/unknown-room-id/decline"),
                        ("POST", f"/api/rooms/{rid}/memory"),
                        ("POST", "/api/rooms/unknown-room-id/memory"),
                        ("POST", "/api/autotalk"),
                        ("DELETE", "/api/autotalk/unknown-msg-id"),
                        ("POST", "/api/autotalk/unknown-msg-id/reply"),
                        ("POST", "/api/memories"),
                        ("DELETE", "/api/memories/unknown-mem-id"),
                        ("POST", "/api/reminders/unknown-rem-id/toggle"),
                        ("POST", "/api/demo/run"),
                        ("POST", "/twilio/twiml"),
                    ]

                    huge = "x" * (100 * 1024)
                    payloads: list[tuple[str, bytes | object]] = [
                        ("raw_non_json", b"not json!!!"),
                        ("list", [1, 2, 3]),
                        ("string", "just a string"),
                        ("empty_obj", {}),
                        (
                            "wrong_types",
                            {
                                "lang_a": 123,
                                "lang_b": ["kn-IN"],
                                "mode": 999,
                                "text": 456,
                                "audio_b64": 789,
                                "title": 111,
                                "summary": ["bad"],
                                "reminders": "not-a-list",
                                "done": "yes",
                                "caller_voice": 42,
                                "callee_voice": {},
                            },
                        ),
                        (
                            "huge_strings",
                            {
                                "lang_a": huge,
                                "lang_b": huge,
                                "text": huge,
                                "audio_b64": huge,
                                "title": huge,
                                "summary": huge,
                            },
                        ),
                    ]

                    failures: list[str] = []
                    for method, path in routes:
                        for label, payload in payloads:
                            if isinstance(payload, bytes):
                                resp = await client.request(
                                    method,
                                    path,
                                    data=payload,
                                    headers={"Content-Type": "application/json"},
                                )
                            else:
                                resp = await client.request(method, path, json=payload)
                            body_text = await resp.text()
                            if resp.status >= 500:
                                failures.append(f"{method} {path} [{label}] -> {resp.status}: {body_text[:200]}")
                            for leak in ("Traceback", "/Users/", ".py"):
                                if leak in body_text:
                                    failures.append(f"{method} {path} [{label}] leaked {leak!r}: {body_text[:200]}")

                    self.assertEqual(failures, [], "\n".join(failures))
                    # Server still healthy afterwards
                    st = await client.get("/api/status")
                    self.assertEqual(st.status, 200)

        asyncio.run(run())


if __name__ == "__main__":
    unittest.main()
