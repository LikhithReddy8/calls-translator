"""A reload / second device for the same seat must not inherit the old page's mute or toggles (zero API).

Bug found in the M296 audit: after Mute then a page reload, the new page showed "unmuted" (and only
re-sends mute when it is ON), but the server kept dropping every frame -> a silent call.
"""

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
from calls_translator.pipeline import JudgeLimiter  # noqa: E402
from calls_translator.room import CallRoom, RoomManager  # noqa: E402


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


class _FakeSTT:
    def __init__(self, *_a, **_kw):
        self._ws = object()
    async def connect(self): return None
    async def send_audio(self, _pcm): return None
    async def finish(self): return None
    def flush_usage(self, **_kw): return None
    async def close(self, **_kw): return None
    async def events(self):
        await asyncio.sleep(0.05)
        if False:
            yield {}


class _NewPageWS:
    """A freshly loaded page: connects, sends nothing (it's unmuted, toggles off), hangs up."""
    closed = False
    def __init__(self): self.sent = []
    async def send_json(self, p): self.sent.append(p)
    async def send_bytes(self, _b): return None
    async def close(self, **_kw): self.closed = True
    def __aiter__(self): return self
    async def __anext__(self): raise StopAsyncIteration


class TestSeatSettingsResetOnReconnect(unittest.TestCase):
    def test_new_page_for_a_seat_starts_unmuted_with_toggles_off(self) -> None:
        async def run() -> None:
            with tempfile.TemporaryDirectory() as td, patch("calls_translator.room.PersistentSTTStream", _FakeSTT):
                room = CallRoom("r_seat", "en-IN", "kn-IN", _make_settings(td), MagicMock())
                room.sockets["callee"] = _NewPageWS()  # the other person stays on the call
                # The old caller page had muted, turned on English letters and slow voice, and left buffered audio.
                room.echo_gates["caller"].muted = True
                room.roman_enabled.add("caller")
                room.slow_voice.add("caller")
                room.preroll_buffers["caller"]._frames.append((b"\x00\x01" * 160, True))

                await room.handle_participant("caller", _NewPageWS())  # type: ignore[arg-type]

                self.assertFalse(room.echo_gates["caller"].muted)
                self.assertNotIn("caller", room.roman_enabled)
                self.assertNotIn("caller", room.slow_voice)
                self.assertFalse(room.preroll_buffers["caller"].has_speech())
                # The other seat is untouched.
                self.assertIn("callee", room.sockets)
                await room.close()

        asyncio.run(run())

    def test_ended_room_refuses_a_reopened_link_with_4404(self) -> None:
        async def run() -> None:
            with tempfile.TemporaryDirectory() as td, patch("calls_translator.room.PersistentSTTStream", _FakeSTT):
                room = CallRoom("r_ended", "en-IN", "kn-IN", _make_settings(td), MagicMock())
                await room.close()  # both people left; the room lingers before it is pruned
                self.assertTrue(room.ended)

                closes: list = []

                class _ReopenWS(_NewPageWS):
                    async def close(self, **kw):
                        closes.append(kw.get("code"))
                        self.closed = True

                ws = _ReopenWS()
                await room.handle_participant("caller", ws)  # type: ignore[arg-type]
                self.assertEqual(closes, [4404])
                self.assertNotIn("caller", room.sockets)
                self.assertFalse(any(m.get("type") == "ready" for m in ws.sent))
                self.assertEqual(room.tts_streams, {})

        asyncio.run(run())

    def test_a_dropped_socket_gets_a_grace_period_then_the_room_closes(self) -> None:
        async def run() -> None:
            with tempfile.TemporaryDirectory() as td, patch("calls_translator.room.PersistentSTTStream", _FakeSTT):
                room = CallRoom("r_grace", "en-IN", "kn-IN", _make_settings(td), MagicMock())
                room.RECONNECT_GRACE_S = 0.2
                # Caller alone, waiting for the elder; their socket drops (phone locked) - no hangup.
                await room.handle_participant("caller", _NewPageWS())  # type: ignore[arg-type]
                self.assertFalse(room.ended)  # not killed by the blip
                # Reconnect inside the grace period: still the same live room.
                await asyncio.sleep(0.05)
                back = _NewPageWS()
                await room.handle_participant("caller", back)  # type: ignore[arg-type]
                self.assertTrue(any(m.get("type") == "ready" for m in back.sent))
                # Nobody comes back this time: the room closes after the grace period.
                await asyncio.sleep(0.35)
                self.assertFalse(room.sockets)
                self.assertTrue(room.ended)

        asyncio.run(run())

    def test_after_one_side_taps_end_the_other_side_closing_the_tab_ends_the_room_at_once(self) -> None:
        from aiohttp import WSMsgType

        class _HangupWS(_NewPageWS):
            def __init__(self):
                super().__init__()
                self._msgs = [MagicMock(type=WSMsgType.TEXT, data='{"type": "hangup"}')]
            async def __anext__(self):
                if self._msgs:
                    return self._msgs.pop(0)
                raise StopAsyncIteration

        async def run() -> None:
            with tempfile.TemporaryDirectory() as td, patch("calls_translator.room.PersistentSTTStream", _FakeSTT):
                room = CallRoom("r_end", "en-IN", "kn-IN", _make_settings(td), MagicMock())
                room.sockets["callee"] = _NewPageWS()  # elder still on the line
                await room.handle_participant("caller", _HangupWS())  # type: ignore[arg-type]
                self.assertFalse(room.ended)  # the elder is still there
                # The elder just closes the tab (no hangup): the call is already over, so no 60 s grace.
                await room.handle_participant("callee", _NewPageWS())  # type: ignore[arg-type]
                self.assertTrue(room.ended)

        asyncio.run(run())

    def test_links_nobody_opened_are_pruned_after_an_hour(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            mgr = RoomManager(_make_settings(td), None, JudgeLimiter())  # type: ignore[arg-type]
            old = mgr.create_room("en-IN", "kn-IN")
            fresh = mgr.create_room("en-IN", "kn-IN")
            now = old.created_at + RoomManager.UNJOINED_ROOM_TTL_S + 1
            fresh.created_at = now - 60
            self.assertEqual(mgr.prune_ended_rooms(now=now), 1)
            self.assertNotIn(old.room_id, mgr.rooms)
            self.assertIn(fresh.room_id, mgr.rooms)


if __name__ == "__main__":
    unittest.main()
