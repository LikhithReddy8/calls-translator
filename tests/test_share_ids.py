"""Every share-link id (call rooms, memories, auto-talk) must carry 96 bits of randomness."""
import base64
from pathlib import Path
import sys
import tempfile
import unittest

APP_DIR = Path(__file__).resolve().parent.parent
if str(APP_DIR) not in sys.path:
    sys.path.insert(0, str(APP_DIR))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from calls_translator import server  # noqa: E402
from test_judge_limits import _make_cfg  # noqa: E402


class TestShareIds(unittest.TestCase):
    def test_room_ids_are_96_bit_and_unique(self):
        with tempfile.TemporaryDirectory() as td:
            app = server.create_app(_make_cfg(td))
            mgr = app[server.MANAGER_KEY]
            ids = set()
            for _ in range(4):
                room = mgr.create_room("en-IN", "kn-IN")
                raw = base64.urlsafe_b64decode(room.room_id + "=" * (-len(room.room_id) % 4))
                self.assertEqual(len(raw) * 8, 96)
                ids.add(room.room_id)
                room.ended = True
            self.assertEqual(len(ids), 4)


if __name__ == "__main__":
    unittest.main()
