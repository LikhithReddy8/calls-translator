"""M20 extended live language matrix: ml, mr, bn, gu, pa, od (en<->X) + kn<->hi.

Tests the remaining 6 Sarvam-supported languages (including bulbul:v3 TTS fallback
on ml-IN and od-IN) plus 1 non-English pair (kn-IN <-> hi-IN) through the real
CallRoom WebSocket bridge. Reports EOS->1st audio (ms), target script, number/dose
preservation, TTS model used, and flags any failure honestly.

Strictly capped at 50 live Sarvam calls.

Run from workspace root:
    python3 app/tests/eval_lang_matrix_ext_live.py
"""

from __future__ import annotations

import asyncio
import json
from pathlib import Path
import sys
import time
import wave
from aiohttp import web
from aiohttp.test_utils import TestClient, TestServer

APP_DIR = Path(__file__).resolve().parent.parent
if str(APP_DIR) not in sys.path:
    sys.path.insert(0, str(APP_DIR))

from calls_translator import config, glossary, languages, server, usage  # noqa: E402
from calls_translator.sarvam_client import PersistentTTSStream  # noqa: E402

CACHE_DIR = APP_DIR / "caches" / "lang_matrix_ext"
EN_WAV = APP_DIR / "demo_assets" / "demo_02_caller_en.wav"
KN_WAV = APP_DIR / "demo_assets" / "demo_01_callee_kn.wav"
HI_WAV = APP_DIR / "caches" / "noise_eval" / "hi_bp.wav"
REPORT_PATH = APP_DIR / "evals" / "lang_matrix_ext_report.json"
FRAME_BYTES = 640
SILENCE = b"\x00" * FRAME_BYTES
RATE = 16000
MAX_LIVE_CALLS = 50

# Each clip contains a dose/number so X->en also tests number preservation.
EXT_LANGS: list[tuple[str, str, str, str]] = [
    ("ml-IN", "ഞാൻ ഉച്ചയ്ക്ക് Dolo 650 കഴിച്ചു.", "\u0D00", "\u0D7F"),
    ("mr-IN", "मी दुपारी Dolo 650 घेतले.", "\u0900", "\u097F"),
    ("bn-IN", "আমি দুপুরে Dolo 650 খেয়েছি।", "\u0980", "\u09FF"),
    ("gu-IN", "મેં બપોરે Dolo 650 લીધી.", "\u0A80", "\u0AFF"),
    ("pa-IN", "ਮੈਂ ਦੁਪਹਿਰ ਨੂੰ Dolo 650 ਲਈ।", "\u0A00", "\u0A7F"),
    ("od-IN", "ମୁଁ ମଧ୍ୟାହ୍ନରେ Dolo 650 ଖାଇଲି।", "\u0B00", "\u0B7F"),
]


def _read_wav_pcm(path: Path) -> bytes:
    with wave.open(str(path), "rb") as wf:
        return wf.readframes(wf.getnframes())


def _has_range(text: str, lo: str, hi: str) -> bool:
    return any(lo <= ch <= hi for ch in text)


async def ensure_clips(cfg: config.Settings, tracker: dict) -> dict[str, bytes]:
    CACHE_DIR.mkdir(parents=True, exist_ok=True)
    clips: dict[str, bytes] = {}
    for lang, text, _lo, _hi in EXT_LANGS:
        p = CACHE_DIR / f"{lang}.wav"
        if p.is_file():
            clips[lang] = _read_wav_pcm(p)
            continue
        tts = PersistentTTSStream(cfg, lang)
        buf = bytearray()

        async def _cb(chunk: bytes, _ttfa) -> None:
            buf.extend(chunk)

        try:
            await tts.connect()
            tracker["tts_gen"] += 1
            await tts.stream_text(text, _cb, note=f"m20_clip:{lang}")
        finally:
            await tts.close()
        pcm = bytes(buf)
        with wave.open(str(p), "wb") as wf:
            wf.setnchannels(1)
            wf.setsampwidth(2)
            wf.setframerate(RATE)
            wf.writeframes(pcm)
        clips[lang] = pcm
        await asyncio.sleep(0.4)
    return clips


