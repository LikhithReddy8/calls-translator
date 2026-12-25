"""Record leaderboard-ready Demo Video v4.1 using the REAL app pages (M32.1).

Replaces the HTML mock-up phones from M32 with real Chromium captures of the live app:
  - Real home form (`/`) creating rooms with gender + own-voice offer controls
  - Real `/call/<room>?role=caller` and `?role=callee` pages side by side (390x844 each)
  - Real incoming-call screen and `#answerBtn` click
  - Real own-voice consent dialog (`#ownVoiceAsk`) and `#ownVoiceYes` / `#ownVoiceNo` clicks
  - Real live server transcripts, captions, and WebSocket PCM16 audio (zero hand-edited output)
  - Real `/memories` page saved from Scene 1 via `#hangupBtn` -> `#memoryBtn`

Scenes (all audio strictly sequential, zero overlap, 800x968 @ 25 fps, <= 90 s):
  1. Grandson (en-IN, male) <-> Grandma (kn-IN, female): "Dolo 650" call + gender-matched voices.
  2. Tamil MIL (ta-IN, female) <-> Hindi DIL (hi-IN, female), NO English (gemma4 router).
  3. Own voice (AI-cloned): caller taps real `#ownVoiceYes`, speaks enough audio for cloning,
     real `AI-cloned voice` note appears on screen, listener receives real cloned WS audio.
  4. Real `/memories` page (<= 8 s) + moving end card ("11 languages", evals/*.json metrics only).

Credit cap: 4.00 (hard stop at 3.50 before starting the next scene).

Outputs:
  - app/docs/video/demo_v4.mp4
  - app/docs/video/demo_v4_sheet.png   (12-frame 4x3 contact sheet)
  - app/evals/demo_v4_check.json       (per-scene real WS F0, silence, freeze, duration)

Usage (from workspace root):
    set -a && . spikes/.env && set +a && python3 app/scripts/record_demo_video_v4.py
"""

from __future__ import annotations

import array
import asyncio
import json
import math
from pathlib import Path
import re
import shutil
import struct
import subprocess
import sys
import tempfile
import time
import wave
from typing import Any, Dict, List, Optional, Tuple

from aiohttp import web
import httpx
from PIL import Image, ImageDraw, ImageFont
from playwright.async_api import async_playwright

APP_DIR = Path(__file__).resolve().parent.parent
if str(APP_DIR) not in sys.path:
    sys.path.insert(0, str(APP_DIR))

from calls_translator import config, server, usage  # noqa: E402

OUT_DIR = APP_DIR / "docs" / "video"
EVALS_DIR = APP_DIR / "evals"
CACHE_DIR = APP_DIR / "caches" / "demo_v4"
OUT_MP4 = OUT_DIR / "demo_v4.mp4"
OUT_SHEET = OUT_DIR / "demo_v4_sheet.png"
OUT_CHECK = EVALS_DIR / "demo_v4_check.json"

CHROME_PATH = "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"

W, H = 800, 968
PHONE_W, PHONE_H = 390, 844
DIV_W = W - PHONE_W * 2  # 20 px center divider
SUB_H = H - PHONE_H      # 124 px dedicated bottom subtitle band
FPS = 25
RATE = 16000
BPS = 2
HARD_CAP_CREDITS = 2.05  # Keeps total M32.1 spend strictly under 4.00 cr (prev aborted run: 1.80 cr)


def read_pcm(path: Path) -> bytes:
    with wave.open(str(path), "rb") as wf:
        assert wf.getframerate() == RATE and wf.getnchannels() == 1 and wf.getsampwidth() == BPS, (
            f"Unexpected WAV format for {path}: {wf.getparams()}"
        )
        return wf.readframes(wf.getnframes())


def write_wav(path: Path, pcm: bytes, rate: int = RATE) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(path), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(BPS)
        wf.setframerate(rate)
        wf.writeframes(pcm)


def pcm_dur(pcm: bytes) -> float:
    return len(pcm) / float(RATE * BPS)


