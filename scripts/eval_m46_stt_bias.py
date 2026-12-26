"""M46: A/B saaras:v4 streaming `keyterms` and `prompt` biasing on medicine + dose clips.

Doc URL: https://docs.sarvam.ai/api/speech-to-text-realtime/transcribe
Format: `keyterms=<url-encoded JSON array>` (max 50 terms, <=64 chars each), `prompt=<url-encoded str>`.

Tests 10 real clips (8 already cached + 2 tiny new clips for Pan 40 & Thyronorm 50) in BOTH
clean and 10 dB noisy conditions across 3 modes: `none`, `keyterms`, `prompt`.

Credit cap: 3.00 cr (hard stop at 2.60 cr).

Outputs:
  - app/evals/m46_stt_bias.json
  - app/evals/M46_STT_BIAS.md

Usage (from workspace root):
    set -a && . spikes/.env && set +a && python3 -u app/scripts/eval_m46_stt_bias.py
"""

from __future__ import annotations

import argparse
import array
import asyncio
import base64
import json
from pathlib import Path
import random
import sys
import urllib.parse
import wave
from typing import Any, Dict, List, Tuple

import websockets

APP_DIR = Path(__file__).resolve().parent.parent
if str(APP_DIR) not in sys.path:
    sys.path.insert(0, str(APP_DIR))

from calls_translator import config, usage  # noqa: E402
from calls_translator.sarvam_client import (  # noqa: E402
    PersistentTTSStream,
    STT_WS_BASE,
    acquire_ws_open_slot,
)

EVALS_DIR = APP_DIR / "evals"
CACHE_DIR = APP_DIR / "caches" / "m46_meds"
OUT_JSON = EVALS_DIR / "m46_stt_bias.json"
OUT_MD = EVALS_DIR / "M46_STT_BIAS.md"
ORACLE_JSON = EVALS_DIR / "m46_oracle.json"

RATE = 16000
BPS = 2
FRAME_BYTES = 320 * BPS  # 20 ms
HARD_CAP_CREDITS = 2.60

# Eval-only keyterms list (NOT put in app code — app code will read per-call glossary only!).
EVAL_KEYTERMS = ["Dolo 650", "Pan 40", "Metformin", "Thyronorm 50", "Ecosprin", "BP"]
EVAL_PROMPT = "Family medical call mentioning medicines like Dolo 650, Pan 40, Metformin 500 mg, Thyronorm 50, Ecosprin 75 mg, and BP readings."


def read_wav(path: Path) -> bytes:
    with wave.open(str(path), "rb") as wf:
        return wf.readframes(wf.getnframes())


