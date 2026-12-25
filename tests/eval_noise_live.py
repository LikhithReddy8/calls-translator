"""M17 noisy-home robustness evaluation (strictly capped at 80 live API calls).

Tests Indian home noise environments (ceiling fan pink noise, TV babble, pressure cooker
whistle 2.3-2.8 kHz tone bursts, and traffic rumble + horn) at SNR 15 / 10 / 5 dB through
the real `PersistentSTTStream` pipeline (saaras:v4, stream_type=fast, vad=200ms).

If 5 dB degrades, automatically evaluates a cheap DSP pre-filter (120 Hz high-pass for
fan/traffic + 2.3-2.9 kHz notch for cooker whistle) on the worst 5 dB clips (within cap).

Run from workspace root:
    python3 app/tests/eval_noise_live.py
"""

from __future__ import annotations

import asyncio
import json
from pathlib import Path
import re
import statistics
import sys
import time
import wave

import numpy as np

APP_DIR = Path(__file__).resolve().parent.parent
if str(APP_DIR) not in sys.path:
    sys.path.insert(0, str(APP_DIR))

from calls_translator import config, glossary, usage  # noqa: E402
from calls_translator.sarvam_client import PersistentSTTStream, PersistentTTSStream  # noqa: E402

RATE = 16000
FRAME_SAMPLES = 320
FRAME_BYTES = FRAME_SAMPLES * 2
DEMO_DIR = APP_DIR / "demo_assets"
CACHE_DIR = APP_DIR / "caches" / "noise_eval"
REPORT_PATH = APP_DIR / "evals" / "noise_report.json"
MAX_LIVE_CALLS = 80

EXTRA_LINES: list[tuple[str, str, str, list[str]]] = [
    ("kn_bp", "kn-IN", "ಅಪ್ಪಾ, BP 140 by 90 ಇದೆ.", ["140", "90", "bp"]),
    ("kn_time", "kn-IN", "ನಾಳೆ 4:30 PM ಕ್ಕೆ doctor visit ಇದೆ.", ["4", "30", "doctor"]),
    ("kn_med", "kn-IN", "Metformin 500 mg ತಗೊಂಡ್ರಾ?", ["500", "metformin"]),
    ("hi_bp", "hi-IN", "पापा, मेरा BP 130 by 85 है।", ["130", "85", "bp"]),
    ("hi_med", "hi-IN", "रात को 1 गोली Dolo 650 ले लेना।", ["1", "650", "dolo"]),
    ("hi_time", "hi-IN", "रविवार को 7:15 बजे बात करेंगे।", ["7", "15", "sunday"]),
    ("te_bp", "te-IN", "నాన్న, BP 125 by 80 ఉంది.", ["125", "80", "bp"]),
    ("te_med", "te-IN", "ఉదయం 5 ml సిరప్ తీసుకోండి.", ["5", "syrup"]),
    ("ta_med", "ta-IN", "கண்ணா, Ecosprin 75 mg சாப்பிட்டீங்களா?", ["75", "ecosprin"]),
    ("ta_time", "ta-IN", "வெள்ளிக்கிழமை 8:00 மணிக்கு பேசலாம்.", ["8", "00", "friday"]),
]

DEMO_LINES: dict[str, tuple[str, str, list[str]]] = {
    "demo_01_callee_kn": ("kn-IN", "ಹೌದು ಮಗೂ, ಈಗ ತಿಂದೆ. BP ಚೆನ್ನಾಗಿದೆ.", ["ate", "bp"]),
    "demo_02_caller_en": ("en-IN", "Did you take your Dolo 650 after lunch?", ["dolo", "650", "lunch"]),
    "demo_03_caller_en": ("en-IN", "Thatha, Amma said she will bring Metformin tomorrow morning.", ["metformin", "tomorrow"]),
    "demo_04_callee_kn": ("kn-IN", "ಸರಿ ಮಗೂ, ಭಾನುವಾರ ಮತ್ತೆ phone ಮಾಡು.", ["sunday", "call"]),
}


def read_wav_f32(path: Path) -> np.ndarray:
    with wave.open(str(path), "rb") as wf:
        raw = wf.readframes(wf.getnframes())
    return np.frombuffer(raw, dtype=np.int16).astype(np.float32) / 32768.0


def f32_to_pcm16(x: np.ndarray) -> bytes:
    clipped = np.clip(x, -0.99, 0.99)
    return (clipped * 32767.0).astype(np.int16).tobytes()