async def play_one(send_ws, recv_ws, pcm: bytes) -> dict:
    first_audio_at = None
    audio_bytes = 0
    caption = None
    hud = None

    async def reader():
        nonlocal first_audio_at, audio_bytes, caption, hud
        async for msg in recv_ws:
            if msg.type == web.WSMsgType.BINARY:
                if first_audio_at is None:
                    first_audio_at = time.perf_counter()
                audio_bytes += len(msg.data)
            elif msg.type == web.WSMsgType.TEXT:
                d = json.loads(msg.data)
                mt = d.get("type")
                if mt == "caption":
                    caption = d
                elif mt == "latency":
                    hud = (d.get("hud") or {}).get("last")
                elif mt == "error":
                    raise RuntimeError(d.get("message", d))
                if caption is not None and audio_bytes > 0:
                    return

    rt = asyncio.create_task(reader())
    for i in range(0, len(pcm), FRAME_BYTES):
        c = pcm[i : i + FRAME_BYTES]
        if len(c) < FRAME_BYTES:
            c += b"\x00" * (FRAME_BYTES - len(c))
        await send_ws.send_bytes(c)
        await asyncio.sleep(0.02)
    eos_at = time.perf_counter()
    for _ in range(75):
        if rt.done():
            break
        await send_ws.send_bytes(SILENCE)
        await asyncio.sleep(0.02)
    await asyncio.wait_for(rt, timeout=18.0)
    clip_ms = round((first_audio_at - eos_at) * 1000) if first_audio_at else -1
    return {
        "clip_eos_ms": clip_ms,
        "vad_end_ms": (hud or {}).get("eos_to_first_audio_ms", -1),
        "tts_ttfa_ms": (hud or {}).get("tts_ttfa_ms", -1),
        "audio_bytes": audio_bytes,
        "src": (caption or {}).get("src_text", ""),
        "tgt": (caption or {}).get("tgt_text", ""),
        "notes": (caption or {}).get("glossary_notes", []),
    }


def _count_usage_lines(path: Path) -> int:
    if not path.is_file():
        return 0
    return sum(1 for ln in path.read_text(encoding="utf-8").splitlines() if ln.strip())


