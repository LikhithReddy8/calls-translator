"""M47: Zero-API soak test (simulated 10-min 200-turn call + 20 back-to-back calls).

Stubs STT/LLM/TTS/Transliterate cleanly so 0 Sarvam API calls are made, tracks:
  - asyncio task count
  - active/stored room count
  - process RSS memory (MB)
  - open TTS streams
  - voice_samples / voice_refs sizes
  - spec_inflight size

Outputs:
  - app/evals/M47_SOAK.md

Usage (from workspace root):
    python3 app/scripts/soak_m47.py
"""

from __future__ import annotations

import asyncio
import gc
import json
import os
from pathlib import Path
import struct
import subprocess
import sys
import tempfile
import time
from typing import Any, Dict
from unittest.mock import patch

from aiohttp.test_utils import TestClient, TestServer

APP_DIR = Path(__file__).resolve().parent.parent
if str(APP_DIR) not in sys.path:
    sys.path.insert(0, str(APP_DIR))

from calls_translator import config, server  # noqa: E402

OUT_MD = APP_DIR / "evals" / "M47_SOAK.md"


def get_rss_mb() -> float:
    out = subprocess.check_output(["ps", "-o", "rss=", "-p", str(os.getpid())], text=True).strip()
    return round(int(out) / 1024.0, 2)


class FakeSTT:
    """Emits a partial + final every turn_interval_s while audio frames arrive."""

    turn_interval_s = 0.015  # compresses 3 s turn into 15 ms so 200 turns (~10 min) finish quickly

    def __init__(self, *a, **k) -> None:
        self._q: asyncio.Queue = asyncio.Queue()
        self._closed = False
        self._n = 0

    async def connect(self) -> None:
        return None

    async def send_audio(self, pcm: bytes) -> None:
        if not self._closed:
            self._n += 1
            if self._n % 2 == 1:
                await self._q.put({"event": "transcript.partial", "text": f"Did you take Dolo {self._n}"})
                await asyncio.sleep(self.turn_interval_s)
                await self._q.put({"event": "transcript.final", "text": f"Did you take Dolo {self._n}?"})

    async def finish(self) -> None:
        if not self._closed:
            await self._q.put({"event": "session.end"})

    def flush_usage(self, note: str = "") -> None:
        return None

    async def close(self, note: str = "") -> None:
        self._closed = True
        await self._q.put(None)

    async def events(self):
        while True:
            item = await self._q.get()
            if item is None:
                return
            yield item


class FakeTTS:
    open_instances = 0

    def __init__(self, *a, **k) -> None:
        self._open = False

    async def connect(self) -> None:
        if not self._open:
            self._open = True
            FakeTTS.open_instances += 1

    async def stream_text(self, text: str, on_chunk, *, clause_streaming: bool = False, note: str = ""):
        pcm = b"\x01\x00" * 320
        await on_chunk(pcm, 12.0)
        return len(pcm), 12.0

    async def close(self) -> None:
        if self._open:
            self._open = False
            FakeTTS.open_instances -= 1


class FakeLLM:
    def __init__(self, *a, **k) -> None:
        self.protect_terms = False

    async def warm(self) -> None:
        return None

    async def warm_route(self, src: str, tgt: str) -> None:
        return None

    async def close(self) -> None:
        return None

    async def translate(self, text: str, src: str, tgt: str, **kw):
        return f"[kn] {text}", 5.0, []

    async def stream_clauses(self, text: str, src: str, tgt: str, *, on_clause, **kw):
        out = f"[kn] {text}"
        await on_clause(out, 5.0)
        return out, 5.0, 6.0, []


class FakeTransliterate:
    def __init__(self, *a, **k) -> None:
        pass

    async def close(self) -> None:
        return None

    async def transliterate_to_roman(self, text: str, src_lang: str, *, note: str = "") -> str:
        return "romanized"


def snapshot_metrics(app) -> Dict[str, Any]:
    mgr = app[server.MANAGER_KEY]
    rooms = list(mgr.rooms.values())
    return {
        "tasks": len(asyncio.all_tasks()),
        "active_rooms": mgr.active_count(),
        "stored_rooms": len(mgr.rooms),
        "open_tts_streams": sum(len(r.tts_streams) for r in rooms) + FakeTTS.open_instances,
        "voice_samples_bytes": sum(sum(len(v) for v in r.voice_samples.values()) for r in rooms),
        "voice_refs_count": sum(len(r.voice_refs) for r in rooms),
        "spec_inflight": sum(len(r.spec_inflight) for r in rooms),
        "rss_mb": get_rss_mb(),
    }


