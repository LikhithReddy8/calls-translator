"""Regression test for M297 #3: an error during handle_participant setup must free the seat (zero API)."""

from __future__ import annotations

import asyncio
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

APP_DIR = Path(__file__).resolve().parent.parent
if str(APP_DIR) not in sys.path:
    sys.path.insert(0, str(APP_DIR))

from calls_translator import config  # noqa: E402
from calls_translator.room import CallRoom  # noqa: E402


def _make_settings(td: str) -> config.Settings:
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
        max_daily_calls=20,
        max_calls_per_ip_day=20,
        demo_disabled=False,
        usage_path=Path(td) / "usage.jsonl",
        cache_dir=Path(td) / "caches",
    )


class _WS:
    closed = False

    def __init__(self, *, cancel_on_ready: bool = False) -> None:
        self.cancel_on_ready = cancel_on_ready
        self.sent: list[dict] = []

    async def send_json(self, p: dict) -> None:
        if self.cancel_on_ready and p.get("type") == "ready":
            raise asyncio.CancelledError("setup aborted on ready")
        self.sent.append(p)

    async def send_bytes(self, _b: bytes) -> None:
        return None

    async def close(self, **_kw) -> None:
        self.closed = True

    def __aiter__(self):
        return self

    async def __anext__(self):
        raise StopAsyncIteration


class TestM301SetupErrorFreesSeat(unittest.TestCase):
    def test_cancelled_ready_send_frees_seat_and_schedules_grace(self) -> None:
        async def run() -> None:
            with tempfile.TemporaryDirectory() as td:
                room = CallRoom("r_m301_cancel", "en-IN", "kn-IN", _make_settings(td), MagicMock())
                ws = _WS(cancel_on_ready=True)
                with self.assertRaises(asyncio.CancelledError):
                    await room.handle_participant("caller", ws)  # type: ignore[arg-type]
                self.assertNotIn("caller", room.sockets)
                self.assertIsNotNone(room._empty_close_task)
                await room.close()

        asyncio.run(run())

    def test_setup_exception_frees_seat_only_for_that_ws(self) -> None:
        async def run() -> None:
            with tempfile.TemporaryDirectory() as td:
                room = CallRoom("r_m301_err", "en-IN", "kn-IN", _make_settings(td), MagicMock())
                ws = _WS()
                orig_send = room.send_json

                async def boom_on_ready(role: str, payload: dict) -> None:
                    if payload.get("type") == "ready":
                        raise RuntimeError("boom on ready")
                    await orig_send(role, payload)

                with patch.object(room, "send_json", side_effect=boom_on_ready):
                    with self.assertRaisesRegex(RuntimeError, "boom on ready"):
                        await room.handle_participant("caller", ws)  # type: ignore[arg-type]
                self.assertNotIn("caller", room.sockets)
                self.assertIsNotNone(room._empty_close_task)
                await room.close()

        asyncio.run(run())


if __name__ == "__main__":
    unittest.main()