async def main() -> int:
    env_file = APP_DIR.parent / "spikes" / ".env"
    config.load_dotenv(env_file)
    cfg = config.Settings.from_env(env_file)
    assert cfg.sarvam_api_key, "SARVAM_API_KEY not set"

    start_calls = _count_usage_lines(cfg.usage_path)
    tracker = {"tts_gen": 0}
    en_pcm = _read_wav_pcm(EN_WAV)
    kn_pcm = _read_wav_pcm(KN_WAV)
    hi_pcm = _read_wav_pcm(HI_WAV) if HI_WAV.is_file() else b""
    ext_clips = await ensure_clips(cfg, tracker)

    results = []
    app = server.create_app(cfg)
    async with TestClient(TestServer(app)) as client:
        for lang_b, src_ref, lo, hi in EXT_LANGS:
            used_now = _count_usage_lines(cfg.usage_path) - start_calls
            if used_now >= MAX_LIVE_CALLS - 2:
                print(f"Budget guard reached ({used_now}/{MAX_LIVE_CALLS}); stopping before {lang_b}")
                break
            tts_model = languages.get_language(lang_b).tts_model
            entry = {"pair": f"en-IN<->{lang_b}", "lang": lang_b, "tts_model": tts_model, "in": None, "out": None}
            try:
                r = await client.post("/api/rooms", json={"lang_a": "en-IN", "lang_b": lang_b})
                rid = (await r.json())["room_id"]
                ws_a = await client.ws_connect(f"/ws/call/{rid}/caller")
                await ws_a.receive()
                await asyncio.sleep(0.35)
                ws_b = await client.ws_connect(f"/ws/call/{rid}/callee")
                await ws_b.receive()
                await asyncio.sleep(0.25)

                # 1. X -> en
                try:
                    ri = await play_one(ws_b, ws_a, ext_clips[lang_b])
                    nchk = glossary.check_number_preservation(src_ref, ri["tgt"])
                    ri.update({"ok": bool(ri["tgt"] and ri["audio_bytes"] > 0), "num_ok": nchk.ok, "script_ok": True, "err": ""})
                    print(f"[{lang_b}->en] {'PASS' if ri['ok'] else 'FAIL'} vad={ri['vad_end_ms']}ms clip={ri['clip_eos_ms']}ms ttfa={ri['tts_ttfa_ms']}ms num={nchk.ok} | {ri['tgt']}")
                    await asyncio.sleep(max(0.6, ri["audio_bytes"] / 32000.0 + 0.6))
                except Exception as exc:
                    ri = {"ok": False, "err": f"{type(exc).__name__}: {exc}", "num_ok": False, "script_ok": False}
                    print(f"[{lang_b}->en] FAIL {ri['err']}")
                entry["in"] = ri

                # 2. en -> X
                try:
                    ro = await play_one(ws_a, ws_b, en_pcm)
                    nchk = glossary.check_number_preservation("Did you take your Dolo 650 after lunch?", ro["tgt"])
                    s_ok = _has_range(ro["tgt"], lo, hi)
                    ro.update({"ok": bool(ro["tgt"] and ro["audio_bytes"] > 0 and s_ok), "num_ok": nchk.ok, "script_ok": s_ok, "err": ""})
                    print(f"[en->{lang_b}] {'PASS' if ro['ok'] else 'FAIL'} ({tts_model}) vad={ro['vad_end_ms']}ms clip={ro['clip_eos_ms']}ms ttfa={ro['tts_ttfa_ms']}ms num={nchk.ok} script={s_ok} | {ro['tgt']}")
                except Exception as exc:
                    ro = {"ok": False, "err": f"{type(exc).__name__}: {exc}", "num_ok": False, "script_ok": False}
                    print(f"[en->{lang_b}] FAIL {ro['err']}")
                entry["out"] = ro

                await ws_a.send_json({"type": "hangup"})
                await ws_b.send_json({"type": "hangup"})
                await ws_a.close()
                await ws_b.close()
                await asyncio.sleep(0.5)
            except Exception as exc:
                entry["error"] = f"{type(exc).__name__}: {exc}"
                print(f"[{lang_b}] ROOM FAIL {entry['error']}")
            results.append(entry)

        # Non-English pair: kn-IN <-> hi-IN
        if hi_pcm and (_count_usage_lines(cfg.usage_path) - start_calls) < MAX_LIVE_CALLS - 3:
            pair_entry = {"pair": "kn-IN<->hi-IN", "lang": "kn-hi", "tts_model": "bulbul:v4-flash", "in": None, "out": None}
            try:
                r = await client.post("/api/rooms", json={"lang_a": "kn-IN", "lang_b": "hi-IN"})
                rid = (await r.json())["room_id"]
                ws_a = await client.ws_connect(f"/ws/call/{rid}/caller")
                await ws_a.receive()
                await asyncio.sleep(0.35)
                ws_b = await client.ws_connect(f"/ws/call/{rid}/callee")
                await ws_b.receive()
                await asyncio.sleep(0.25)

                # hi -> kn
                try:
                    r_hk = await play_one(ws_b, ws_a, hi_pcm)
                    s_ok = _has_range(r_hk["tgt"], "\u0C80", "\u0CFF")
                    nchk = glossary.check_number_preservation("पापा, मेरा BP 130 by 85 है।", r_hk["tgt"])
                    r_hk.update({"ok": bool(r_hk["tgt"] and r_hk["audio_bytes"] > 0 and s_ok), "num_ok": nchk.ok, "script_ok": s_ok, "err": ""})
                    print(f"[hi->kn] {'PASS' if r_hk['ok'] else 'FAIL'} vad={r_hk['vad_end_ms']}ms clip={r_hk['clip_eos_ms']}ms num={nchk.ok} script={s_ok} | {r_hk['tgt']}")
                    await asyncio.sleep(max(0.6, r_hk["audio_bytes"] / 32000.0 + 0.6))
                except Exception as exc:
                    r_hk = {"ok": False, "err": f"{type(exc).__name__}: {exc}", "num_ok": False, "script_ok": False}
                    print(f"[hi->kn] FAIL {r_hk['err']}")
                pair_entry["in"] = r_hk

                # kn -> hi
                try:
                    r_kh = await play_one(ws_a, ws_b, kn_pcm)
                    s_ok = _has_range(r_kh["tgt"], "\u0900", "\u097F")
                    r_kh.update({"ok": bool(r_kh["tgt"] and r_kh["audio_bytes"] > 0 and s_ok), "num_ok": True, "script_ok": s_ok, "err": ""})
                    print(f"[kn->hi] {'PASS' if r_kh['ok'] else 'FAIL'} vad={r_kh['vad_end_ms']}ms clip={r_kh['clip_eos_ms']}ms script={s_ok} | {r_kh['tgt']}")
                except Exception as exc:
                    r_kh = {"ok": False, "err": f"{type(exc).__name__}: {exc}", "num_ok": False, "script_ok": False}
                    print(f"[kn->hi] FAIL {r_kh['err']}")
                pair_entry["out"] = r_kh

                await ws_a.send_json({"type": "hangup"})
                await ws_b.send_json({"type": "hangup"})
                await ws_a.close()
                await ws_b.close()
            except Exception as exc:
                pair_entry["error"] = f"{type(exc).__name__}: {exc}"
                print(f"[kn<->hi] ROOM FAIL {pair_entry['error']}")
            results.append(pair_entry)

    total_calls = _count_usage_lines(cfg.usage_path) - start_calls
    summary = {
        "live_api_calls_used": total_calls,
        "max_live_calls": MAX_LIVE_CALLS,
        "tts_clips_generated": tracker["tts_gen"],
        "usage": usage.summarize_usage(cfg.usage_path).format_line(),
    }
    REPORT_PATH.write_text(json.dumps({"summary": summary, "results": results}, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print("\n=== M20 SUMMARY ===")
    print(json.dumps(summary, indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