def write_wav(path: Path, pcm: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(path), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(RATE)
        wf.writeframes(pcm)


def mix_noise(pcm: bytes, snr_db: float = 10.0, seed: int = 42) -> bytes:
    rng = random.Random(seed)
    n = (len(pcm) // 2) * 2
    s = array.array("h", pcm[:n])
    if not s:
        return pcm
    sig_rms = (sum(x * x for x in s) / len(s)) ** 0.5
    if sig_rms < 50:
        return pcm
    noise_rms = sig_rms / (10.0 ** (snr_db / 20.0))
    # Simple low-passed home fan/hum noise + slight white hiss
    prev = 0.0
    out = array.array("h")
    raw_n: List[float] = []
    for _ in range(len(s)):
        w = rng.gauss(0.0, 1.0)
        prev = 0.65 * prev + 0.35 * w
        raw_n.append(prev)
    nr = (sum(v * v for v in raw_n) / len(raw_n)) ** 0.5 or 1.0
    scale = noise_rms / nr
    for x, nv in zip(s, raw_n):
        out.append(max(-32767, min(32767, int(x + nv * scale))))
    return out.tobytes()


async def ensure_clip(cfg: config.Settings, fname: str, lang: str, text: str, speaker: str) -> Path:
    p = CACHE_DIR / fname
    if p.is_file() and p.stat().st_size > 1000:
        return p
    tts = PersistentTTSStream(cfg, lang, speaker=speaker, model="bulbul:v4-flash")
    chunks: List[bytes] = []
    await tts.connect()
    try:
        async def _cb(c: bytes, _t):
            if c:
                chunks.append(c)
        await tts.stream_text(text, _cb, clause_streaming=False, note=f"m46_tts:{fname}")
    finally:
        await tts.close()
    pcm = b"".join(chunks)
    if not pcm:
        raise RuntimeError(f"Empty TTS for {fname}")
    write_wav(p, pcm)
    return p


def build_stt_url(lang_code: str, bias_mode: str) -> str:
    stt_lang = "or-IN" if lang_code == "od-IN" else lang_code
    url = (
        f"{STT_WS_BASE}?language_code={stt_lang}&model=saaras:v4&mode=transcribe"
        f"&stream_type=fast&endpointing=vad&silence_duration_ms=250"
        f"&encoding=linear16&sample_rate={RATE}"
    )
    if bias_mode == "keyterms":
        kt = urllib.parse.quote(json.dumps(EVAL_KEYTERMS, ensure_ascii=False))
        url += f"&keyterms={kt}"
    elif bias_mode == "prompt":
        pr = urllib.parse.quote(EVAL_PROMPT)
        url += f"&prompt={pr}"
    return url


async def transcribe_clip(cfg: config.Settings, pcm: bytes, lang: str, bias_mode: str, note: str) -> Tuple[str, str]:
    url = build_stt_url(lang, bias_mode)
    await acquire_ws_open_slot()
    finals: List[str] = []
    err = ""
    audio_bytes = 0
    try:
        async with websockets.connect(
            url,
            additional_headers={"API-SUBSCRIPTION-KEY": cfg.sarvam_api_key},
            ping_interval=None,
        ) as ws:
            async def reader():
                nonlocal err
                async for raw in ws:
                    msg = json.loads(raw)
                    ev = msg.get("event")
                    if ev == "transcript.final":
                        txt = (msg.get("text") or "").strip()
                        if txt:
                            finals.append(txt)
                    elif ev == "error":
                        err = str(msg)
                        return
                    elif ev == "session.end":
                        return

            rt = asyncio.create_task(reader())
            for off in range(0, len(pcm), FRAME_BYTES):
                chunk = pcm[off : off + FRAME_BYTES]
                if len(chunk) < FRAME_BYTES:
                    chunk += b"\x00" * (FRAME_BYTES - len(chunk))
                audio_bytes += len(chunk)
                await ws.send(json.dumps({"event": "audio_input", "audio": base64.b64encode(chunk).decode("ascii")}))
                await asyncio.sleep(0.015)
            sil = b"\x00" * FRAME_BYTES
            for _ in range(30):
                audio_bytes += len(sil)
                await ws.send(json.dumps({"event": "audio_input", "audio": base64.b64encode(sil).decode("ascii")}))
                await asyncio.sleep(0.015)
            await ws.send(json.dumps({"event": "end"}))
            try:
                await asyncio.wait_for(rt, timeout=8.0)
            except asyncio.TimeoutError:
                rt.cancel()
    except Exception as exc:
        err = f"{exc.__class__.__name__}: {exc}"
    finally:
        usage.record_usage("stt", "saaras:v4", audio_sec=audio_bytes / float(RATE * BPS), note=note, path=cfg.usage_path)
    return " ".join(finals).strip(), err


def score_targets(transcript: str, must_terms: List[str]) -> Tuple[int, List[str]]:
    low = transcript.lower()
    missed = []
    for t in must_terms:
        if t.lower() not in low:
            missed.append(t)
    return len(must_terms) - len(missed), missed


def load_oracle(path: Path = ORACLE_JSON) -> Dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8"))


def score_targets_fair(
    transcript: str, must_terms: List[str], oracle: Dict[str, Any]
) -> Tuple[int, List[str]]:
    """Accept Latin OR native-script drug spellings from oracle; reject split forms."""
    norm = " ".join(transcript.split())
    low = norm.lower()
    missed: List[str] = []
    for t in must_terms:
        spec = oracle.get(t.lower(), {"accept": [t], "reject_split": []})
        accept = spec.get("accept", [t])
        reject_split = spec.get("reject_split", [])
        if any(bad in norm for bad in reject_split) and not any(a.lower() in low for a in accept):
            missed.append(t)
            continue
        if not any(a.lower() in low for a in accept):
            missed.append(t)
    return len(must_terms) - len(missed), missed


def rescore_offline(json_path: Path = OUT_JSON, oracle_path: Path = ORACLE_JSON) -> int:
    """Offline rescore of saved M46 transcripts with Latin + native-script oracle."""
    data = json.loads(json_path.read_text(encoding="utf-8"))
    oracle = load_oracle(oracle_path)
    modes = ["none", "keyterms", "prompt"]
    print("| Condition | Mode | Fair Score (evaluated tokens) | Misses |")
    print("| :--- | :--- | :---: | :--- |")
    for cond in ("clean", "noisy_10db"):
        for m in modes:
            co = data["conditions"][cond][m]
            hits = 0
            evaluated = 0
            misses: List[str] = []
            for it in co["items"]:
                h, miss = score_targets_fair(it["text"], it["terms"], oracle)
                hits += h
                evaluated += len(it["terms"])
                if miss:
                    misses.append(f"{it['id']}:{','.join(miss)}")
            print(f"| `{cond}` | `{m}` | **{hits}/{evaluated}** | {', '.join(misses) or 'none'} |")
    return 0


async def main() -> int:
    cfg = config.Settings.from_env()
    assert cfg.sarvam_api_key, "SARVAM_API_KEY not set"
    start_cr = usage.summarize_usage(cfg.usage_path, starting_credits=cfg.starting_credits).today_credits

    pan_wav = await ensure_clip(cfg, "en_pan40.wav", "en-IN", "Take Pan 40 before breakfast every morning.", "dev_en_conversational")
    thy_wav = await ensure_clip(cfg, "en_thyronorm50.wav", "en-IN", "Did you take your Thyronorm 50 tablet today?", "dev_en_conversational")

    clips = [
        ("en_dolo", "en-IN", APP_DIR / "demo_assets" / "demo_02_caller_en.wav", ["dolo", "650"]),
        ("en_metformin", "en-IN", APP_DIR / "demo_assets" / "demo_03_caller_en.wav", ["metformin"]),
        ("en_pan40", "en-IN", pan_wav, ["pan", "40"]),
        ("en_thyronorm50", "en-IN", thy_wav, ["thyronorm", "50"]),
        ("kn_metformin", "kn-IN", APP_DIR / "caches" / "noise_eval" / "kn_med.wav", ["metformin", "500"]),
        ("hi_dolo", "hi-IN", APP_DIR / "caches" / "noise_eval" / "hi_med.wav", ["dolo", "650"]),
        ("ta_ecosprin", "ta-IN", APP_DIR / "caches" / "noise_eval" / "ta_med.wav", ["ecosprin", "75"]),
        ("te_dolo_bp", "te-IN", APP_DIR / "caches" / "inlaw_eval" / "IL09_src.wav", ["dolo", "650", "130"]),
        ("mr_dolo_bp", "mr-IN", APP_DIR / "caches" / "inlaw_eval" / "IL18_src.wav", ["dolo", "650", "500"]),
        ("kn_bp_dolo", "kn-IN", APP_DIR / "caches" / "inlaw_eval" / "IL29_src.wav", ["500", "dolo", "650"]),
    ]

    results: Dict[str, Any] = {"doc_url": "https://docs.sarvam.ai/api/speech-to-text-realtime/transcribe", "conditions": {}}
    modes = ["none", "keyterms", "prompt"]
    total_possible = sum(len(t) for _, _, _, t in clips)

    for cond in ("clean", "noisy_10db"):
        cond_out: Dict[str, Any] = {m: {"hits": 0, "total": total_possible, "items": []} for m in modes}
        print(f"\n=== CONDITION: {cond} ({len(clips)} clips, {total_possible} drug/dose tokens) ===", flush=True)
        for cid, lang, wav_p, terms in clips:
            pcm = read_wav(wav_p)
            if cond == "noisy_10db":
                pcm = mix_noise(pcm, snr_db=10.0)
            for m in modes:
                cur_cr = usage.summarize_usage(cfg.usage_path, starting_credits=cfg.starting_credits).today_credits
                if (cur_cr - start_cr) >= HARD_CAP_CREDITS:
                    print(f"[STOP] Hard cap reached ({cur_cr - start_cr:.3f} >= {HARD_CAP_CREDITS})", flush=True)
                    break
                txt, err = await transcribe_clip(cfg, pcm, lang, m, f"m46:{cond}:{m}:{cid}")
                hits, missed = score_targets(txt, terms)
                cond_out[m]["hits"] += hits
                cond_out[m]["items"].append({"id": cid, "lang": lang, "terms": terms, "hits": hits, "missed": missed, "text": txt, "err": err})
                if missed or err:
                    print(f"  [{cond}/{m:8s}] {cid:15s} MISS={missed} err={err!r} | {txt!r}", flush=True)
                await asyncio.sleep(0.15)
        for m in modes:
            print(f"SUMMARY {cond}/{m}: {cond_out[m]['hits']}/{total_possible} drug+dose tokens matched", flush=True)
        results["conditions"][cond] = cond_out

    end_usage = usage.summarize_usage(cfg.usage_path, starting_credits=cfg.starting_credits)
    delta = round(end_usage.today_credits - start_cr, 4)
    results["credits_delta"] = delta
    results["usage_line"] = end_usage.format_line()
    OUT_JSON.write_text(json.dumps(results, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    md = [
        "# M46 — `saaras:v4` Streaming Vocabulary Bias A/B (`keyterms` / `prompt`)",
        "",
        "- **Doc URL:** `https://docs.sarvam.ai/api/speech-to-text-realtime/transcribe`",
        "- **Params:** `keyterms=<url-encoded JSON array>` (max 50 terms, <=64 chars each) and `prompt=<url-encoded str>`.",
        f"- **Credits spent:** `{delta:.4f}` cr (cap `3.00` cr).",
        "",
        "| Condition | Mode | Drug + Dose Tokens Matched | Misses |",
        "| :--- | :--- | :---: | :--- |",
    ]
    for cond in ("clean", "noisy_10db"):
        for m in modes:
            co = results["conditions"][cond][m]
            misses = [f"{x['id']}:{','.join(x['missed'])}" for x in co["items"] if x["missed"]]
            md.append(f"| `{cond}` | `{m}` | **{co['hits']}/{co['total']}** | {', '.join(misses) or 'none'} |")
    md.extend(["", "## Sample Transcripts (Misses / Differences)", ""])
    for cond in ("clean", "noisy_10db"):
        by_m = results["conditions"][cond]
        for idx, it0 in enumerate(by_m["none"]["items"]):
            texts = {m: by_m[m]["items"][idx]["text"] for m in modes}
            if len(set(texts.values())) > 1 or it0["missed"]:
                md.append(f"- **`{cond}` · `{it0['id']}` (`{it0['lang']}`, want `{it0['terms']}`)**")
                for m in modes:
                    md.append(f"  - `{m}`: `{texts[m]}` (miss=`{by_m[m]['items'][idx]['missed']}`)")
    OUT_MD.write_text("\n".join(md) + "\n", encoding="utf-8")
    print(f"\nSaved -> {OUT_JSON} & {OUT_MD}")
    print(f"Credits delta: {delta:.4f} (cap 3.00)")
    print("[USAGE]", end_usage.format_line())
    return 0


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description="M46 Saaras v4 keyterms/prompt eval")
    ap.add_argument("--rescore", action="store_true", help="Offline rescore of evals/m46_stt_bias.json using evals/m46_oracle.json")
    args = ap.parse_args()
    if args.rescore:
        raise SystemExit(rescore_offline())
    from calls_translator.budget import credit_cap
    with credit_cap(HARD_CAP_CREDITS, "eval_m46_stt_bias"):
        raise SystemExit(asyncio.run(main()))
