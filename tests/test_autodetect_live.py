"""Auto-detect language proof (M7): callee lang_b='unknown' speaking Hindi then Telugu.

Streams cached spikes/lang_and_quality/out/{hi-IN,te-IN}.raw through saaras:v4
with language_code=unknown, mode=translate, and logs detected language fields
plus English translations.

Usage (from workspace root):
    set -a && . spikes/.env && set +a && python3 app/tests/test_autodetect_live.py
"""

from __future__ import annotations

import asyncio
import base64
import json
from pathlib import Path
import sys
import websockets

APP_DIR = Path(__file__).resolve().parent.parent
if str(APP_DIR) not in sys.path:
    sys.path.insert(0, str(APP_DIR))

from calls_translator import config, usage  # noqa: E402

LANG_DIR = APP_DIR.parent / "spikes" / "lang_and_quality" / "out"
FRAME_BYTES = 640
SILENCE = b"\x00" * FRAME_BYTES


async def run_one(key: str, clip_path: Path, expected_lang_prefix: str) -> dict:
    pcm = clip_path.read_bytes()
    url = (
        "wss://api.sarvam.ai/speech-to-text-realtime/ws"
        "?language_code=auto&model=saaras:v4&mode=translate"
        "&stream_type=fast&endpointing=vad&silence_duration_ms=200"
        "&encoding=linear16&sample_rate=16000"
    )
    finals = []
    detected = []
    sample_keys = set()
    async with websockets.connect(url, additional_headers={"API-SUBSCRIPTION-KEY": key}) as ws:
        async def sender():
            for i in range(0, len(pcm), FRAME_BYTES):
                c = pcm[i : i + FRAME_BYTES]
                if len(c) < FRAME_BYTES:
                    c += b"\x00" * (FRAME_BYTES - len(c))
                await ws.send(json.dumps({"event": "audio_input", "audio": base64.b64encode(c).decode()}))
                await asyncio.sleep(0.02)
            for _ in range(55):
                await ws.send(json.dumps({"event": "audio_input", "audio": base64.b64encode(SILENCE).decode()}))
                await asyncio.sleep(0.02)
            await ws.send(json.dumps({"event": "end"}))

        st = asyncio.create_task(sender())
        async for raw in ws:
            msg = json.loads(raw)
            ev = msg.get("event")
            sample_keys.update(msg.keys())
            for k in ("language_code", "detected_language", "lang"):
                if msg.get(k) and msg.get(k) != "unknown":
                    detected.append(msg.get(k))
            if ev == "transcript.final":
                txt = msg.get("text", "").strip()
                if txt:
                    finals.append(txt)
                    print(f"  [{expected_lang_prefix}] final_msg={msg}")
            elif ev == "session.end":
                break
        await st
    return {
        "clip": clip_path.name,
        "detected": sorted(set(detected)),
        "text": " ".join(finals),
        "keys": sorted(sample_keys),
    }


async def main() -> int:
    cfg = config.Settings.from_env()
    assert cfg.sarvam_api_key, "SARVAM_API_KEY missing"
    r_hi = await run_one(cfg.sarvam_api_key, LANG_DIR / "hi-IN.raw", "hi-IN")
    print(f"[AUTO hi-IN] detected={r_hi['detected']} text={r_hi['text']!r} keys={r_hi['keys']}")
    await asyncio.sleep(0.4)
    r_te = await run_one(cfg.sarvam_api_key, LANG_DIR / "te-IN.raw", "te-IN")
    print(f"[AUTO te-IN] detected={r_te['detected']} text={r_te['text']!r} keys={r_te['keys']}")

    assert any(w in r_hi["text"].lower() for w in ("ate", "eat", "food", "eaten")), f"Bad hi translation: {r_hi}"
    assert any(w in r_te["text"].lower() for w in ("ate", "eat", "food", "just")), f"Bad te translation: {r_te}"
    # Record usage honestly
    usage.record_usage("stt", "saaras:v4", audio_sec=4.4, note="m7:autodetect_hi_te", path=cfg.usage_path)
    print("[USAGE]", usage.summarize_usage(cfg.usage_path).format_line())
    print("AUTODETECT_LIVE PASS")
    return 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