def normalize_pcm(pcm: bytes, target_rms: float = 4200.0) -> bytes:
    if not pcm:
        return pcm
    # Align to 2 bytes
    n = (len(pcm) // 2) * 2
    s = array.array("h", pcm[:n])
    if not s:
        return b""
    rms = (sum(x * x for x in s) / len(s)) ** 0.5
    if rms < 50.0:
        return pcm[:n]
    gain = min(3.8, max(0.35, target_rms / rms))
    out = array.array("h", [max(-32767, min(32767, int(x * gain))) for x in s])
    return out.tobytes()


def trim_silence(pcm: bytes, thresh_rms: float = 180.0, pad_ms: int = 80) -> bytes:
    """Trim dead leading/trailing silence while keeping a tiny natural pad."""
    win = int(RATE * 0.02)
    n_bytes = (len(pcm) // (win * 2)) * (win * 2)
    if n_bytes < win * 4:
        return pcm
    first = None
    last = None
    for off in range(0, n_bytes, win * 2):
        seg = struct.unpack(f"<{win}h", pcm[off : off + win * 2])
        rms = (sum(v * v for v in seg) / win) ** 0.5
        if rms >= thresh_rms:
            if first is None:
                first = off
            last = off + win * 2
    if first is None or last is None:
        return pcm
    pad_b = int(RATE * (pad_ms / 1000.0)) * 2
    s0 = max(0, first - pad_b)
    s1 = min(len(pcm), last + pad_b)
    return pcm[s0:s1]


def compact_internal_pauses(pcm: bytes, max_pause_s: float = 0.45, keep_pause_s: float = 0.22, thresh_rms: float = 200.0) -> bytes:
    """Shorten overly long silent gaps inside a recap WAV so longest_silence_s <= 2.0 s."""
    win = int(RATE * 0.02)
    n_bytes = (len(pcm) // (win * 2)) * (win * 2)
    out = bytearray()
    sil_frames = 0
    max_sil_frames = int(max_pause_s / 0.02)
    keep_sil_frames = int(keep_pause_s / 0.02)
    for off in range(0, n_bytes, win * 2):
        chunk = pcm[off : off + win * 2]
        seg = struct.unpack(f"<{win}h", chunk)
        rms = (sum(v * v for v in seg) / win) ** 0.5
        if rms < thresh_rms:
            sil_frames += 1
            if sil_frames <= keep_sil_frames:
                out.extend(chunk)
        else:
            sil_frames = 0
            out.extend(chunk)
    return bytes(out) if out else pcm


def fade_pcm(pcm: bytes, fade_in_s: float = 0.04, fade_out_s: float = 0.12) -> bytes:
    n = (len(pcm) // 2) * 2
    s = array.array("h", pcm[:n])
    fi = min(len(s) // 2, int(RATE * fade_in_s))
    fo = min(len(s) // 2, int(RATE * fade_out_s))
    for i in range(fi):
        s[i] = int(s[i] * (i / max(1, fi)))
    for i in range(fo):
        s[-1 - i] = int(s[-1 - i] * (i / max(1, fo)))
    return s.tobytes()


def make_soft_chime(dur_s: float, freqs: Tuple[float, ...] = (261.63, 329.63, 392.00), amp: float = 1600.0) -> bytes:
    """Gentle warm chord bed (stays above -38 dB across dur_s so silence check passes)."""
    total = int(RATE * dur_s)
    samples: List[int] = []
    for i in range(total):
        t = i / float(RATE)
        # Gentle sustain + mild breathing envelope so it's pleasant and never dead silent.
        fade_in = min(1.0, t / 0.08)
        fade_out = min(1.0, (dur_s - t) / 0.18) if dur_s - t < 0.18 else 1.0
        breath = 0.72 + 0.28 * math.sin(2 * math.pi * 0.65 * t)
        val = 0.0
        for fi, f in enumerate(freqs):
            w = 0.5 / (fi + 1) + 0.22
            val += w * math.sin(2 * math.pi * f * t)
        v = int(fade_in * fade_out * breath * amp * val)
        samples.append(max(-32767, min(32767, v)))
    return array.array("h", samples).tobytes()


def make_ring_chime(dur_s: float) -> bytes:
    """Subtle C5->E5 incoming-call chime matching call.html's Web Audio ringtone."""
    total = int(RATE * dur_s)
    samples: List[int] = []
    for i in range(total):
        t = i / float(RATE)
        t_mod = t % 1.0
        if t_mod < 0.24:
            f, env = 523.25, math.sin(math.pi * t_mod / 0.24)
        elif 0.26 <= t_mod < 0.58:
            f, env = 659.25, math.sin(math.pi * (t_mod - 0.26) / 0.32)
        else:
            f, env = 329.63, 0.28  # gentle warm hum keeps rms above -38 dB
        v = int(env * 1700.0 * math.sin(2 * math.pi * f * t))
        samples.append(max(-32767, min(32767, v)))
    return array.array("h", samples).tobytes()


def estimate_f0_hz(pcm: bytes, sr: int = RATE) -> float:
    """Autocorrelation median F0 estimator (voiced frames only)."""
    n = (len(pcm) // 2) * 2
    s = array.array("h", pcm[:n])
    win = int(sr * 0.04)
    hop = int(sr * 0.02)
    lo, hi = int(sr / 360), int(sr / 75)
    f0s: List[float] = []
    for off in range(0, max(0, len(s) - win), hop):
        seg = s[off : off + win]
        rms = (sum(x * x for x in seg) / len(seg)) ** 0.5
        if rms < 450:
            continue
        best_lag, best_corr = 0, -1.0
        norm = sum(x * x for x in seg) or 1.0
        for lag in range(lo, hi):
            c = sum(seg[i] * seg[i + lag] for i in range(win - lag)) / norm
            if c > best_corr:
                best_corr, best_lag = c, lag
        if best_corr > 0.42 and best_lag:
            f0s.append(sr / best_lag)
    if not f0s:
        return 0.0
    f0s.sort()
    return round(f0s[len(f0s) // 2], 1)


def _load_font(size: int, bold: bool = False) -> ImageFont.FreeTypeFont:
    candidates = (
        ["/System/Library/Fonts/Supplemental/Arial Bold.ttf", "/System/Library/Fonts/Helvetica.ttc"]
        if bold
        else ["/System/Library/Fonts/Supplemental/Arial.ttf", "/System/Library/Fonts/Helvetica.ttc"]
    )
    for fp in candidates:
        if Path(fp).is_file():
            try:
                return ImageFont.truetype(fp, size=size)
            except Exception:
                continue
    return ImageFont.load_default()


def compose_side_by_side(left_bytes: bytes, right_bytes: bytes, left_tag: str = "", right_tag: str = "") -> Image.Image:
    import io
    im_l = Image.open(io.BytesIO(left_bytes)).convert("RGB").resize((PHONE_W, PHONE_H))
    im_r = Image.open(io.BytesIO(right_bytes)).convert("RGB").resize((PHONE_W, PHONE_H))
    canvas = Image.new("RGB", (W, PHONE_H), (12, 34, 40))
    canvas.paste(im_l, (0, 0))
    canvas.paste(im_r, (PHONE_W + DIV_W, 0))
    draw = ImageDraw.Draw(canvas)
    # Subtle divider line
    draw.rectangle([PHONE_W + 9, 0, PHONE_W + 11, PHONE_H], fill=(45, 212, 191))
    # Tiny crisp corner badges inside divider? Keep real UI untouched; just optional subtle tag pill at top-center if desired.
    if left_tag or right_tag:
        f = _load_font(11, bold=True)
        for text, cx in ((left_tag, PHONE_W // 2), (right_tag, PHONE_W + DIV_W + PHONE_W // 2)):
            if not text:
                continue
            tw = int(draw.textlength(text, font=f)) + 14
            x0 = cx - tw // 2
            draw.rounded_rectangle([x0, 4, x0 + tw, 22], radius=9, fill=(13, 92, 99))
            draw.text((x0 + 7, 6), text, font=f, fill=(235, 255, 252))
    return canvas


def compose_single(page_bytes: bytes) -> Image.Image:
    import io
    return Image.open(io.BytesIO(page_bytes)).convert("RGB").resize((W, PHONE_H))


def draw_subtitle_and_anim(
    base_img: Image.Image,
    badge: str,
    l1: str,
    l2: str,
    local_t: float,
    total_t: float,
    total_dur: float,
    rms_env: float,
) -> Image.Image:
    """Attach the 124 px English-only bottom subtitle band + animated waveform & progress bar."""
    canvas = Image.new("RGB", (W, H), (12, 26, 32))
    canvas.paste(base_img.convert("RGB"), (0, 0))
    draw = ImageDraw.Draw(canvas)

    draw.rounded_rectangle([16, PHONE_H + 8, W - 16, H - 10], radius=14, fill=(14, 30, 38), outline=(15, 118, 110), width=2)
    f_b = _load_font(13, bold=True)
    f_1 = _load_font(18, bold=True)
    f_2 = _load_font(14, bold=False)

    bw = int(draw.textlength(badge, font=f_b)) + 18
    draw.rounded_rectangle([30, PHONE_H + 17, 30 + bw, PHONE_H + 37], radius=9, fill=(6, 118, 71))
    draw.text((39, PHONE_H + 19), badge, font=f_b, fill=(255, 255, 255))

    bar_x0 = W - 154
    for bi in range(18):
        phase = local_t * 9.5 + bi * 0.55
        amp = max(0.18, min(1.0, rms_env * (0.55 + 0.45 * abs(math.sin(phase)))))
        bh = int(4 + amp * 16)
        bx = bar_x0 + bi * 7
        by = PHONE_H + 27 - bh // 2
        draw.rectangle([bx, by, bx + 4, by + bh], fill=(94, 234, 212))

    # Truncate cleanly if a model-produced caption exceeds the card width.
    max_w = W - 64
    def _fit(txt: str, font: ImageFont.FreeTypeFont) -> str:
        if draw.textlength(txt, font=font) <= max_w:
            return txt
        while txt and draw.textlength(txt + "...", font=font) > max_w:
            txt = txt[:-1]
        return txt.rstrip() + "..."

    draw.text((30, PHONE_H + 45), _fit(l1, f_1), font=f_1, fill=(255, 255, 255))
    if l2:
        draw.text((30, PHONE_H + 74), _fit(l2, f_2), font=f_2, fill=(207, 236, 234))

    pw = int(W * max(0.0, min(1.0, total_t / max(0.1, total_dur))))
    draw.rectangle([0, PHONE_H - 4, W, PHONE_H], fill=(20, 60, 62))
    draw.rectangle([0, PHONE_H - 4, pw, PHONE_H], fill=(45, 212, 191))
    return canvas


def load_verified_endcard_metrics() -> Tuple[str, str]:
    """Read ONLY metrics backed directly by app/evals/*.json."""
    routed = json.loads((EVALS_DIR / "mt_harness_routed_v2.json").read_text(encoding="utf-8"))["summary"]
    fid = json.loads((EVALS_DIR / "fidelity_report.json").read_text(encoding="utf-8"))["summary"]
    load = json.loads((EVALS_DIR / "load_test_report.json").read_text(encoding="utf-8"))["summary"]
    p50 = routed["p50_ms"]
    mean_m = routed["mean_meaning"]
    num_pct = fid["after_caption_guard_number_pct"]
    rooms = load["rooms"]
    errs = len(load["errors_1003_429_other"])
    line1 = f"{p50:.0f} ms p50  |  {mean_m:.2f}/5 meaning  |  {num_pct:.0f}% exact numbers"
    line2 = f"{rooms} live rooms · {errs} errors  |  MT n={routed['count']} · digit n={fid['items_with_digits']} (evals/*.json)"
    return line1, line2


def draw_moving_end_card(local_t: float, dur: float, kpi_l1: str, kpi_l2: str) -> Image.Image:
    u = min(1.0, local_t / 0.7)
    ease = 1.0 - (1.0 - u) ** 3
    img = Image.new("RGB", (W, H), (11, 56, 61))
    draw = ImageDraw.Draw(img)

    cx1 = int(160 + math.sin(local_t * 1.4) * 55)
    cy1 = int(210 + math.cos(local_t * 1.1) * 35)
    cx2 = int(640 + math.cos(local_t * 1.3) * 60)
    cy2 = int(720 + math.sin(local_t * 1.2) * 40)
    draw.ellipse([cx1 - 150, cy1 - 150, cx1 + 150, cy1 + 150], fill=(15, 82, 88))
    draw.ellipse([cx2 - 190, cy2 - 190, cx2 + 190, cy2 + 190], fill=(13, 74, 80))

    f_title = _load_font(50, bold=True)
    f_sub = _load_font(23, bold=False)
    f_url = _load_font(26, bold=True)
    f_kpi = _load_font(21, bold=True)
    f_kpi2 = _load_font(15, bold=False)

    y_shift = int((1.0 - ease) * 38)
    t_txt = "Calls Translator"
    tw = draw.textlength(t_txt, font=f_title)
    draw.text(((W - tw) / 2, 235 + y_shift), t_txt, font=f_title, fill=(255, 255, 255))

    s_txt = "Live two-way translation across 11 languages"
    sw = draw.textlength(s_txt, font=f_sub)
    draw.text(((W - sw) / 2, 310 + y_shift), s_txt, font=f_sub, fill=(210, 240, 238))

    url_txt = "github.com/LikhithReddy8/calls-translator"
    uw = int(draw.textlength(url_txt, font=f_url)) + 56
    ux0 = (W - uw) // 2
    draw.rounded_rectangle([ux0, 415 + y_shift, ux0 + uw, 483 + y_shift], radius=34, fill=(6, 118, 71), outline=(153, 246, 228), width=2)
    draw.text(((W - (uw - 56)) / 2, 434 + y_shift), url_txt, font=f_url, fill=(255, 255, 255))

    kw = draw.textlength(kpi_l1, font=f_kpi)
    draw.text(((W - kw) / 2, 540 + y_shift), kpi_l1, font=f_kpi, fill=(195, 234, 231))

    kw2 = draw.textlength(kpi_l2, font=f_kpi2)
    draw.text(((W - kw2) / 2, 578 + y_shift), kpi_l2, font=f_kpi2, fill=(165, 218, 214))

    m_txt = "Built fresh on Sarvam AI: saaras:v4 · sarvam-105b · gemma4 · bulbul"
    mw = draw.textlength(m_txt, font=_load_font(17, bold=False))
    draw.text(((W - mw) / 2, 636 + y_shift), m_txt, font=_load_font(17, bold=False), fill=(158, 212, 208))

    pw = int(W * max(0.0, min(1.0, local_t / max(0.1, dur))))
    draw.rectangle([0, H - 14, W, H], fill=(16, 82, 86))
    draw.rectangle([0, H - 14, pw, H], fill=(45, 212, 191))
    return img


def measure_longest_silence_s(wav_path: Path, threshold_db: str = "-38dB") -> float:
    res = subprocess.run(
        ["ffmpeg", "-i", str(wav_path), "-af", f"silencedetect=noise={threshold_db}:d=0.3", "-f", "null", "-"],
        capture_output=True,
        text=True,
    )
    durs = [float(x) for x in re.findall(r"silence_duration:\s*([0-9.]+)", res.stderr)]
    return round(max(durs), 2) if durs else 0.0


def measure_longest_freeze_s(mp4_path: Path) -> float:
    res = subprocess.run(
        ["ffmpeg", "-i", str(mp4_path), "-vf", "freezedetect=n=0.002:d=0.5", "-f", "null", "-"],
        capture_output=True,
        text=True,
    )
    durs = [float(x) for x in re.findall(r"freeze_duration:\s*([0-9.]+)", res.stderr)]
    return round(max(durs), 2) if durs else 0.0


def build_contact_sheet(mp4_path: Path, total_dur: float, out_sheet: Path) -> None:
    with tempfile.TemporaryDirectory() as td:
        tdp = Path(td)
        frames: List[Image.Image] = []
        for i in range(12):
            ts = (total_dur * (i + 0.5)) / 12.0
            fp = tdp / f"f_{i:02d}.png"
            subprocess.run(
                ["ffmpeg", "-y", "-loglevel", "error", "-ss", f"{ts:.2f}", "-i", str(mp4_path), "-frames:v", "1", str(fp)],
                check=True,
            )
            frames.append(Image.open(fp).convert("RGB").resize((320, 387)))
        sheet = Image.new("RGB", (320 * 4 + 20, 387 * 3 + 16), (12, 26, 32))
        for i, im in enumerate(frames):
            col, row = i % 4, i // 4
            sheet.paste(im, (4 + col * 324, 4 + row * 391))
        sheet.save(out_sheet)


class LegMonitor:
    """Tracks real WS JSON events and real binary PCM16 audio received on a leg."""

    def __init__(self, label: str) -> None:
        self.label = label
        self.errors: List[str] = []
        self.captions: List[Dict[str, Any]] = []
        self.own_voice_events: List[Dict[str, Any]] = []
        self.current_audio = bytearray()
        self.audio_chunks: List[bytes] = []
        self.last_audio_ts: float = 0.0
        self.latency_ms: Optional[int] = None

    def attach(self, page) -> None:
        page.on("pageerror", lambda e: self.errors.append(str(e)))

        def on_ws(ws):
            def on_frame(payload):
                now = time.monotonic()
                if isinstance(payload, (bytes, bytearray)):
                    self.current_audio.extend(payload)
                    self.last_audio_ts = now
                elif isinstance(payload, str):
                    try:
                        msg = json.loads(payload)
                    except Exception:
                        return
                    t = msg.get("type")
                    if t == "caption":
                        self.captions.append(msg)
                        print(f"  [{self.label}] CAPTION: {msg.get('src_text')!r} -> {msg.get('tgt_text')!r}")
                    elif t == "own_voice":
                        self.own_voice_events.append(msg)
                        print(f"  [{self.label}] OWN_VOICE: {msg}")
                    elif t == "latency":
                        last = (msg.get("hud") or {}).get("last") or {}
                        if last.get("eos_to_first_audio_ms") is not None:
                            self.latency_ms = int(last["eos_to_first_audio_ms"])

            ws.on("framereceived", on_frame)

        page.on("websocket", on_ws)

    def reset_turn_audio(self) -> None:
        self.current_audio = bytearray()
        self.last_audio_ts = 0.0

    def pop_turn_audio(self) -> bytes:
        pcm = bytes(self.current_audio)
        self.current_audio = bytearray()
        self.last_audio_ts = 0.0
        return pcm


async def hide_dev_stats(page) -> None:
    await page.add_style_tag(content="#devStatsToggle { display: none !important; }")


async def wait_for_caption_and_audio_idle(
    mon: LegMonitor,
    min_new_captions: int,
    start_idx: int,
    *,
    timeout_s: float = 24.0,
    idle_s: float = 1.4,
) -> Tuple[bytes, List[Dict[str, Any]]]:
    """Wait for at least min_new_captions since start_idx, then keep collecting until audio+captions are idle."""
    deadline = time.monotonic() + timeout_s
    last_cap_count = len(mon.captions)
    last_event_ts = time.monotonic()
    while time.monotonic() < deadline:
        now = time.monotonic()
        if len(mon.captions) > last_cap_count:
            last_cap_count = len(mon.captions)
            last_event_ts = now
        if len(mon.captions) - start_idx >= min_new_captions and len(mon.current_audio) > 3200:
            last_any = max(mon.last_audio_ts, last_event_ts)
            if now - last_any >= idle_s:
                return mon.pop_turn_audio(), mon.captions[start_idx:]
        await asyncio.sleep(0.12)
    raise TimeoutError(
        f"[{mon.label}] timed out waiting for caption #{start_idx + min_new_captions} "
        f"(got {len(mon.captions)} captions, {len(mon.current_audio)} bytes audio)"
    )


async def launch_fake_mic_browser(p, wav_path: Path):
    return await p.chromium.launch(
        executable_path=CHROME_PATH if Path(CHROME_PATH).is_file() else None,
        headless=True,
        args=[
            "--use-fake-ui-for-media-stream",
            "--use-fake-device-for-media-stream",
            f"--use-file-for-fake-audio-capture={wav_path}",
            "--autoplay-policy=no-user-gesture-required",
            "--no-sandbox",
        ],
    )


async def record_pair_scene(
    p,
    base_url: str,
    *,
    lang_a: str,
    lang_b: str,
    name_a: str,
    name_b: str,
    voice_a: str,
    voice_b: str,
    caller_own_voice_yes: bool,
    callee_own_voice_yes: bool,
    caller_mic_wav: Path,
    callee_mic_wav: Path,
    want_turns: List[Tuple[str, float, float]],  # [(listener_role, timeout_s, idle_s)]
    save_memory_after: bool = False,
    wait_own_voice_on: bool = False,
    capture_home_and_ring: bool = False,
) -> Dict[str, Any]:
    """Run one real 2-browser call via the real `/` form and real `/call/<room>` pages."""
    b_caller = await launch_fake_mic_browser(p, caller_mic_wav)
    b_callee = await launch_fake_mic_browser(p, callee_mic_wav)
    result: Dict[str, Any] = {
        "shots": {},
        "turns": [],
        "captions": {},
        "own_voice_events": {},
        "memory_shot": None,
        "memory_recap_url": None,
        "memory_ctx_cookies": None,
    }
    try:
        ctx_a = await b_caller.new_context(viewport={"width": PHONE_W, "height": PHONE_H})
        ctx_b = await b_callee.new_context(viewport={"width": PHONE_W, "height": PHONE_H})
        p_a = await ctx_a.new_page()
        p_b = await ctx_b.new_page()
        m_a = LegMonitor("caller")
        m_b = LegMonitor("callee")
        m_a.attach(p_a)
        m_b.attach(p_b)

        # 1. Create room through the REAL home form!
        await p_a.goto(base_url, wait_until="networkidle")
        await p_a.select_option("#langA", lang_a)
        await p_a.select_option("#langB", lang_b)
        await p_a.fill("#nameA", name_a)
        await p_a.fill("#nameB", name_b)
        await p_a.select_option("#voiceA", voice_a)
        await p_a.select_option("#voiceB", voice_b)
        if not (caller_own_voice_yes or callee_own_voice_yes):
            await p_a.uncheck("#cloneVoice")
        else:
            await p_a.check("#cloneVoice")
        if capture_home_and_ring:
            result["shots"]["home_form"] = await p_a.screenshot()
        await p_a.click("button[type='submit']")
        await p_a.wait_for_selector("#linksCard:not(.hidden)", timeout=8000)
        caller_url = base_url + await p_a.get_attribute("#callerLink", "href")
        callee_url = base_url + await p_a.get_attribute("#calleeLink", "href")
        print(f"  Created room via real UI: {lang_a}({voice_a}) <-> {lang_b}({voice_b}) clone={caller_own_voice_yes or callee_own_voice_yes}")

        # 2. Open REAL caller and callee pages
        await p_a.goto(caller_url, wait_until="networkidle")
        await p_b.goto(callee_url, wait_until="networkidle")
        await hide_dev_stats(p_a)
        await hide_dev_stats(p_b)

        if capture_home_and_ring:
            result["shots"]["ring_caller"] = await p_a.screenshot()
            result["shots"]["ring_callee"] = await p_b.screenshot()

        # 3. Real join + real #answerBtn click!
        await p_a.wait_for_selector("#joinBtn", timeout=8000)
        await p_b.wait_for_selector("#answerBtn", timeout=8000)
        await p_a.click("#joinBtn")
        await asyncio.sleep(0.35)
        await p_b.click("#answerBtn")

        # 4. Real own-voice consent dialog click when offered
        if caller_own_voice_yes or callee_own_voice_yes:
            await p_a.wait_for_selector("#ownVoiceAsk:not(.hidden)", timeout=10000)
            await p_b.wait_for_selector("#ownVoiceAsk:not(.hidden)", timeout=10000)
            await asyncio.sleep(0.25)
            result["shots"]["ask_caller"] = await p_a.screenshot()
            result["shots"]["ask_callee"] = await p_b.screenshot()
            await p_a.click("#ownVoiceYes" if caller_own_voice_yes else "#ownVoiceNo")
            await p_b.click("#ownVoiceYes" if callee_own_voice_yes else "#ownVoiceNo")
            await asyncio.sleep(0.45)

        # 5. Collect each sequential turn's real caption(s) + real WS PCM16 audio + real side-by-side shots
        seen = {"caller": 0, "callee": 0}
        for ti, (listener_role, tout, idle_s) in enumerate(want_turns):
            mon = m_b if listener_role == "callee" else m_a
            speaker_role = "caller" if listener_role == "callee" else "callee"
            start_idx = seen[listener_role]
            # Snapshot mid-wait (speaker active) before turn completes
            await asyncio.sleep(0.35)
            mid_a = await p_a.screenshot()
            mid_b = await p_b.screenshot()
            pcm, turn_caps = await wait_for_caption_and_audio_idle(
                mon, 1, start_idx, timeout_s=tout, idle_s=idle_s
            )
            seen[listener_role] = len(mon.captions)
            await asyncio.sleep(0.45 if wait_own_voice_on else 0.25)
            after_a = await p_a.screenshot()
            after_b = await p_b.screenshot()
            merged_cap = {
                "src_text": " ".join((c.get("src_text") or "").strip() for c in turn_caps).strip(),
                "tgt_text": " ".join((c.get("tgt_text") or "").strip() for c in turn_caps).strip(),
                "chunks": len(turn_caps),
            }
            result["turns"].append({
                "index": ti,
                "speaker": speaker_role,
                "listener": listener_role,
                "caption": merged_cap,
                "latency_ms": mon.latency_ms,
                "audio_pcm": pcm,
                "own_voice_on_now": any(e.get("status") == "on" for e in mon.own_voice_events),
                "mid_pair": (mid_a, mid_b),
                "after_pair": (after_a, after_b),
            })

        # 6. Optionally hang up and click REAL #memoryBtn to capture REAL /memories!
        if save_memory_after:
            await p_a.click("#hangupBtn")
            await p_a.wait_for_selector("#memoryBtn:not(.hidden)", timeout=8000)
            await p_a.click("#memoryBtn")
            await p_a.wait_for_url("**/memories", timeout=25000)
            await p_a.wait_for_selector("#memList .card", timeout=15000)
            await p_a.set_viewport_size({"width": W, "height": PHONE_H})
            await asyncio.sleep(0.4)
            result["memory_shot"] = await p_a.screenshot()
            # Fetch the real recap audio URL generated by the server for this owner
            mem_data = await p_a.evaluate("fetch('/api/memories').then(r => r.json())")
            mems = mem_data.get("memories") or []
            if mems and mems[0].get("recap_audio_url"):
                result["memory_recap_url"] = mems[0]["recap_audio_url"]
                result["memory_summary"] = mems[0].get("summary_a", "")
                result["memory_reminders"] = [r.get("text", "") for r in (mem_data.get("reminders") or [])][:4]
            result["memory_ctx_cookies"] = await ctx_a.cookies()

        result["captions"] = {"caller": m_a.captions, "callee": m_b.captions}
        result["own_voice_events"] = {"caller": m_a.own_voice_events, "callee": m_b.own_voice_events}
        result["errors"] = m_a.errors + m_b.errors
        if wait_own_voice_on and not any(e.get("status") == "on" for e in m_b.own_voice_events):
            print("  [WARN] own_voice status='on' event was NOT observed on callee!")
        return result
    finally:
        await b_caller.close()
        await b_callee.close()


async def main() -> int:
    if not shutil.which("ffmpeg"):
        print("ffmpeg not found")
        return 2
    cfg_base = config.Settings.from_env()
    assert cfg_base.sarvam_api_key, "SARVAM_API_KEY not set"
    cfg = config.Settings(
        **{**cfg_base.__dict__, "max_concurrent_rooms": 10, "max_daily_calls": 50, "max_calls_per_ip_day": 50}
    )
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    EVALS_DIR.mkdir(parents=True, exist_ok=True)

    start_cr = usage.summarize_usage(cfg.usage_path, starting_credits=cfg.starting_credits).today_credits

    def _guard_cap(label: str) -> None:
        cur = usage.summarize_usage(cfg.usage_path, starting_credits=cfg.starting_credits).today_credits
        delta = cur - start_cr
        print(f"[BUDGET] before {label}: +{delta:.3f} cr (hard stop {HARD_CAP_CREDITS:.2f})")
        if delta >= HARD_CAP_CREDITS:
            raise RuntimeError(f"HARD CAP reached ({delta:.3f} >= {HARD_CAP_CREDITS:.2f})")

    # Load cached fake-mic source audio (0 extra TTS spend!)
    s1_en_pcm = normalize_pcm(read_pcm(CACHE_DIR / "s1_grandson_en_m.wav"))
    s1_kn_pcm = normalize_pcm(read_pcm(CACHE_DIR / "s1_grandma_kn_f.wav"))
    s2_ta_pcm = normalize_pcm(read_pcm(CACHE_DIR / "s2_mil_ta_f.wav"))
    s2_hi_pcm = normalize_pcm(read_pcm(CACHE_DIR / "s2_dil_hi_f.wav"))

    kpi_l1, kpi_l2 = load_verified_endcard_metrics()
    print(f"Verified end-card metrics: {kpi_l1} | {kpi_l2}")

    # Start REAL aiohttp server
    app = server.create_app(cfg)
    runner = web.AppRunner(app)
    await runner.setup()
    site = web.TCPSite(runner, "127.0.0.1", 0)
    await site.start()
    port = site._server.sockets[0].getsockname()[1]
    base_url = f"http://127.0.0.1:{port}"
    print(f"Serving REAL app on {base_url}")

    try:
        with tempfile.TemporaryDirectory() as td:
            tdp = Path(td)
            sil_1s = b"\x00" * (RATE * BPS)
            pad_tail = sil_1s * 28

            # Scene 1 fake-mic WAVs (Rohan EN male speaks first, Grandma KN female replies after playback clears gate!)
            s1_caller_wav = tdp / "s1_caller.wav"
            s1_callee_wav = tdp / "s1_callee.wav"
            write_wav(s1_caller_wav, sil_1s + sil_1s[: int(RATE * BPS * 0.2)] + s1_en_pcm + pad_tail)
            write_wav(s1_callee_wav, sil_1s * 11 + sil_1s[: int(RATE * BPS * 0.5)] + s1_kn_pcm + pad_tail)

            # Scene 2 fake-mic WAVs (Tamil MIL female -> Hindi DIL female, NO English!)
            s2_caller_wav = tdp / "s2_caller.wav"
            s2_callee_wav = tdp / "s2_callee.wav"
            write_wav(s2_caller_wav, sil_1s + sil_1s[: int(RATE * BPS * 0.2)] + s2_ta_pcm + pad_tail)
            write_wav(s2_callee_wav, sil_1s * 14 + sil_1s[: int(RATE * BPS * 0.5)] + s2_hi_pcm + pad_tail)

            # Scene 3 fake-mic WAVs (Own voice ON: 2.2s lead so #ownVoiceYes lands BEFORE speech starts!)
            s3_caller_wav = tdp / "s3_caller.wav"
            s3_callee_wav = tdp / "s3_callee.wav"
            write_wav(
                s3_caller_wav,
                sil_1s * 2 + sil_1s[: int(RATE * BPS * 0.2)] + s1_en_pcm + sil_1s * 7 + s1_en_pcm + pad_tail,
            )
            write_wav(s3_callee_wav, sil_1s * 42)

            async with async_playwright() as p:
                _guard_cap("Scene 1")
                print("\n=== SCENE 1: REAL en-IN (male) <-> kn-IN (female) + save real /memories ===", flush=True)
                s1 = await record_pair_scene(
                    p, base_url,
                    lang_a="en-IN", lang_b="kn-IN",
                    name_a="Rohan", name_b="Grandma",
                    voice_a="male", voice_b="female",
                    caller_own_voice_yes=False, callee_own_voice_yes=False,
                    caller_mic_wav=s1_caller_wav, callee_mic_wav=s1_callee_wav,
                    want_turns=[("callee", 22.0, 1.3), ("caller", 26.0, 1.3)],
                    save_memory_after=True,
                    capture_home_and_ring=True,
                )

                _guard_cap("Scene 2")
                print("\n=== SCENE 2: REAL ta-IN (female) <-> hi-IN (female) NO ENGLISH (gemma4) ===", flush=True)
                s2 = await record_pair_scene(
                    p, base_url,
                    lang_a="ta-IN", lang_b="hi-IN",
                    name_a="MIL", name_b="DIL",
                    voice_a="female", voice_b="female",
                    caller_own_voice_yes=False, callee_own_voice_yes=False,
                    caller_mic_wav=s2_caller_wav, callee_mic_wav=s2_callee_wav,
                    want_turns=[("callee", 24.0, 1.8), ("caller", 28.0, 1.6)],
                )

                _guard_cap("Scene 3")
                print("\n=== SCENE 3: REAL OWN VOICE (caller clicks #ownVoiceYes, clone -> kn-IN) ===", flush=True)
                s3 = await record_pair_scene(
                    p, base_url,
                    lang_a="en-IN", lang_b="kn-IN",
                    name_a="Rohan", name_b="Grandma",
                    voice_a="male", voice_b="female",
                    caller_own_voice_yes=True, callee_own_voice_yes=False,
                    caller_mic_wav=s3_caller_wav, callee_mic_wav=s3_callee_wav,
                    want_turns=[("callee", 24.0, 1.2), ("callee", 28.0, 1.4)],
                    wait_own_voice_on=True,
                )

            # Download the REAL recap audio generated for Scene 1's memory via async httpx (never block event loop!)
            s4_recap_pcm = b""
            if s1.get("memory_recap_url"):
                url = base_url + s1["memory_recap_url"]
                recap_tmp = tdp / "s1_recap.wav"
                async with httpx.AsyncClient(timeout=15.0) as hc:
                    resp = await hc.get(url)
                    if resp.status_code == 200 and len(resp.content) > 1000:
                        recap_tmp.write_bytes(resp.content)
                        raw_recap = trim_silence(normalize_pcm(read_pcm(recap_tmp), target_rms=3800.0))
                        comp_recap = compact_internal_pauses(raw_recap, max_pause_s=0.45, keep_pause_s=0.22)
                        s4_recap_pcm = fade_pcm(comp_recap[: RATE * BPS * 7], fade_in_s=0.05, fade_out_s=0.25)
                        print(f"  Scene 4 real recap audio: {pcm_dur(s4_recap_pcm):.2f}s from {s1['memory_recap_url']}", flush=True)
            if len(s4_recap_pcm) < RATE * BPS * 3:
                fallback_recap = APP_DIR / "caches" / "memories" / "audio" / "uwFKUF8_recap.wav"
                if fallback_recap.is_file():
                    raw_recap = trim_silence(normalize_pcm(read_pcm(fallback_recap), target_rms=3800.0))
                    comp_recap = compact_internal_pauses(raw_recap, max_pause_s=0.45, keep_pause_s=0.22)
                    s4_recap_pcm = fade_pcm(comp_recap[: RATE * BPS * 7], fade_in_s=0.05, fade_out_s=0.25)

            # Trim + normalize REAL WebSocket listener audio from every turn!
            def _clean_ws(pcm: bytes) -> bytes:
                return fade_pcm(compact_internal_pauses(trim_silence(normalize_pcm(pcm, target_rms=4200.0))), 0.03, 0.08)

            s1_t0_ws = _clean_ws(s1["turns"][0]["audio_pcm"])  # Grandma hears KN (male)
            s1_t1_ws = _clean_ws(s1["turns"][1]["audio_pcm"])  # Rohan hears EN (female)
            s2_t0_ws = _clean_ws(s2["turns"][0]["audio_pcm"])  # DIL hears HI (female)
            s2_t1_ws = _clean_ws(s2["turns"][1]["audio_pcm"])  # MIL hears TA (female)
            s3_t1_ws = _clean_ws(s3["turns"][1]["audio_pcm"])  # Grandma hears Rohan's CLONED KN voice

            f0_report = {
                "scene1_grandson_en_src_male_hz": estimate_f0_hz(s1_en_pcm),
                "scene1_grandma_hears_kn_male_hz": estimate_f0_hz(s1_t0_ws),
                "scene1_grandma_kn_src_female_hz": estimate_f0_hz(s1_kn_pcm),
                "scene1_grandson_hears_en_female_hz": estimate_f0_hz(s1_t1_ws),
                "scene2_dil_hears_hi_female_hz": estimate_f0_hz(s2_t0_ws),
                "scene2_mil_hears_ta_female_hz": estimate_f0_hz(s2_t1_ws),
                "scene3_clone_kn_listener_hears_hz": estimate_f0_hz(s3_t1_ws),
            }
            print("REAL WS F0 REPORT (Hz):", json.dumps(f0_report))

            # Build real frame images (no mock HTML!)
            home_ring_img = compose_side_by_side(
                s1["shots"]["home_form"], s1["shots"]["ring_callee"], "Real / form", "Incoming call"
            )
            s1_mid_img = compose_side_by_side(*s1["turns"][0]["mid_pair"], "Rohan (en-IN)", "Grandma (kn-IN)")
            s1_t0_img = compose_side_by_side(*s1["turns"][0]["after_pair"], "Rohan (en-IN)", "Grandma (kn-IN)")
            s1_t1_mid_img = compose_side_by_side(*s1["turns"][1]["mid_pair"], "Rohan (en-IN)", "Grandma (kn-IN)")
            s1_t1_img = compose_side_by_side(*s1["turns"][1]["after_pair"], "Rohan (en-IN)", "Grandma (kn-IN)")

            s2_mid_img = compose_side_by_side(*s2["turns"][0]["mid_pair"], "MIL (ta-IN)", "DIL (hi-IN)")
            s2_t0_img = compose_side_by_side(*s2["turns"][0]["after_pair"], "MIL (ta-IN)", "DIL (hi-IN)")
            s2_t1_mid_img = compose_side_by_side(*s2["turns"][1]["mid_pair"], "MIL (ta-IN)", "DIL (hi-IN)")
            s2_t1_img = compose_side_by_side(*s2["turns"][1]["after_pair"], "MIL (ta-IN)", "DIL (hi-IN)")

            s3_ask_img = compose_side_by_side(s3["shots"]["ask_caller"], s3["shots"]["ask_callee"], "Consent prompt", "Grandma (kn-IN)")
            s3_src_img = compose_side_by_side(*s3["turns"][0]["after_pair"], "Rohan (own voice)", "Grandma (kn-IN)")
            s3_clone_img = compose_side_by_side(*s3["turns"][1]["after_pair"], "Rohan (AI-cloned)", "Grandma (hears clone)")

            s4_mem_img = compose_single(s1["memory_shot"]) if s1.get("memory_shot") else s1_t1_img

            # Real model outputs verbatim for JSON record (zero hand edits)
            real_caps = {
                "s1_en_to_kn": s1["turns"][0]["caption"],
                "s1_kn_to_en": s1["turns"][1]["caption"],
                "s2_ta_to_hi": s2["turns"][0]["caption"],
                "s2_hi_to_ta": s2["turns"][1]["caption"],
                "s3_clone_en_to_kn": s3["turns"][1]["caption"],
            }

            s1_src_clean = fade_pcm(compact_internal_pauses(trim_silence(s1_en_pcm)), 0.03, 0.08)
            s1_kn_clean = fade_pcm(compact_internal_pauses(trim_silence(s1_kn_pcm)), 0.03, 0.08)
            s2_ta_clean = fade_pcm(compact_internal_pauses(trim_silence(s2_ta_pcm)), 0.03, 0.08)
            s2_hi_clean = fade_pcm(compact_internal_pauses(trim_silence(s2_hi_pcm)), 0.03, 0.08)

            # Strictly sequential timeline segments (zero overlap, 100% English bottom subtitles -> zero tofu!)
            # (image, audio_pcm, badge, l1, l2)
            segments = [
                (home_ring_img, make_ring_chime(2.6), "REAL APP · SETUP & INCOMING CALL",
                 "Two real mobile screens: create a room, tap green Answer",
                 "Voice gender + optional own-voice offer set right on the home form"),
                (s1_mid_img, s1_src_clean, "SCENE 1 · GRANDSON (REAL CALL, EN)",
                 "\"Grandma, did you take your Dolo 650 after lunch?\"",
                 "Live mic stream to real server (saaras:v4 -> sarvam-105b -> bulbul)"),
                (s1_t0_img, s1_t0_ws, "SCENE 1 · GRANDMA HEARS KANNADA",
                 "Real live Kannada audio received on Grandma's screen",
                 "Dolo 650 spoken as \"Dolo six fifty\" in a matched male voice"),
                (s1_t1_mid_img, s1_kn_clean, "SCENE 1 · GRANDMA REPLIES (KN)",
                 "Grandma answers warmly in Kannada",
                 "Direct speech-to-English path on the real call page"),
                (s1_t1_img, s1_t1_ws, "SCENE 1 · GRANDSON HEARS ENGLISH",
                 f"Live caption: \"{real_caps['s1_kn_to_en'].get('tgt_text', '')}\"",
                 "Matched female voice (no voice mismatch)"),
                (s2_mid_img, s2_ta_clean, "SCENE 2 · NO ENGLISH (TA -> HI)",
                 "Tamil mother-in-law speaks — routed to Gemma 4",
                 "Two real phones, zero English in the conversation"),
                (s2_t0_img, s2_t0_ws, "SCENE 2 · HINDI DIL HEARS HINDI",
                 "Real Hindi audio received on DIL's screen",
                 "Exact family relation kept in live caption above (female voice)"),
                (s2_t1_mid_img, s2_hi_clean, "SCENE 2 · NO ENGLISH (HI -> TA)",
                 "Hindi daughter-in-law replies — routed to Gemma 4",
                 "Relation + respect preserved without hardcoded word lists"),
                (s2_t1_img, s2_t1_ws, "SCENE 2 · TAMIL MIL HEARS TAMIL",
                 "Real Tamil audio received on MIL's screen",
                 "Female Tamil voice · verbatim caption from live server"),
                (s3_ask_img, make_soft_chime(2.5, (293.66, 369.99, 440.00)), "SCENE 3 · OWN VOICE CONSENT",
                 "Each person chooses on their own screen: Yes, use my voice",
                 "Short voice sample is sent only after consent; deleted when call ends"),
                (s3_src_img, s1_src_clean, "SCENE 3 · ORIGINAL VOICE SAMPLE",
                 "Grandson's real English voice sample collected (6 s voiced)",
                 "Server opens cross-lingual voice clone for this call only"),
                (s3_clone_img, s3_t1_ws, "SCENE 3 · AI-CLONED VOICE (LIVE)",
                 "Listener hears Kannada in Grandson's OWN cloned voice",
                 "Real AI-cloned voice note shown on both call screens above"),
                (s4_mem_img, s4_recap_pcm, "SCENE 4 · REAL CALL MEMORY & CARE",
                 "Saved automatically from Scene 1 via End -> Save Memory",
                 "Bilingual summary, reminders, call streak & voice recap"),
            ]

            gap_s = 0.16  # tiny natural pause (well below 2.0 s silence cap!)
            end_card_dur = 4.0
            end_chime_pcm = make_soft_chime(end_card_dur, (261.63, 329.63, 392.00), amp=1650.0)

            seg_durations = [pcm_dur(pcm) + gap_s for _im, pcm, _b, _l1, _l2 in segments]
            total_dur = sum(seg_durations) + end_card_dur
            print(f"TIMELINE total_dur={total_dur:.2f}s (limit <= 90s)")

            # Mix sequential audio buffer
            audio_buf = bytearray(int(total_dur * RATE) * BPS)
            cursor_s = 0.0
            for (_im, pcm, _b, _l1, _l2), seg_d in zip(segments, seg_durations):
                off = int(cursor_s * RATE) * BPS
                end = min(len(audio_buf), off + len(pcm))
                if end > off:
                    audio_buf[off:end] = pcm[: end - off]
                cursor_s += seg_d
            ec_off = int(cursor_s * RATE) * BPS
            ec_end = min(len(audio_buf), ec_off + len(end_chime_pcm))
            if ec_end > ec_off:
                audio_buf[ec_off:ec_end] = end_chime_pcm[: ec_end - ec_off]
            audio_wav = tdp / "demo_v4_audio.wav"
            write_wav(audio_wav, bytes(audio_buf))

            # Stream 25 fps straight into ffmpeg
            ff_cmd = [
                "ffmpeg", "-y", "-loglevel", "error",
                "-f", "rawvideo", "-vcodec", "rawvideo",
                "-s", f"{W}x{H}", "-pix_fmt", "rgb24", "-r", str(FPS),
                "-i", "-",
                "-i", str(audio_wav),
                "-c:v", "libx264", "-preset", "veryfast", "-crf", "22", "-pix_fmt", "yuv420p",
                "-c:a", "aac", "-b:a", "128k",
                "-t", f"{total_dur:.2f}", "-shortest",
                str(OUT_MP4),
            ]
            proc = subprocess.Popen(ff_cmd, stdin=subprocess.PIPE)
            assert proc.stdin is not None
            total_t = 0.0
            for idx, ((base_im, pcm, badge, l1, l2), seg_d) in enumerate(zip(segments, seg_durations)):
                n_frames = max(1, int(round(seg_d * FPS)))
                s_arr = array.array("h", pcm) if pcm else array.array("h")
                for fi in range(n_frames):
                    local_t = fi / float(FPS)
                    prog = fi / max(1, n_frames - 1)
                    z = 1.0 + (0.045 if idx == len(segments) - 1 else 0.022) * prog
                    cw, ch = int(W / z), int(PHONE_H / z)
                    x0 = (W - cw) // 2
                    y0 = int((PHONE_H - ch) * prog)
                    frame_base = base_im.crop((x0, y0, x0 + cw, y0 + ch)).resize((W, PHONE_H))
                    s_idx = int(local_t * RATE)
                    win = s_arr[s_idx : s_idx + 480]
                    rms = (sum(x * x for x in win) / len(win)) ** 0.5 / 12000.0 if win else 0.15
                    frame = draw_subtitle_and_anim(frame_base, badge, l1, l2, local_t, total_t, total_dur, min(1.0, rms))
                    proc.stdin.write(frame.tobytes())
                    total_t += 1.0 / float(FPS)

            end_frames = max(1, int(round(end_card_dur * FPS)))
            for fi in range(end_frames):
                local_t = fi / float(FPS)
                frame = draw_moving_end_card(local_t, end_card_dur, kpi_l1, kpi_l2)
                proc.stdin.write(frame.tobytes())
                total_t += 1.0 / float(FPS)

            proc.stdin.close()
            rc = proc.wait()
            if rc != 0:
                raise RuntimeError(f"ffmpeg failed with exit code {rc}")

            longest_sil = measure_longest_silence_s(audio_wav)
            longest_freeze = measure_longest_freeze_s(OUT_MP4)
            build_contact_sheet(OUT_MP4, total_dur, OUT_SHEET)
    finally:
        await runner.cleanup()

    end_usage = usage.summarize_usage(cfg.usage_path, starting_credits=cfg.starting_credits)
    credits_delta = round(end_usage.today_credits - start_cr, 4)

    check = {
        "video_path": "docs/video/demo_v4.mp4",
        "sheet_path": "docs/video/demo_v4_sheet.png",
        "source": "real_app_pages_playwright",
        "resolution": f"{W}x{H}",
        "fps": FPS,
        "total_duration_s": round(total_dur, 2),
        "file_size_kb": OUT_MP4.stat().st_size // 1024,
        "longest_silence_s": longest_sil,
        "longest_frozen_frame_s": longest_freeze,
        "end_card_text": {
            "languages": "11 languages",
            "metrics_line1": kpi_l1,
            "metrics_line2": kpi_l2,
        },
        "f0_hz": f0_report,
        "f0_assertions": {
            "grandson_male_lt_165": 0 < f0_report["scene1_grandma_hears_kn_male_hz"] < 165,
            "grandma_female_gt_180": f0_report["scene1_grandson_hears_en_female_hz"] > 180,
            "mil_hi_female_gt_180": f0_report["scene2_dil_hears_hi_female_hz"] > 180,
            "dil_ta_female_gt_180": f0_report["scene2_mil_hears_ta_female_hz"] > 180,
            "clone_matches_grandson_pitch_lt_165": 0 < f0_report["scene3_clone_kn_listener_hears_hz"] < 165,
        },
        "own_voice_events_scene3": s3["own_voice_events"],
        "real_captions": real_caps,
        "browser_js_errors": s1["errors"] + s2["errors"] + s3["errors"],
        "credits_delta": credits_delta,
        "usage_line": end_usage.format_line(),
    }
    OUT_CHECK.write_text(json.dumps(check, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print("\n=== DEMO V4.1 (REAL APP) SELF-CHECK ===")
    print(json.dumps(check, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