async def run_soak(*, long_turns: int = 200, short_calls: int = 20, write_md: bool = True) -> Dict[str, Any]:
    FakeTTS.open_instances = 0
    voiced_frame = struct.pack("<320h", *([1200] * 320))

    with tempfile.TemporaryDirectory() as td, \
         patch("calls_translator.room.PersistentSTTStream", FakeSTT), \
         patch("calls_translator.room.PersistentTTSStream", FakeTTS), \
         patch("calls_translator.server.StreamingLLMTranslator", FakeLLM), \
         patch("calls_translator.server.TransliterateClient", FakeTransliterate):
        tdp = Path(td)
        cfg = config.Settings(
            **{
                **config.Settings.from_env().__dict__,
                "sarvam_api_key": "",
                "cache_dir": tdp / "caches",
                "usage_path": tdp / "usage.jsonl",
                "max_concurrent_rooms": 10,
                "max_daily_calls": 500,
                "max_calls_per_ip_day": 500,
                "max_call_seconds": 3600,
                "api_ip_rpm": 5000,
            }
        )
        app = server.create_app(cfg)
        t0 = time.perf_counter()

        async with TestClient(TestServer(app)) as client:
            gc.collect()
            baseline = snapshot_metrics(app)

            # 1. Simulated 10-min call (long_turns x 3 s compressed)
            r = await client.post("/api/rooms", json={"lang_a": "en-IN", "lang_b": "kn-IN", "clone_voice": True})
            assert r.status == 201
            rid = (await r.json())["room_id"]
            ws_a = await client.ws_connect(f"/ws/call/{rid}/caller")
            ws_b = await client.ws_connect(f"/ws/call/{rid}/callee")
            await asyncio.sleep(0.05)
            await ws_a.send_json({"type": "own_voice", "enabled": True})
            await ws_b.send_json({"type": "roman_captions", "enabled": True})

            for i in range(long_turns):
                await ws_a.send_bytes(voiced_frame)
                await asyncio.sleep(0.005)
                if i == long_turns // 2:
                    mid_long = snapshot_metrics(app)

            await asyncio.sleep(0.15)
            # End the call the way the browser does (End button sends hangup), not a network drop.
            await ws_a.send_json({"type": "hangup"})
            await ws_b.send_json({"type": "hangup"})
            await ws_a.close()
            await ws_b.close()
            await asyncio.sleep(0.08)

            # 2. 20 back-to-back short calls
            for ci in range(short_calls):
                rc = await client.post("/api/rooms", json={"lang_a": "en-IN", "lang_b": "kn-IN", "clone_voice": True})
                assert rc.status == 201
                crid = (await rc.json())["room_id"]
                ca = await client.ws_connect(f"/ws/call/{crid}/caller")
                cb = await client.ws_connect(f"/ws/call/{crid}/callee")
                await ca.send_json({"type": "own_voice", "enabled": True})
                await ca.send_bytes(voiced_frame)
                await asyncio.sleep(0.01)
                await ca.send_json({"type": "hangup"})
                await cb.send_json({"type": "hangup"})
                await ca.close()
                await cb.close()

            await asyncio.sleep(0.12)
            # Simulate TTL expiry pruning of ended rooms
            app[server.MANAGER_KEY].prune_ended_rooms(ttl_s=0.0)
            gc.collect()
            after = snapshot_metrics(app)

        wall_s = round(time.perf_counter() - t0, 2)

    report = {
        "long_turns": long_turns,
        "short_calls": short_calls,
        "wall_s": wall_s,
        "baseline": baseline,
        "mid_long_call": mid_long,
        "after": after,
    }

    if write_md:
        md = [
            "# M47 — Soak Test Report (Zero API Calls)",
            "",
            f"- **Workload:** Simulated 10-minute call (`{long_turns}` turns @ compressed 3 s/turn) + `{short_calls}` back-to-back short calls (`wall_s = {wall_s} s`).",
            "- **Leaks found & fixed in `calls_translator/room.py`:**",
            "  1. `CallRoom._tasks` changed from unbounded `list` to `set` with `add_done_callback(discard)` + cleared on `close()`.",
            "  2. `spec_inflight` moved onto `CallRoom.spec_inflight` and cleared on `close()`.",
            "  3. `RoomManager.prune_ended_rooms(ttl_s=600)` called on `create_room()` so ended rooms don't accumulate indefinitely.",
            "",
            "| Metric | Baseline | Mid 10-min Call | After Calls End |",
            "| :--- | :---: | :---: | :---: |",
        ]
        for k, lbl in [
            ("tasks", "asyncio tasks"),
            ("active_rooms", "Active rooms"),
            ("stored_rooms", "Stored rooms (post-TTL prune)"),
            ("open_tts_streams", "Open TTS streams"),
            ("voice_samples_bytes", "voice_samples (bytes)"),
            ("voice_refs_count", "voice_refs count"),
            ("spec_inflight", "spec_inflight size"),
            ("rss_mb", "RSS memory (MB)"),
        ]:
            md.append(f"| {lbl} | {baseline[k]} | {mid_long[k]} | **{after[k]}** |")
        OUT_MD.write_text("\n".join(md) + "\n", encoding="utf-8")
        print(f"Saved -> {OUT_MD}")

    return report


if __name__ == "__main__":
    rep = asyncio.run(run_soak(long_turns=200, short_calls=20, write_md=True))
    print(json.dumps(rep, indent=2))