def make_pink_noise(n: int, rng: np.random.Generator) -> np.ndarray:
    """Ceiling fan: 1/f pink noise."""
    w = rng.standard_normal(n)
    spec = np.fft.rfft(w)
    freqs = np.fft.rfftfreq(n, d=1.0 / RATE)
    scale = 1.0 / np.sqrt(np.maximum(freqs, 20.0))
    y = np.fft.irfft(spec * scale, n=n)
    return (y / (np.std(y) + 1e-8)).astype(np.float32)


def make_traffic_noise(n: int, rng: np.random.Generator) -> np.ndarray:
    """Traffic: low-frequency brown rumble + brief dual-tone horn blip."""
    w = rng.standard_normal(n)
    spec = np.fft.rfft(w)
    freqs = np.fft.rfftfreq(n, d=1.0 / RATE)
    scale = 1.0 / np.maximum(freqs, 35.0)
    y = np.fft.irfft(spec * scale, n=n).astype(np.float32)
    y /= (np.std(y) + 1e-8)
    # Short horn burst (~0.35s) around 40% of clip
    t = np.arange(n, dtype=np.float32) / RATE
    start = int(0.35 * n)
    dur = min(int(0.35 * RATE), n - start)
    if dur > 0:
        ht = t[:dur]
        horn = 0.55 * (np.sin(2 * np.pi * 440 * ht) + 0.7 * np.sin(2 * np.pi * 554 * ht))
        win = np.hanning(dur).astype(np.float32)
        y[start : start + dur] += horn * win
    return (y / (np.std(y) + 1e-8)).astype(np.float32)


def make_cooker_whistle(n: int, rng: np.random.Generator) -> np.ndarray:
    """Indian pressure cooker whistle: two 2.3-2.8 kHz tone bursts + steam hiss."""
    t = np.arange(n, dtype=np.float32) / RATE
    y = 0.18 * rng.standard_normal(n).astype(np.float32)
    for frac in (0.18, 0.58):
        start = int(frac * n)
        dur = min(int(0.55 * RATE), n - start)
        if dur <= 0:
            continue
        bt = t[:dur]
        freq = 2350.0 + 420.0 * np.sin(np.pi * bt / max(bt[-1], 1e-3))
        phase = 2 * np.pi * np.cumsum(freq) / RATE
        burst = np.sin(phase) + 0.25 * np.sin(2 * phase)
        env = np.hanning(dur).astype(np.float32) ** 0.4
        y[start : start + dur] += 1.4 * burst * env
    return (y / (np.std(y) + 1e-8)).astype(np.float32)


