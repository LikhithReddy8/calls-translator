"""Generate multilingual WebVTT subtitle tracks (en/kn/hi/te/ta) + mux mov_text MP4 (M26).

Translates the 7 subtitle cues of `docs/video/demo_draft.mp4` (59.0 s) using Sarvam's
`sarvam-105b-conversations` in ONE batched call per target language (4 live calls total!).
Saves:
  - docs/video/subs/demo.{en,kn,hi,te,ta}.vtt
  - docs/video/demo_multilang.mp4  (copy of demo_draft.mp4 with 5 embedded mov_text tracks)

Usage (from workspace root):
    set -a && . spikes/.env && set +a && python3 app/scripts/generate_video_subs.py
"""

from __future__ import annotations

import asyncio
import json
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Dict, List, Tuple

import httpx

APP_DIR = Path(__file__).resolve().parent.parent
if str(APP_DIR) not in sys.path:
    sys.path.insert(0, str(APP_DIR))

from calls_translator import config, usage  # noqa: E402
from calls_translator.glossary import find_foreign_indic_chars, transliterate_foreign_indic  # noqa: E402
from calls_translator.sarvam_client import CHAT_URL, FAST_LLM_MODEL  # noqa: E402

VIDEO_DIR = APP_DIR / "docs" / "video"
SUBS_DIR = VIDEO_DIR / "subs"
SRC_MP4 = VIDEO_DIR / "demo_draft.mp4"
OUT_MP4 = VIDEO_DIR / "demo_multilang.mp4"

# Exact cue timings matching scripts/record_demo_video.py (59.0 s video v3).
CUES_EN: List[Tuple[float, float, str]] = [
    (0.0, 2.9, "1. Incoming Call: Elder-first screen in Kannada (0 English). Huge green Answer & red Decline buttons."),
    (2.9, 7.1, "1. Answered: Cached one-line Kannada greeting plays (0 extra API calls on repeat)."),
    (7.1, 15.6, "2. Number Guard — Caller (en->kn): \"Did you take your Dolo 650 after lunch?\" 650 preserved verbatim."),
    (15.6, 23.6, "2. Direct Path — Callee (kn->en): \"Yes child, I just ate, BP is good.\" Sub-second saaras:v4."),
    (23.6, 33.6, "3. Dose & Kinship — Caller (en->kn): \"...bring Metformin this evening.\" Medicine & kinship kept intact."),
    (33.6, 43.0, "2. Live Turn 4 — Callee (kn->en): \"Okay child, call again on Sunday.\" Promise saved for reminders."),
    (43.0, 59.0, "4. Call Memory & Recap: Bilingual card, extracted care reminders, and voice recap (Sarvam's latest TTS model)."),
]

TARGET_LANGS = [
    ("kn", "kn-IN", "Kannada", "ಕನ್ನಡ", "kan"),
    ("hi", "hi-IN", "Hindi", "हिन्दी", "hin"),
    ("te", "te-IN", "Telugu", "తెలుగు", "tel"),
    ("ta", "ta-IN", "Tamil", "தமிழ்", "tam"),
]


def fmt_vtt_ts(sec: float) -> str:
    ms_total = max(0, int(round(sec * 1000)))
    hh, rem = divmod(ms_total, 3600000)
    mm, rem = divmod(rem, 60000)
    ss, ms = divmod(rem, 1000)
    return f"{hh:02d}:{mm:02d}:{ss:02d}.{ms:03d}"


def fmt_srt_ts(sec: float) -> str:
    return fmt_vtt_ts(sec).replace(".", ",")


def write_vtt(path: Path, cues: List[Tuple[float, float, str]]) -> None:
    lines = ["WEBVTT", ""]
    for i, (s0, s1, text) in enumerate(cues, start=1):
        lines.append(str(i))
        lines.append(f"{fmt_vtt_ts(s0)} --> {fmt_vtt_ts(s1)}")
        lines.append(text.strip())
        lines.append("")
    path.write_text("\n".join(lines), encoding="utf-8")


def write_srt(path: Path, cues: List[Tuple[float, float, str]]) -> None:
    lines = []
    for i, (s0, s1, text) in enumerate(cues, start=1):
        lines.append(str(i))
        lines.append(f"{fmt_srt_ts(s0)} --> {fmt_srt_ts(s1)}")
        lines.append(text.strip())
        lines.append("")
    path.write_text("\n".join(lines), encoding="utf-8")


def parse_numbered_lines(raw: str, expected: int) -> List[str]:
    parsed: Dict[int, str] = {}
    for line in raw.splitlines():
        m = re.match(r"^\s*(?:\[(\d+)\]|(\d+)[.):\-])\s*(.+?)\s*$", line)
        if m:
            idx = int(m.group(1) or m.group(2))
            if 1 <= idx <= expected and idx not in parsed:
                parsed[idx] = m.group(3).strip()
    if len(parsed) == expected:
        return [parsed[i] for i in range(1, expected + 1)]
    # Fallback: try JSON array if model returned JSON.
    cleaned = raw.strip()
    if cleaned.startswith("```"):
        cleaned = re.sub(r"^```[a-z]*\s*|\s*```$", "", cleaned, flags=re.IGNORECASE | re.DOTALL).strip()
    try:
        arr = json.loads(cleaned)
        if isinstance(arr, list) and len(arr) == expected:
            return [str(x).strip() for x in arr]
    except Exception:
        pass
    raise ValueError(f"Expected {expected} translated lines, got {len(parsed)}:\n{raw}")


