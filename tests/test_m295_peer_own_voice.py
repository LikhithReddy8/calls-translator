"""M295 (zero API): Python test that room ready payload includes peer_own_voice."""

from __future__ import annotations

import asyncio
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import AsyncMock, MagicMock, patch

from aiohttp import WSMsgType

APP_DIR = Path(__file__).resolve().parent.parent
if str(APP_DIR) not in sys.path:
    sys.path.insert(0, str(APP_DIR))

from calls_translator.room import CallRoom  # noqa: E402
from test_m287_room_risky_paths import _FakeWS, _cfg, _fake_tts_factory  # noqa: E402


class TestM295PeerOwnVoice(unittest.TestCase):
    def test_ready_payload_includes_peer_own_voice_when_peer_consented(self) -> None:
        async def run() -> None:
            with tempfile.TemporaryDirectory() as td:
                cfg = _cfg(td)
                room = CallRoom("r_m295", "en-IN", "kn-IN", cfg, MagicMock(), clone_voice=True)
                fake_tts = _fake_tts_factory()

                class _FakeSTT:
                    def __init__(self, *_a, **_kw):
                        pass
                    async def connect(self):
                        return None
                    async def send_audio(self, _d: bytes):
                        return None
                    async def finish(self):
                        return None
                    async def close(self, note: str = ""):
                        return None
                    def flush_usage(self, note=""):
                        return None
                    async def events(self):
                        if False:
                            yield {}

                with patch("calls_translator.room.PersistentSTTStream", _FakeSTT), \
                     patch("calls_translator.room.PersistentTTSStream", return_value=fake_tts):
                    # 1. Before caller consents -> callee ready has peer_own_voice=False
                    ws_b1 = _FakeWS([])  # connection drops (no hangup), so the seat can rejoin
                    await room.handle_participant("callee", ws_b1)
                    ready1 = next(m for m in ws_b1.sent_json if m.get("type") == "ready")
                    self.assertFalse(ready1["peer_own_voice"])

                    # 2. After caller consents -> callee ready has peer_own_voice=True
                    room.voice_consent.add("caller")
                    ws_b2 = _FakeWS([])  # connection drops (no hangup), so the seat can rejoin
                    await room.handle_participant("callee", ws_b2)
                    ready2 = next(m for m in ws_b2.sent_json if m.get("type") == "ready")
                    self.assertTrue(ready2["peer_own_voice"])

                await room.close()

        asyncio.run(run())


if __name__ == "__main__":
    unittest.main()