def make_tv_babble(n: int, babble_pool: list[np.ndarray], rng: np.random.Generator) -> np.ndarray:
    """TV babble: overlapped reversed/shifted speech clips."""
    y = np.zeros(n, dtype=np.float32)
    for _ in range(2):
        src = babble_pool[int(rng.integers(0, len(babble_pool)))]
        rep = np.tile(src[::-1], (n // len(src)) + 2)
        shift = int(rng.integers(0, max(1, len(src))))
        y += rep[shift : shift + n]
    return (y / (np.std(y) + 1e-8)).astype(np.float32)


def mix_at_snr(speech: np.ndarray, noise: np.ndarray, snr_db: float) -> np.ndarray:
    # Measure active speech power so silence doesn't skew SNR.
    abs_s = np.abs(speech)
    thresh = max(0.01, float(np.percentile(abs_s, 60)))
    active = speech[abs_s >= thresh]
    p_speech = float(np.mean(active * active)) if len(active) else float(np.mean(speech * speech))
    p_noise = float(np.mean(noise * noise)) + 1e-12
    target_p_noise = p_speech / (10.0 ** (snr_db / 10.0))
    gain = np.sqrt(target_p_noise / p_noise)
    return np.clip(speech + noise * gain, -0.99, 0.99).astype(np.float32)


def apply_dsp_prefilter(x: np.ndarray) -> np.ndarray:
    """Lightweight FFT filter: 120 Hz high-pass (fan/traffic) + 2.25-2.9 kHz notch (cooker whistle)."""
    n = len(x)
    spec = np.fft.rfft(x)
    freqs = np.fft.rfftfreq(n, d=1.0 / RATE)
    mask = np.ones_like(freqs, dtype=np.float32)
    # Smooth high-pass below 120 Hz
    hp = freqs < 120.0
    mask[hp] *= (freqs[hp] / 120.0) ** 2
    # Gentle notch across 2250-2900 Hz (attenuate cooker whistle energy by ~18 dB)
    notch = (freqs >= 2250.0) & (freqs <= 2900.0)
    mask[notch] *= 0.14
    y = np.fft.irfft(spec * mask, n=n).astype(np.float32)
    return np.clip(y, -0.99, 0.99)


def score_meaning_auto(expected_keys: list[str], out_text: str, num_ok: bool) -> int:
    """Simple repeatable 1-5 rubric based on key semantic cues + exact digits."""
    low = glossary.normalize_digits(out_text).lower()
    if not low.strip():
        return 1
    if not expected_keys:
        return 4
    hits = sum(1 for k in expected_keys if k.lower() in low)
    ratio = hits / float(len(expected_keys))
    if ratio >= 0.99 and num_ok:
        return 5
    if ratio >= 0.65 and num_ok:
        return 4
    if ratio >= 0.50:
        return 3
    if ratio > 0.0:
        return 2
    return 1


async def ensure_extra_clips(cfg: config.Settings, call_counter: dict) -> dict[str, Path]:
    CACHE_DIR.mkdir(parents=True, exist_ok=True)
    paths: dict[str, Path] = {}
    tts_pool: dict[str, PersistentTTSStream] = {}
    try:
        for cid, lang, text, _keys in EXTRA_LINES:
            p = CACHE_DIR / f"{cid}.wav"
            paths[cid] = p
            if p.is_file():
                continue
            if call_counter["used"] >= MAX_LIVE_CALLS:
                raise RuntimeError("Call budget reached during TTS clip generation")
            tts = tts_pool.get(lang)
            if tts is None:
                tts = PersistentTTSStream(cfg, lang)
                await tts.connect()
                tts_pool[lang] = tts
            buf = bytearray()

            async def _on_chunk(chunk: bytes, _ttfa) -> None:
                buf.extend(chunk)

            call_counter["used"] += 1
            await tts.stream_text(text, _on_chunk, note=f"m17_tts:{cid}")
            with wave.open(str(p), "wb") as wf:
                wf.setnchannels(1)
                wf.setsampwidth(2)
                wf.setframerate(RATE)
                wf.writeframes(bytes(buf))
            await asyncio.sleep(0.35)
    finally:
        for tts in tts_pool.values():
            await tts.close()
    return paths


async def run_stt_once(cfg: config.Settings, pcm_bytes: bytes, lang: str, note: str) -> dict:
    mode = "transcribe" if lang == "en-IN" else "translate"
    stt = PersistentSTTStream(cfg, lang, mode=mode, vad_silence_ms=200)
    finals: list[str] = []
    vad_end_at = None
    first_final_at = None
    silence = b"\x00" * FRAME_BYTES
    try:
        await stt.connect()

        async def reader():
            nonlocal vad_end_at, first_final_at
            async for msg in stt.events():
                ev = msg.get("event")
                now = time.perf_counter()
                if ev == "vad.speech_end":
                    vad_end_at = now
                elif ev == "transcript.final":
                    txt = msg.get("text", "").strip()
                    if txt:
                        if first_final_at is None:
                            first_final_at = now
                        finals.append(txt)
                elif ev == "session.end":
                    break

        rt = asyncio.create_task(reader())
        for off in range(0, len(pcm_bytes), FRAME_BYTES):
            seg = pcm_bytes[off : off + FRAME_BYTES]
            if len(seg) < FRAME_BYTES:
                seg += b"\x00" * (FRAME_BYTES - len(seg))
            await stt.send_audio(seg)
            await asyncio.sleep(0.015)
        eos_at = time.perf_counter()
        for _ in range(55):
            await stt.send_audio(silence)
            await asyncio.sleep(0.015)
        await stt.finish()
        await asyncio.wait_for(rt, timeout=14.0)
    finally:
        stt.flush_usage(note=note)
        await stt.close(note=note)

    out_text = " ".join(finals).strip()
    vad_ms = round((first_final_at - vad_end_at) * 1000) if (first_final_at and vad_end_at) else -1
    eos_ms = round((first_final_at - eos_at) * 1000) if first_final_at else -1
    return {"text": out_text, "vad_to_final_ms": vad_ms, "eos_to_final_ms": eos_ms}


async def main() -> int:
    env_file = APP_DIR.parent / "spikes" / ".env"
    config.load_dotenv(env_file)
    cfg = config.Settings.from_env(env_file)
    assert cfg.sarvam_api_key, "SARVAM_API_KEY not set"

    call_counter = {"used": 0}
    extra_paths = await ensure_extra_clips(cfg, call_counter)
    rng = np.random.default_rng(42)

    all_clips: dict[str, tuple[np.ndarray, str, str, list[str]]] = {}
    for cid, (lang, text, keys) in DEMO_LINES.items():
        all_clips[cid] = (read_wav_f32(DEMO_DIR / f"{cid}.wav"), lang, text, keys)
    for cid, lang, text, keys in EXTRA_LINES:
        all_clips[cid] = (read_wav_f32(extra_paths[cid]), lang, text, keys)

    babble_pool = [all_clips["demo_03_caller_en"][0], all_clips["demo_04_callee_kn"][0]]

    def gen_noise(kind: str, n: int) -> np.ndarray:
        if kind == "ceiling_fan":
            return make_pink_noise(n, rng)
        if kind == "tv_babble":
            return make_tv_babble(n, babble_pool, rng)
        if kind == "cooker_whistle":
            return make_cooker_whistle(n, rng)
        return make_traffic_noise(n, rng)

    noise_types = ("ceiling_fan", "tv_babble", "cooker_whistle", "traffic")
    snrs = (15, 10, 5)

    # Balanced test schedule:
    # - 36 calls: all 4 noise types × 3 SNRs × 3 core clips (EN w/ 650, KN w/ BP, rotating extra Indic)
    # - 12 calls: extra Indic clips (kn/hi/te/ta) across 10 dB and 5 dB
    schedule: list[tuple[str, str, int]] = []
    rot_extras = ["kn_bp", "hi_bp", "te_bp", "ta_med"]
    idx_rot = 0
    for nt in noise_types:
        for snr in snrs:
            schedule.append(("demo_02_caller_en", nt, snr))
            schedule.append(("demo_01_callee_kn", nt, snr))
            schedule.append((rot_extras[idx_rot % len(rot_extras)], nt, snr))
            idx_rot += 1
    extra_check = [
        ("kn_time", "ceiling_fan", 10), ("kn_time", "cooker_whistle", 5),
        ("kn_med", "traffic", 10), ("hi_med", "tv_babble", 10),
        ("hi_med", "cooker_whistle", 5), ("hi_time", "ceiling_fan", 5),
        ("te_med", "traffic", 10), ("te_med", "tv_babble", 5),
        ("ta_time", "ceiling_fan", 10), ("ta_time", "traffic", 5),
        ("demo_03_caller_en", "tv_babble", 5), ("demo_04_callee_kn", "cooker_whistle", 5),
    ]
    schedule.extend(extra_check)

    results = []
    for cid, nt, snr in schedule:
        if call_counter["used"] >= MAX_LIVE_CALLS:
            print("Reached MAX_LIVE_CALLS, stopping schedule")
            break
        speech, lang, src_text, keys = all_clips[cid]
        noise = gen_noise(nt, len(speech))
        mixed = mix_at_snr(speech, noise, float(snr))
        pcm = f32_to_pcm16(mixed)
        call_counter["used"] += 1
        out = await run_stt_once(cfg, pcm, lang, note=f"m17:{cid}:{nt}:{snr}db")
        num_chk = glossary.check_number_preservation(src_text, out["text"])
        has_digits = bool(num_chk.src_digits)
        meaning = score_meaning_auto(keys, out["text"], num_chk.ok if has_digits else True)
        row = {
            "clip": cid, "lang": lang, "noise": nt, "snr_db": snr, "filtered": False,
            "src_text": src_text, "out_text": out["text"],
            "has_digits": has_digits, "num_ok": num_chk.ok,
            "meaning_1_to_5": meaning,
            "vad_to_final_ms": out["vad_to_final_ms"],
            "eos_to_final_ms": out["eos_to_final_ms"],
        }
        results.append(row)
        print(f"[{cid:17s}] {nt:14s} {snr:2d}dB m={meaning}/5 num={num_chk.ok} vad={out['vad_to_final_ms']}ms | {out['text']}")
        await asyncio.sleep(0.5)

    # Phase 3: test lightweight DSP pre-filter (120Hz HPF + 2.25-2.9kHz whistle notch)
    # on up to 10 worst 5 dB runs (strictly within MAX_LIVE_CALLS=80).
    five_db_bad = sorted(
        [r for r in results if r["snr_db"] == 5 and (r["meaning_1_to_5"] <= 4 or (r["has_digits"] and not r["num_ok"]))],
        key=lambda r: (r["meaning_1_to_5"], int(r["num_ok"])),
    )[:10]
    filtered_results = []
    for base_row in five_db_bad:
        if call_counter["used"] >= MAX_LIVE_CALLS:
            break
        cid, nt, snr = base_row["clip"], base_row["noise"], base_row["snr_db"]
        speech, lang, src_text, keys = all_clips[cid]
        # Regenerate same-shaped noise deterministically using clip+noise seed
        srng = np.random.default_rng(abs(hash(f"{cid}:{nt}:{snr}")) % (2**31))
        if nt == "ceiling_fan":
            noise = make_pink_noise(len(speech), srng)
        elif nt == "tv_babble":
            noise = make_tv_babble(len(speech), babble_pool, srng)
        elif nt == "cooker_whistle":
            noise = make_cooker_whistle(len(speech), srng)
        else:
            noise = make_traffic_noise(len(speech), srng)
        mixed = mix_at_snr(speech, noise, float(snr))
        filt = apply_dsp_prefilter(mixed)
        call_counter["used"] += 1
        out = await run_stt_once(cfg, f32_to_pcm16(filt), lang, note=f"m17_filt:{cid}:{nt}:5db")
        num_chk = glossary.check_number_preservation(src_text, out["text"])
        meaning = score_meaning_auto(keys, out["text"], num_chk.ok if bool(num_chk.src_digits) else True)
        frow = {
            "clip": cid, "lang": lang, "noise": nt, "snr_db": snr, "filtered": True,
            "before_meaning": base_row["meaning_1_to_5"], "before_num_ok": base_row["num_ok"],
            "before_text": base_row["out_text"],
            "src_text": src_text, "out_text": out["text"],
            "has_digits": bool(num_chk.src_digits), "num_ok": num_chk.ok,
            "meaning_1_to_5": meaning, "vad_to_final_ms": out["vad_to_final_ms"],
        }
        filtered_results.append(frow)
        print(f"[FILT {cid:12s}] {nt:14s}  5dB m={base_row['meaning_1_to_5']}->{meaning} num={base_row['num_ok']}->{num_chk.ok} | {out['text']}")
        await asyncio.sleep(0.5)

    def _agg(rows: list[dict]) -> dict:
        if not rows:
            return {}
        d_rows = [r for r in rows if r["has_digits"]]
        vads = [r["vad_to_final_ms"] for r in rows if r["vad_to_final_ms"] > 0]
        return {
            "count": len(rows),
            "meaning_mean": round(sum(r["meaning_1_to_5"] for r in rows) / len(rows), 2),
            "num_pct": round(100.0 * sum(int(r["num_ok"]) for r in d_rows) / len(d_rows), 1) if d_rows else 100.0,
            "digit_items": len(d_rows),
            "vad_p50_ms": round(statistics.median(vads), 1) if vads else 0.0,
        }

    summary = {
        "live_calls_used": call_counter["used"],
        "max_live_calls": MAX_LIVE_CALLS,
        "by_snr": {str(s): _agg([r for r in results if r["snr_db"] == s]) for s in snrs},
        "by_noise": {nt: _agg([r for r in results if r["noise"] == nt]) for nt in noise_types},
        "dsp_prefilter_5db": {
            "count": len(filtered_results),
            "before_meaning_mean": round(sum(r["before_meaning"] for r in filtered_results) / len(filtered_results), 2) if filtered_results else 0.0,
            "after_meaning_mean": round(sum(r["meaning_1_to_5"] for r in filtered_results) / len(filtered_results), 2) if filtered_results else 0.0,
            "before_num_pct": round(100.0 * sum(int(r["before_num_ok"]) for r in filtered_results if r["has_digits"]) / max(1, sum(1 for r in filtered_results if r["has_digits"])), 1) if filtered_results else 0.0,
            "after_num_pct": round(100.0 * sum(int(r["num_ok"]) for r in filtered_results if r["has_digits"]) / max(1, sum(1 for r in filtered_results if r["has_digits"])), 1) if filtered_results else 0.0,
        },
        "usage": usage.summarize_usage(cfg.usage_path).format_line(),
    }
    REPORT_PATH.write_text(json.dumps({"summary": summary, "results": results, "filtered_5db": filtered_results}, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print("\n=== NOISE EVAL SUMMARY ===")
    print(json.dumps(summary, indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