async def translate_batch(
    client: httpx.AsyncClient,
    cfg: config.Settings,
    lang_code: str,
    lang_name: str,
    lines: List[str],
) -> List[str]:
    numbered = "\n".join(f"[{i}] {t}" for i, t in enumerate(lines, start=1))
    sys_prompt = (
        f"You are a concise subtitle translator from English into natural, warm, colloquial {lang_name} ({lang_code}). "
        f"Translate EVERY numbered line [1]..[{len(lines)}] into pure {lang_name} script only. "
        "Keep digits (650, 0, 1, 2, 3, 4), product/medicine names (Dolo 650, Metformin, BP, saaras:v4, API), "
        "and NEVER mix in another Indian script. Return ONLY the numbered lines [1]..[N], nothing else."
    )
    payload = {
        "model": FAST_LLM_MODEL,
        "temperature": 0.1,
        "max_tokens": 900,
        "messages": [
            {"role": "system", "content": sys_prompt},
            {"role": "user", "content": numbered},
        ],
    }
    resp = await client.post(
        CHAT_URL,
        headers={
            "api-subscription-key": cfg.sarvam_api_key,
            "Content-Type": "application/json",
        },
        json=payload,
    )
    resp.raise_for_status()
    data = resp.json()
    content = (data.get("choices") or [{}])[0].get("message", {}).get("content", "")
    tok = data.get("usage") or {}
    usage.record_usage(
        "llm",
        FAST_LLM_MODEL,
        input_tokens=int(tok.get("prompt_tokens") or max(1, len(numbered) // 4)),
        output_tokens=int(tok.get("completion_tokens") or max(1, len(content) // 4)),
        note=f"m26_subs:{lang_code}",
        path=cfg.usage_path,
    )
    out_lines = parse_numbered_lines(content, len(lines))
    cleaned_lines: List[str] = []
    for ln in out_lines:
        foreign = find_foreign_indic_chars(ln, lang_code)
        if foreign:
            ln = transliterate_foreign_indic(ln, lang_code)
        cleaned_lines.append(ln)
    return cleaned_lines


def mux_multilang_mp4(all_cues: Dict[str, List[Tuple[float, float, str]]]) -> None:
    if not shutil.which("ffmpeg"):
        raise RuntimeError("ffmpeg not found")
    with tempfile.TemporaryDirectory() as td:
        tdp = Path(td)
        cmd = ["ffmpeg", "-y", "-loglevel", "error", "-i", str(SRC_MP4)]
        meta_args: List[str] = []
        map_args: List[str] = ["-map", "0:v", "-map", "0:a"]
        tracks = [("en", "English", "eng")] + [(s, name, iso3) for s, _code, name, _nat, iso3 in TARGET_LANGS]
        for idx, (short, title, iso3) in enumerate(tracks):
            srt_p = tdp / f"demo.{short}.srt"
            write_srt(srt_p, all_cues[short])
            cmd.extend(["-i", str(srt_p)])
            map_args.extend(["-map", f"{idx + 1}:0"])
            disp = "default" if short == "en" else "0"
            meta_args.extend([
                f"-metadata:s:s:{idx}", f"language={iso3}",
                f"-metadata:s:s:{idx}", f"title={title}",
                f"-disposition:s:{idx}", disp,
            ])
        cmd.extend([
            *map_args,
            "-c:v", "copy",
            "-c:a", "copy",
            "-c:s", "mov_text",
            *meta_args,
            str(OUT_MP4),
        ])
        subprocess.run(cmd, check=True)


async def main() -> int:
    force = "--force" in sys.argv
    cfg = config.Settings.from_env()
    SUBS_DIR.mkdir(parents=True, exist_ok=True)
    all_cues: Dict[str, List[Tuple[float, float, str]]] = {"en": CUES_EN}
    write_vtt(SUBS_DIR / "demo.en.vtt", CUES_EN)
    print(f"[SUB] en: wrote {SUBS_DIR / 'demo.en.vtt'} (7 cues)")

    src_lines = [t for _, _, t in CUES_EN]
    live_calls = 0
    async with httpx.AsyncClient(timeout=30.0) as client:
        for short, lang_code, lang_name, _native, _iso3 in TARGET_LANGS:
            vtt_path = SUBS_DIR / f"demo.{short}.vtt"
            if vtt_path.is_file() and not force:
                # Re-parse existing VTT cues so muxing works offline too.
                raw = vtt_path.read_text(encoding="utf-8")
                blocks = [b.strip() for b in raw.split("\n\n") if "-->" in b]
                if len(blocks) == len(CUES_EN):
                    reused = []
                    for (s0, s1, _), blk in zip(CUES_EN, blocks):
                        txt = "\n".join(blk.splitlines()[2:]).strip()
                        reused.append((s0, s1, txt))
                    all_cues[short] = reused
                    print(f"[SUB] {short}: CACHE ({vtt_path.name})")
                    continue
            assert cfg.sarvam_api_key, "SARVAM_API_KEY not set"
            tr_lines = await translate_batch(client, cfg, lang_code, lang_name, src_lines)
            live_calls += 1
            cues = [(s0, s1, tx) for (s0, s1, _), tx in zip(CUES_EN, tr_lines)]
            write_vtt(vtt_path, cues)
            all_cues[short] = cues
            print(f"[SUB] {short}: LIVE -> {vtt_path.name} ({len(cues)} cues) sample={tr_lines[2]!r}")

    mux_multilang_mp4(all_cues)
    print(f"MUXED {OUT_MP4} ({OUT_MP4.stat().st_size // 1024} KB, 5 mov_text tracks) live_calls={live_calls}")
    print("[USAGE]", usage.summarize_usage(cfg.usage_path, starting_credits=cfg.starting_credits).format_line())
    return 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
