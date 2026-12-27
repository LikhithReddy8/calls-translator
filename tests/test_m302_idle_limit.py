"""Regression test for M297 #2: idle WebSocket with zero frames must still hit max_call_seconds (zero API)."""

from __future__ import annotations

import asyncio
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import MagicMock

APP_DIR = Path(__file__).resolve().parent.parent
if str(APP_DIR) not in sys.path:
    sys.path.insert(0, str(APP_DIR))

from calls_translator import config  # noqa: E402
from calls_translator.room import CallRoom  # noqa: E402


def _make_settings(td: str, max_call_seconds: float) -> config.Settings:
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
        max_call_seconds=max_call_seconds,  # type: ignore[arg-type]
        max_daily_calls=20,
        max_calls_per_ip_day=20,
        demo_disabled=False,
        usage_path=Path(td) / "usage.jsonl",
        cache_dir=Path(td) / "caches",
    )


class _IdleWS:
    """Fake WebSocket that sends zero frames and unblocks only when server closes it."""

    def __init__(self) -> None:
        self.closed = False
        self.close_code = None
        self.sent: list[dict] = []
        self._closed_ev = asyncio.Event()

    async def send_json(self, p: dict) -> None:
        self.sent.append(p)

    async def send_bytes(self, _b: bytes) -> None:
        return None

    async def close(self, *, code: int = 1000, **_kw) -> None:
        self.closed = True
        self.close_code = code
        self._closed_ev.set()

    def __aiter__(self):
        return self

    async def __anext__(self):
        await self._closed_ev.wait()
        raise StopAsyncIteration


class TestM302IdleLimit(unittest.TestCase):
    def test_idle_socket_with_no_frames_hits_max_call_seconds(self) -> None:
        async def run() -> None:
            with tempfile.TemporaryDirectory() as td:
                room = CallRoom("r_m302_idle", "en-IN", "kn-IN", _make_settings(td, 0.3), MagicMock())
                ws = _IdleWS()
                await asyncio.wait_for(room.handle_participant("caller", ws), timeout=3.5)  # type: ignore[arg-type]
                self.assertNotIn("caller", room.sockets)
                self.assertTrue(ws.closed)
                self.assertEqual(ws.close_code, 1000)
                self.assertTrue(any(m.get("type") == "limit_reached" for m in ws.sent))
                await room.close()

        asyncio.run(run())


if __name__ == "__main__":
    unittest.main()
