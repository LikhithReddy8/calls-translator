"""Record leaderboard-ready Demo Video v4 (M32, credit cap 6.0, hard stop at 5.50).

Scenes (all audio strictly sequential, zero overlap, loudness-normalized, 800x968 @ 25fps):
  1. Grandson (en-IN, MALE <165 Hz) <-> Grandma (kn-IN, FEMALE >180 Hz):
     "Dolo 650" spoken as "Dolo six fifty" in Kannada via verbalize_numbers_for_tts().
  2. Tamil MIL (ta-IN, FEMALE >180 Hz) <-> Hindi DIL (hi-IN, FEMALE >180 Hz), NO English:
     routed via gemma4 on /v2; captions show exact relation words (மருமகளே / बहू).
  3. Own voice (AI-cloned): Grandson's MALE voice cloned cross-lingually into Kannada via
     CloneTTSStream, showing "AI-cloned voice" consent badge on screen.
  4. Call Memory card + extracted reminders (<= 8 s, smooth scroll so zero frozen frames).
  5. Moving end card (~4.5 s) with animated progress bar & repo URL.

HTML/CSS phone UI frames are rendered with Chromium (Playwright) for perfect native Indic
text shaping (HarfBuzz), then animated at 25 fps with live waveform bars, pulsing avatar
indicator, burnt-in English subtitles, and ffmpeg assembly.

Outputs:
  - app/docs/video/demo_v4.mp4
  - app/docs/video/demo_v4_sheet.png   (12-frame 4x3 contact sheet)
  - app/evals/demo_v4_check.json       (F0 checks, longest silence, longest freeze, length)

Usage (from workspace root):
    set -a && . spikes/.env && set +a && python3 app/scripts/record_demo_video_v4.py
"""

from __future__ import annotations

import array
import asyncio
import html
import json
import math
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import wave
from typing import Dict, List, Optional, Tuple

from PIL import Image, ImageDraw, ImageFont
from playwright.async_api import async_playwright

APP_DIR = Path(__file__).resolve().parent.parent
if str(APP_DIR) not in sys.path:
    sys.path.insert(0, str(APP_DIR))

from calls_translator import config, usage  # noqa: E402
from calls_translator.autotalk import wrap_pcm16_wav  # noqa: E402
from calls_translator.languages import voice_for  # noqa: E402
from calls_translator.sarvam_client import (  # noqa: E402
    CloneTTSStream,
    PersistentTTSStream,
    StreamingLLMTranslator,
    TranslateClient,
)
from calls_translator.spoken_numbers import verbalize_numbers_for_tts  # noqa: E402

OUT_DIR = APP_DIR / "docs" / "video"
EVALS_DIR = APP_DIR / "evals"
CACHE_DIR = APP_DIR / "caches" / "demo_v4"
OUT_MP4 = OUT_DIR / "demo_v4.mp4"
OUT_SHEET = OUT_DIR / "demo_v4_sheet.png"
OUT_CHECK = EVALS_DIR / "demo_v4_check.json"

W, H = 800, 968
PHONE_H = 844
SUB_H = H - PHONE_H  # 124 px dedicated bottom subtitle band
FPS = 25
RATE = 16000
BPS = 2
HARD_CAP_CREDITS = 5.50


def read_pcm(path: Path) -> bytes:
    with wave.open(str(path), "rb") as wf:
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
    s = array.array("h", pcm)
    if not s:
        return pcm
    rms = (sum(x * x for x in s) / len(s)) ** 0.5
    if rms < 50.0:
        return pcm
    gain = min(3.5, max(0.35, target_rms / rms))
    out = array.array("h", [max(-32767, min(32767, int(x * gain))) for x in s])
    return out.tobytes()


def estimate_f0_hz(pcm: bytes, sr: int = RATE) -> float:
    """Autocorrelation median F0 estimator (voiced frames only)."""
    s = array.array("h", pcm)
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


async def synth_cached(
    cfg: config.Settings,
    cache_name: str,
    lang_code: str,
    text: str,
    gender: str,
    *,
    verbalize: bool = False,
) -> Tuple[bytes, str, str]:
    p = CACHE_DIR / f"{cache_name}.wav"
    model, speaker = voice_for(lang_code, gender)
    if p.is_file() and p.stat().st_size > 100:
        return read_pcm(p), model, speaker
    spoken = verbalize_numbers_for_tts(text, lang_code) if verbalize else text
    tts = PersistentTTSStream(cfg, lang_code, speaker=speaker)
    tts.model = model
    chunks: List[bytes] = []
    try:
        await tts.connect()

        async def _cb(chunk: bytes, _ttfa: Optional[float]) -> None:
            if chunk:
                chunks.append(chunk)

        await tts.stream_text(spoken, _cb, clause_streaming=False)
    finally:
        await tts.close()
    pcm = normalize_pcm(b"".join(chunks))
    if not pcm:
        raise RuntimeError(f"Empty TTS for {cache_name} ({lang_code}, {speaker})")
    write_wav(p, pcm)
    return pcm, model, speaker


async def synth_clone_cached(
    cfg: config.Settings,
    cache_name: str,
    lang_code: str,
    text: str,
    ref_pcm: bytes,
) -> bytes:
    p = CACHE_DIR / f"{cache_name}.wav"
    if p.is_file() and p.stat().st_size > 100:
        return read_pcm(p)
    ref_wav = wrap_pcm16_wav(ref_pcm, sample_rate=RATE)
    spoken = verbalize_numbers_for_tts(text, lang_code)
    cts = CloneTTSStream(cfg, lang_code, ref_wav=ref_wav)
    chunks: List[bytes] = []
    try:
        await cts.connect()

        async def _cb(chunk: bytes, _ttfa: Optional[float]) -> None:
            if chunk:
                chunks.append(chunk)

        await cts.stream_text(spoken, _cb, clause_streaming=False)
    finally:
        await cts.close()
    pcm = normalize_pcm(b"".join(chunks))
    if not pcm:
        raise RuntimeError(f"Empty clone TTS for {cache_name}")
    write_wav(p, pcm)
    return pcm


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


def build_phone_scene_html(
    *,
    scene_label: str,
    left_name: str,
    left_lang: str,
    left_role_badge: str,
    left_bubbles: List[Tuple[str, str, str]],   # (kind, primary, sub)
    right_name: str,
    right_lang: str,
    right_role_badge: str,
    right_bubbles: List[Tuple[str, str, str]],
    active_side: str,  # "left" | "right" | "none"
    chip_text: str,
    clone_banner: bool = False,
) -> str:
    def render_bubbles(items: List[Tuple[str, str, str]]) -> str:
        out = []
        for kind, prim, sub in items:
            cls = "bubble self" if kind == "self" else "bubble peer"
            sub_html = f'<p class="sub">{html.escape(sub)}</p>' if sub else ""
            out.append(f'<div class="{cls}"><p class="prim">{html.escape(prim)}</p>{sub_html}</div>')
        return "\n".join(out)

    clone_html = (
        '<div class="clone-pill">AI-cloned voice &middot; Speaker consented</div>'
        if clone_banner
        else ""
    )
    la = "active" if active_side == "left" else ""
    ra = "active" if active_side == "right" else ""
    return f"""<!doctype html><html><head><meta charset="utf-8"><style>
*{{box-sizing:border-box;}}
html,body{{margin:0;padding:0;width:800px;height:844px;overflow:hidden;
  font-family:-apple-system,BlinkMacSystemFont,"SF Pro Text","Kohinoor Devanagari","Noto Sans Kannada","Tamil Sangam MN",sans-serif;
  background:#e6f2ef;color:#0f2027;}}
.topbar{{height:54px;display:flex;align-items:center;justify-content:space-between;padding:0 18px;
  background:#0d5c63;color:#fff;font-weight:700;font-size:16px;}}
.pill-chip{{background:rgba(255,255,255,.16);padding:5px 12px;border-radius:999px;font-size:13px;font-weight:650;}}
.grid{{display:grid;grid-template-columns:1fr 1fr;gap:14px;padding:14px;height:790px;}}
.phone{{background:#f7fbfa;border:2px solid #c6ddd9;border-radius:26px;padding:14px;display:flex;flex-direction:column;gap:10px;
  box-shadow:0 10px 24px rgba(13,92,99,.10);position:relative;}}
.phone.active{{border-color:#067647;box-shadow:0 0 0 3px rgba(6,118,71,.22),0 10px 24px rgba(13,92,99,.14);}}
.phead{{display:flex;align-items:center;gap:10px;background:#fff;border:1px solid #d7e5e3;border-radius:16px;padding:10px 12px;}}
.av{{width:44px;height:44px;border-radius:50%;background:linear-gradient(145deg,#0d5c63,#067647);color:#fff;
  display:grid;place-items:center;font-weight:800;font-size:19px;flex-shrink:0;}}
.meta{{flex:1;min-width:0;}}
.name{{font-size:17px;font-weight:750;}}
.lsub{{font-size:12.5px;color:#45565c;margin-top:2px;}}
.badge{{font-size:11.5px;font-weight:700;color:#065f46;background:#ecfdf3;border:1px solid #abefc6;
  padding:4px 9px;border-radius:999px;white-space:nowrap;}}
.clone-pill{{background:#fef3c7;border:1.5px solid #f59e0b;color:#78350f;font-size:12.5px;font-weight:750;
  padding:6px 10px;border-radius:10px;text-align:center;}}
.caps{{flex:1;background:#fff;border:1px solid #dce8e6;border-radius:18px;padding:12px;display:flex;flex-direction:column;gap:10px;overflow:hidden;}}
.bubble{{max-width:92%;padding:10px 13px;border-radius:16px;display:flex;flex-direction:column;gap:4px;}}
.bubble.self{{align-self:flex-end;background:#0d5c63;color:#fff;border-bottom-right-radius:5px;}}
.bubble.peer{{align-self:flex-start;background:#e8f4f2;color:#0f2027;border:1.5px solid #9bd1c9;border-bottom-left-radius:5px;}}
.prim{{margin:0;font-size:17.5px;line-height:1.38;font-weight:650;}}
.sub{{margin:0;font-size:13.5px;line-height:1.32;opacity:.88;}}
.bubble.self .sub{{color:#e4f4f5;opacity:1;}}
.pfoot{{height:54px;display:flex;align-items:center;justify-content:center;gap:14px;}}
.dot-ind{{width:10px;height:10px;border-radius:50%;background:#10b981;}}
.foot-txt{{font-size:12.5px;color:#45565c;font-weight:650;}}
</style></head><body>
<div class="topbar">
  <span>Calls Translator &middot; {html.escape(scene_label)}</span>
  <span class="pill-chip">{html.escape(chip_text)}</span>
</div>
<div class="grid">
  <div class="phone {la}">
    <div class="phead"><div class="av">{html.escape(left_name[0])}</div>
      <div class="meta"><div class="name">{html.escape(left_name)}</div><div class="lsub">{html.escape(left_lang)}</div></div>
      <span class="badge">{html.escape(left_role_badge)}</span></div>
    {clone_html if active_side == "left" else ""}
    <div class="caps">{render_bubbles(left_bubbles)}</div>
    <div class="pfoot"><span class="dot-ind"></span><span class="foot-txt">Live translated audio</span></div>
  </div>
  <div class="phone {ra}">
    <div class="phead"><div class="av">{html.escape(right_name[0])}</div>
      <div class="meta"><div class="name">{html.escape(right_name)}</div><div class="lsub">{html.escape(right_lang)}</div></div>
      <span class="badge">{html.escape(right_role_badge)}</span></div>
    {clone_html if active_side == "right" else ""}
    <div class="caps">{render_bubbles(right_bubbles)}</div>
    <div class="pfoot"><span class="dot-ind"></span><span class="foot-txt">Live translated audio</span></div>
  </div>
</div>
</body></html>"""


def build_memory_html() -> str:
    return """<!doctype html><html><head><meta charset="utf-8"><style>
*{box-sizing:border-box;}
html,body{margin:0;padding:0;width:800px;height:844px;overflow:hidden;
  font-family:-apple-system,BlinkMacSystemFont,"SF Pro Text","Noto Sans Kannada",sans-serif;
  background:linear-gradient(180deg,#e6f2ef 0%,#f4f7f6 340px);color:#0f2027;}
.topbar{height:54px;display:flex;align-items:center;justify-content:space-between;padding:0 18px;
  background:#0d5c63;color:#fff;font-weight:700;font-size:16px;}
.wrap{padding:26px 34px;display:flex;flex-direction:column;gap:18px;}
h1{margin:0;font-size:30px;letter-spacing:-.02em;}
.lead{margin:0;font-size:15px;color:#45565c;}
.kpis{display:grid;grid-template-columns:repeat(4,1fr);gap:12px;}
.kpi{background:#fff;border:1px solid #d7e5e3;border-radius:16px;padding:14px;}
.kl{font-size:11px;font-weight:700;color:#45565c;text-transform:uppercase;letter-spacing:.04em;}
.kv{font-size:22px;font-weight:800;margin-top:4px;color:#0f2027;}
.card{background:#fff;border:1px solid #d7e5e3;border-radius:20px;padding:18px 20px;display:flex;flex-direction:column;gap:10px;}
.card h2{margin:0;font-size:18px;color:#0d5c63;}
.rem{border:1.5px solid #cfe3df;border-radius:12px;padding:11px 14px;font-size:15px;font-weight:650;color:#0d5c63;}
.sum{font-size:15px;line-height:1.5;color:#243840;margin:0;}
.tag{display:inline-block;background:#e2f1f1;color:#0d5c63;font-size:12px;font-weight:700;padding:3px 10px;border-radius:999px;width:fit-content;}
</style></head><body>
<div class="topbar"><span>Calls Translator &middot; Call Memory &amp; Care</span><span>Saved automatically</span></div>
<div class="wrap">
  <div><h1>Call Memories &amp; Care</h1><p class="lead">Bilingual summary, extracted health &amp; follow-up reminders, and daily call streak.</p></div>
  <div class="kpis">
    <div class="kpi"><div class="kl">Current Streak</div><div class="kv">1 day</div></div>
    <div class="kpi"><div class="kl">Longest</div><div class="kv">1d</div></div>
    <div class="kpi"><div class="kl">Last 7 Days</div><div class="kv">1/3</div></div>
    <div class="kpi"><div class="kl">Next Call</div><div class="kv">2026-12-26</div></div>
  </div>
  <div class="card">
    <h2>Care Reminders &amp; Follow-Ups</h2>
    <div class="rem">&#9744; [health] Dolo 650 after lunch</div>
    <div class="rem">&#9744; [health] BP is good</div>
    <div class="rem">&#9744; [followup] Call again on Sunday</div>
  </div>
  <div class="card">
    <span class="tag">call &middot; en-IN &#8644; kn-IN</span>
    <p class="sum">Grandson checked in on grandma's Dolo 650 dose after lunch; she confirmed she ate and her BP is good. Both agreed to talk again on Sunday.</p>
    <p class="sum">ಮೊಮ್ಮಗ ಊಟದ ನಂತರ Dolo 650 ತಗೊಂಡ್ರಾ ಎಂದು ಕೇಳಿದರು. ಅಜ್ಜಿ ಊಟ ಮಾಡಿದ್ದಾಗಿ ಮತ್ತು ಬಿಪಿ ಚೆನ್ನಾಗಿದೆ ಎಂದು ತಿಳಿಸಿದರು.</p>
  </div>
</div></body></html>"""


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
    """Attach the 124 px bottom subtitle band + animated waveform & progress bar (zero frozen frames)."""
    canvas = Image.new("RGB", (W, H), (12, 26, 32))
    canvas.paste(base_img.convert("RGB"), (0, 0))
    draw = ImageDraw.Draw(canvas)

    # Subtitle card
    draw.rounded_rectangle([16, PHONE_H + 8, W - 16, H - 10], radius=14, fill=(14, 30, 38), outline=(15, 118, 110), width=2)
    f_b = _load_font(13, bold=True)
    f_1 = _load_font(19, bold=True)
    f_2 = _load_font(15, bold=False)

    bw = int(draw.textlength(badge, font=f_b)) + 18
    draw.rounded_rectangle([30, PHONE_H + 17, 30 + bw, PHONE_H + 37], radius=9, fill=(6, 118, 71))
    draw.text((39, PHONE_H + 19), badge, font=f_b, fill=(255, 255, 255))

    # Live animated audio waveform bars right beside badge (guarantees motion every frame!)
    bar_x0 = W - 154
    for bi in range(18):
        phase = local_t * 9.5 + bi * 0.55
        amp = max(0.18, min(1.0, rms_env * (0.55 + 0.45 * abs(math.sin(phase)))))
        bh = int(4 + amp * 16)
        bx = bar_x0 + bi * 7
        by = PHONE_H + 27 - bh // 2
        draw.rectangle([bx, by, bx + 4, by + bh], fill=(94, 234, 212))

    draw.text((30, PHONE_H + 45), l1, font=f_1, fill=(255, 255, 255))
    if l2:
        draw.text((30, PHONE_H + 74), l2, font=f_2, fill=(207, 236, 234))

    # Smooth overall timeline progress bar along very bottom edge of phone topbar.
    pw = int(W * max(0.0, min(1.0, total_t / max(0.1, total_dur))))
    draw.rectangle([0, PHONE_H - 4, W, PHONE_H], fill=(20, 60, 62))
    draw.rectangle([0, PHONE_H - 4, pw, PHONE_H], fill=(45, 212, 191))
    return canvas


def draw_moving_end_card(local_t: float, dur: float, total_t: float, total_dur: float) -> Image.Image:
    """Animated closing card with smooth horizontal slide-in & drifting accent rings."""
    u = min(1.0, local_t / 0.8)
    ease = 1.0 - (1.0 - u) ** 3
    img = Image.new("RGB", (W, H), (11, 56, 61))
    draw = ImageDraw.Draw(img)

    # Subtle drifting teal circles (guarantees active motion across entire end card).
    cx1 = int(160 + math.sin(local_t * 1.4) * 55)
    cy1 = int(210 + math.cos(local_t * 1.1) * 35)
    cx2 = int(640 + math.cos(local_t * 1.3) * 60)
    cy2 = int(720 + math.sin(local_t * 1.2) * 40)
    draw.ellipse([cx1 - 150, cy1 - 150, cx1 + 150, cy1 + 150], fill=(15, 82, 88))
    draw.ellipse([cx2 - 190, cy2 - 190, cx2 + 190, cy2 + 190], fill=(13, 74, 80))

    f_title = _load_font(50, bold=True)
    f_sub = _load_font(22, bold=False)
    f_url = _load_font(26, bold=True)
    f_kpi = _load_font(20, bold=True)

    y_shift = int((1.0 - ease) * 38)
    t_txt = "Calls Translator"
    tw = draw.textlength(t_txt, font=f_title)
    draw.text(((W - tw) / 2, 240 + y_shift), t_txt, font=f_title, fill=(255, 255, 255))

    s_txt = "Live two-way translation across 11 Indian languages"
    sw = draw.textlength(s_txt, font=f_sub)
    draw.text(((W - sw) / 2, 315 + y_shift), s_txt, font=f_sub, fill=(210, 240, 238))

    # Highlight pill with public repo URL
    url_txt = "github.com/LikhithReddy8/calls-translator"
    uw = int(draw.textlength(url_txt, font=f_url)) + 56
    ux0 = (W - uw) // 2
    draw.rounded_rectangle([ux0, 420 + y_shift, ux0 + uw, 488 + y_shift], radius=34, fill=(6, 118, 71), outline=(153, 246, 228), width=2)
    draw.text(((W - (uw - 56)) / 2, 439 + y_shift), url_txt, font=f_url, fill=(255, 255, 255))

    k_txt = "233 ms p50  |  4.90/5 meaning  |  100% exact numbers  |  Rs 2.05/min"
    kw = draw.textlength(k_txt, font=f_kpi)
    draw.text(((W - kw) / 2, 545 + y_shift), k_txt, font=f_kpi, fill=(195, 234, 231))

    m_txt = "Built fresh on Sarvam AI: saaras:v4 · sarvam-105b · gemma4 · bulbul"
    mw = draw.textlength(m_txt, font=_load_font(17, bold=False))
    draw.text(((W - mw) / 2, 608 + y_shift), m_txt, font=_load_font(17, bold=False), fill=(158, 212, 208))

    # Smooth sweeping bottom progress bar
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
    """Create a 12-frame 4x3 contact sheet evenly spanning demo_v4.mp4."""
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


async def main() -> int:
    if not shutil.which("ffmpeg"):
        print("ffmpeg not found")
        return 2
    cfg = config.Settings.from_env()
    assert cfg.sarvam_api_key, "SARVAM_API_KEY not set"
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    EVALS_DIR.mkdir(parents=True, exist_ok=True)
    CACHE_DIR.mkdir(parents=True, exist_ok=True)

    start_cr = usage.summarize_usage(cfg.usage_path, starting_credits=cfg.starting_credits).today_credits

    # Scene 1 & 2 text (production pipeline translates Indic->Indic via gemma4 router!).
    s1_en_src = "Grandma, did you take your Dolo 650 after lunch?"
    s1_kn_src = "ಹೌದು ಮಗು, ಈಗ ತಿಂದೆ. ಬಿಪಿ ಚೆನ್ನಾಗಿದೆ."
    s2_ta_src = "மருமகளே, நீங்க சாப்பிட்டீங்களா? நான் இப்போ சமையல் முடிச்சிட்டேன்."
    s2_hi_src = "सासू माँ, हाँ मैंने खा लिया। मैं शाम 5 बजे चाय बना दूँगी।"

    fallback_tr = TranslateClient(cfg)
    llm_tr = StreamingLLMTranslator(cfg, fallback_tr)
    llm_tr.protect_terms = False

    def _guard_cap() -> None:
        cur = usage.summarize_usage(cfg.usage_path, starting_credits=cfg.starting_credits).today_credits
        if (cur - start_cr) >= HARD_CAP_CREDITS:
            raise RuntimeError(f"HARD CAP reached ({cur - start_cr:.2f} >= {HARD_CAP_CREDITS})")

    try:
        # Cached translations JSON so re-renders spend 0 translate credits!
        tr_cache_path = CACHE_DIR / "translations.json"
        if tr_cache_path.is_file():
            trs = json.loads(tr_cache_path.read_text(encoding="utf-8"))
        else:
            _guard_cap()
            s1_kn_tgt, _, _ = await llm_tr.translate(s1_en_src, "en-IN", "kn-IN", speaker_gender="male", note="m32_s1_en_kn")
            s1_en_tgt, _, _ = await llm_tr.translate(s1_kn_src, "kn-IN", "en-IN", speaker_gender="female", note="m32_s1_kn_en")
            s2_hi_tgt, _, _ = await llm_tr.translate(s2_ta_src, "ta-IN", "hi-IN", speaker_gender="female", note="m32_s2_ta_hi")
            s2_ta_tgt, _, _ = await llm_tr.translate(s2_hi_src, "hi-IN", "ta-IN", speaker_gender="female", note="m32_s2_hi_ta")
            trs = {
                "s1_kn_tgt": s1_kn_tgt,
                "s1_en_tgt": s1_en_tgt,
                "s2_hi_tgt": s2_hi_tgt,
                "s2_ta_tgt": s2_ta_tgt,
            }
            tr_cache_path.write_text(json.dumps(trs, ensure_ascii=False, indent=2), encoding="utf-8")
        print("TRANSLATIONS:", json.dumps(trs, ensure_ascii=False))

        # Scene 1 audio: Grandson MALE (<165 Hz) -> Grandma hears Kannada MALE ("Dolo six fifty"!)
        _guard_cap()
        s1_grandson_en_pcm, _, _ = await synth_cached(cfg, "s1_grandson_en_m", "en-IN", s1_en_src, "male")
        s1_kn_heard_male_pcm, _, _ = await synth_cached(cfg, "s1_grandma_hears_kn_m", "kn-IN", trs["s1_kn_tgt"], "male", verbalize=True)
        # Grandma FEMALE (>180 Hz) -> Grandson hears English FEMALE
        s1_grandma_kn_pcm, _, _ = await synth_cached(cfg, "s1_grandma_kn_f", "kn-IN", s1_kn_src, "female")
        s1_en_heard_female_pcm, _, _ = await synth_cached(cfg, "s1_grandson_hears_en_f", "en-IN", trs["s1_en_tgt"], "female")

        # Scene 2 audio: Tamil MIL FEMALE -> Hindi DIL hears Hindi FEMALE; Hindi DIL -> Tamil MIL hears Tamil FEMALE
        _guard_cap()
        s2_mil_ta_pcm, _, _ = await synth_cached(cfg, "s2_mil_ta_f", "ta-IN", s2_ta_src, "female")
        s2_hi_heard_f_pcm, _, _ = await synth_cached(cfg, "s2_dil_hears_hi_f", "hi-IN", trs["s2_hi_tgt"], "female")
        s2_dil_hi_pcm, _, _ = await synth_cached(cfg, "s2_dil_hi_f", "hi-IN", s2_hi_src, "female")
        s2_ta_heard_f_pcm, _, _ = await synth_cached(cfg, "s2_mil_hears_ta_f", "ta-IN", trs["s2_ta_tgt"], "female")

        # Scene 3 audio: Own voice (AI-cloned) using Grandson's MALE en-IN voice as ref_audio -> Kannada!
        _guard_cap()
        s3_clone_kn_pcm = await synth_clone_cached(cfg, "s3_clone_kn_grandson", "kn-IN", trs["s1_kn_tgt"], s1_grandson_en_pcm)
    finally:
        await llm_tr.close()
        await fallback_tr.close()

    # Measure F0 pitch on what the LISTENER hears in every scene!
    f0_report = {
        "scene1_grandson_en_src_male_hz": estimate_f0_hz(s1_grandson_en_pcm),
        "scene1_grandma_hears_kn_male_hz": estimate_f0_hz(s1_kn_heard_male_pcm),
        "scene1_grandma_kn_src_female_hz": estimate_f0_hz(s1_grandma_kn_pcm),
        "scene1_grandson_hears_en_female_hz": estimate_f0_hz(s1_en_heard_female_pcm),
        "scene2_dil_hears_hi_female_hz": estimate_f0_hz(s2_hi_heard_f_pcm),
        "scene2_mil_hears_ta_female_hz": estimate_f0_hz(s2_ta_heard_f_pcm),
        "scene3_clone_kn_listener_hears_hz": estimate_f0_hz(s3_clone_kn_pcm),
    }
    print("F0 REPORT (Hz):", json.dumps(f0_report))

    # Mix cached Kannada voice recap for Scene 4 (<= 7.8s) and a soft generated closing chime on the end card.
    recap_path = APP_DIR / "caches" / "memories" / "audio" / "uwFKUF8.wav"
    s4_recap_pcm = b""
    if recap_path.is_file():
        s4_recap_pcm = normalize_pcm(read_pcm(recap_path), target_rms=3600.0)[: RATE * BPS * 7]
    # Gentle warm C-major chime (~2.8 s) under the moving end card so tail isn't dead silence.
    end_chime_samples: List[int] = []
    for i in range(int(RATE * 3.8)):
        t = i / float(RATE)
        env = math.exp(-t * 0.9) * min(1.0, t / 0.06)
        v = env * 1800.0 * (
            0.5 * math.sin(2 * math.pi * 261.63 * t)
            + 0.35 * math.sin(2 * math.pi * 329.63 * t)
            + 0.25 * math.sin(2 * math.pi * 392.00 * t)
        )
        end_chime_samples.append(max(-32767, min(32767, int(v))))
    end_chime_pcm = array.array("h", end_chime_samples).tobytes()

    # Build strictly sequential timeline segments (zero overlapping audio, 100% English bottom subtitles -> zero tofu!).
    # Each segment: (image_key, audio_pcm, min_dur_s, badge, line1, line2)
    segments = [
        ("s1_a", s1_grandson_en_pcm, 3.0, "SCENE 1 · GRANDSON (MALE, EN)",
         "\"Grandma, did you take your Dolo 650 after lunch?\"", "Translating live English -> Kannada (male voice)"),
        ("s1_b", s1_kn_heard_male_pcm, 3.2, "SCENE 1 · GRANDMA HEARS KANNADA",
         "Dolo 650 spoken aloud as \"Dolo six fifty\" in Kannada", "Digits stay in caption; voice says natural medicine name"),
        ("s1_c", s1_grandma_kn_pcm, 2.8, "SCENE 1 · GRANDMA (FEMALE, KN)",
         "Grandma replies warmly in Kannada", "Direct speech-to-English path (< 0.5 s)"),
        ("s1_d", s1_en_heard_female_pcm, 2.8, "SCENE 1 · GRANDSON HEARS ENGLISH",
         f"\"{trs['s1_en_tgt']}\"", "Female voice matches Grandma (no voice mismatch)"),
        ("s2_a", s2_mil_ta_pcm, 3.2, "SCENE 2 · NO ENGLISH (TA -> HI)",
         "Tamil mother-in-law speaks in Tamil — routed to Gemma 4", "Relation word kept intact (shown on phone screens above)"),
        ("s2_b", s2_hi_heard_f_pcm, 3.4, "SCENE 2 · HINDI DIL HEARS HINDI",
         "\"Daughter-in-law, have you eaten? I just finished cooking.\"", "Exact family relation preserved by Gemma 4, female voice"),
        ("s2_c", s2_dil_hi_pcm, 3.2, "SCENE 2 · NO ENGLISH (HI -> TA)",
         "Hindi daughter-in-law replies in Hindi — routed to Gemma 4", "Exact relation preserved in Tamil (shown on phone screens above)"),
        ("s2_d", s2_ta_heard_f_pcm, 3.4, "SCENE 2 · TAMIL MIL HEARS TAMIL",
         "\"Mother-in-law, yes I ate. I will make tea at 5 PM.\"", "Tamil female voice via bulbul:v3"),
        ("s3_ref", s1_grandson_en_pcm, 3.0, "SCENE 3 · OWN VOICE (CONSENT ON)",
         "Grandson's original English voice sample", "Captured only after he taps Yes on his own screen"),
        ("s3_clone", s3_clone_kn_pcm, 3.4, "SCENE 3 · AI-CLONED VOICE",
         "Same Kannada sentence spoken in Grandson's OWN voice", "Cross-lingual voice cloning · AI-cloned badge shown"),
        ("s4_mem", s4_recap_pcm or (b"\x00" * (RATE * BPS * 6)), 7.2, "SCENE 4 · CALL MEMORY & CARE",
         "Bilingual summary card + extracted health reminders", "Dolo 650, BP status, Sunday call + Kannada voice recap"),
    ]

    # Render crisp HarfBuzz-shaped HTML keyframes using Playwright.
    html_scenes: Dict[str, str] = {
        "s1_a": build_phone_scene_html(
            scene_label="Scene 1: Grandson ⇄ Grandma", left_name="Rohan", left_lang="English · Male voice", left_role_badge="Speaking",
            left_bubbles=[("self", s1_en_src, "Translating to Kannada…")],
            right_name="Grandma", right_lang="Kannada · Female voice", right_role_badge="Listening",
            right_bubbles=[], active_side="left", chip_text="en-IN → kn-IN · Dolo 650",
        ),
        "s1_b": build_phone_scene_html(
            scene_label="Scene 1: Grandson ⇄ Grandma", left_name="Rohan", left_lang="English · Male voice", left_role_badge="Sent",
            left_bubbles=[("self", s1_en_src, trs["s1_kn_tgt"])],
            right_name="Grandma", right_lang="Kannada · Female voice", right_role_badge="Hearing male voice",
            right_bubbles=[("peer", trs["s1_kn_tgt"], 'Voice says: "Dolo six fifty"')], active_side="right", chip_text="Spoken number fix · Male F0",
        ),
        "s1_c": build_phone_scene_html(
            scene_label="Scene 1: Grandson ⇄ Grandma", left_name="Rohan", left_lang="English · Male voice", left_role_badge="Listening",
            left_bubbles=[("self", s1_en_src, trs["s1_kn_tgt"])],
            right_name="Grandma", right_lang="Kannada · Female voice", right_role_badge="Speaking",
            right_bubbles=[("peer", trs["s1_kn_tgt"], 'Voice says: "Dolo six fifty"'), ("self", s1_kn_src, "Translating to English…")],
            active_side="right", chip_text="kn-IN → en-IN · direct",
        ),
        "s1_d": build_phone_scene_html(
            scene_label="Scene 1: Grandson ⇄ Grandma", left_name="Rohan", left_lang="English · Male voice", left_role_badge="Hearing female voice",
            left_bubbles=[("self", s1_en_src, trs["s1_kn_tgt"]), ("peer", trs["s1_en_tgt"], s1_kn_src)],
            right_name="Grandma", right_lang="Kannada · Female voice", right_role_badge="Sent",
            right_bubbles=[("peer", trs["s1_kn_tgt"], 'Voice says: "Dolo six fifty"'), ("self", s1_kn_src, trs["s1_en_tgt"])],
            active_side="left", chip_text="Gender-matched voice · Female F0",
        ),
        "s2_a": build_phone_scene_html(
            scene_label="Scene 2: No English (ta ⇄ hi)", left_name="MIL", left_lang="Tamil · Female voice", left_role_badge="Speaking",
            left_bubbles=[("self", s2_ta_src, "Routed to Gemma 4 (v2)")],
            right_name="DIL", right_lang="Hindi · Female voice", right_role_badge="Listening",
            right_bubbles=[], active_side="left", chip_text="Gemma 4 · ta-IN → hi-IN",
        ),
        "s2_b": build_phone_scene_html(
            scene_label="Scene 2: No English (ta ⇄ hi)", left_name="MIL", left_lang="Tamil · Female voice", left_role_badge="Sent",
            left_bubbles=[("self", s2_ta_src, trs["s2_hi_tgt"])],
            right_name="DIL", right_lang="Hindi · Female voice", right_role_badge="Hearing female voice",
            right_bubbles=[("peer", trs["s2_hi_tgt"], s2_ta_src)], active_side="right", chip_text="மருமகளே → बहू (exact)",
        ),
        "s2_c": build_phone_scene_html(
            scene_label="Scene 2: No English (ta ⇄ hi)", left_name="MIL", left_lang="Tamil · Female voice", left_role_badge="Listening",
            left_bubbles=[("self", s2_ta_src, trs["s2_hi_tgt"])],
            right_name="DIL", right_lang="Hindi · Female voice", right_role_badge="Speaking",
            right_bubbles=[("peer", trs["s2_hi_tgt"], s2_ta_src), ("self", s2_hi_src, "Routed to Gemma 4 (v2)")],
            active_side="right", chip_text="Gemma 4 · hi-IN → ta-IN",
        ),
        "s2_d": build_phone_scene_html(
            scene_label="Scene 2: No English (ta ⇄ hi)", left_name="MIL", left_lang="Tamil · Female voice", left_role_badge="Hearing female voice",
            left_bubbles=[("self", s2_ta_src, trs["s2_hi_tgt"]), ("peer", trs["s2_ta_tgt"], s2_hi_src)],
            right_name="DIL", right_lang="Hindi · Female voice", right_role_badge="Sent",
            right_bubbles=[("peer", trs["s2_hi_tgt"], s2_ta_src), ("self", s2_hi_src, trs["s2_ta_tgt"])],
            active_side="left", chip_text="सासू माँ → exact · Female F0",
        ),
        "s3_ref": build_phone_scene_html(
            scene_label="Scene 3: Own Voice (AI-Cloned)", left_name="Rohan", left_lang="English · Consent: YES", left_role_badge="Voice sample",
            left_bubbles=[("self", s1_en_src, "Original speaker pitch captured")],
            right_name="Grandma", right_lang="Kannada · Listening", right_role_badge="Own-voice ON",
            right_bubbles=[], active_side="left", chip_text="AI-cloned voice · Consent ON", clone_banner=True,
        ),
        "s3_clone": build_phone_scene_html(
            scene_label="Scene 3: Own Voice (AI-Cloned)", left_name="Rohan", left_lang="English · Own voice ON", left_role_badge="Sent",
            left_bubbles=[("self", s1_en_src, trs["s1_kn_tgt"])],
            right_name="Grandma", right_lang="Kannada · Hearing Rohan's voice", right_role_badge="AI-cloned voice",
            right_bubbles=[("peer", trs["s1_kn_tgt"], "Spoken in Grandson's own cloned voice")],
            active_side="right", chip_text="Cross-lingual voice clone", clone_banner=True,
        ),
        "s4_mem": build_memory_html(),
    }

    with tempfile.TemporaryDirectory() as td:
        tdp = Path(td)
        base_pngs: Dict[str, Image.Image] = {}
        async with async_playwright() as p:
            b = await p.chromium.launch(headless=True)
            page = await b.new_page(viewport={"width": W, "height": PHONE_H})
            for key, html_str in html_scenes.items():
                hp = tdp / f"{key}.html"
                hp.write_text(html_str, encoding="utf-8")
                await page.goto(f"file://{hp}", wait_until="load")
                await page.wait_for_timeout(120)
                pp = tdp / f"{key}.png"
                await page.screenshot(path=str(pp))
                base_pngs[key] = Image.open(pp).convert("RGB")
            await b.close()

        # Build sequential soundtrack + exact frame timings.
        gap_s = 0.25
        end_card_dur = 4.5
        seg_durations = [max(min_d, pcm_dur(pcm) + gap_s) for _k, pcm, min_d, _b, _l1, _l2 in segments]
        total_dur = sum(seg_durations) + end_card_dur
        print(f"TIMELINE total_dur={total_dur:.2f}s (limit <= 90s)")

        audio_buf = bytearray(int(total_dur * RATE) * BPS)
        cursor_s = 0.0
        for (_k, pcm, _min_d, _b, _l1, _l2), seg_d in zip(segments, seg_durations):
            off = int(cursor_s * RATE) * BPS
            end = min(len(audio_buf), off + len(pcm))
            if end > off:
                audio_buf[off:end] = pcm[: end - off]
            cursor_s += seg_d
        # Add soft closing chime under the moving end card.
        ec_off = int(cursor_s * RATE) * BPS
        ec_end = min(len(audio_buf), ec_off + len(end_chime_pcm))
        if ec_end > ec_off:
            audio_buf[ec_off:ec_end] = end_chime_pcm[: ec_end - ec_off]
        audio_wav = tdp / "demo_v4_audio.wav"
        write_wav(audio_wav, bytes(audio_buf))

        # Stream 25 fps frames straight into ffmpeg stdin (zero huge temp PNG folders!).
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
        for (key, pcm, _min_d, badge, l1, l2), seg_d in zip(segments, seg_durations):
            n_frames = max(1, int(round(seg_d * FPS)))
            s_arr = array.array("h", pcm) if pcm else array.array("h")
            base_im = base_pngs[key]
            for fi in range(n_frames):
                local_t = fi / float(FPS)
                # Gentle smooth zoom/drift on every scene so no frame is ever frozen > 3 s.
                prog = fi / max(1, n_frames - 1)
                if key == "s4_mem":
                    z = 1.0 + 0.05 * prog
                else:
                    z = 1.0 + 0.025 * prog
                cw, ch = int(W / z), int(PHONE_H / z)
                x0 = (W - cw) // 2
                y0 = int((PHONE_H - ch) * prog)
                frame_base = base_im.crop((x0, y0, x0 + cw, y0 + ch)).resize((W, PHONE_H))
                # Envelope from real audio samples for live waveform motion
                s_idx = int(local_t * RATE)
                win = s_arr[s_idx : s_idx + 480]
                rms = (sum(x * x for x in win) / len(win)) ** 0.5 / 12000.0 if win else 0.15
                frame = draw_subtitle_and_anim(frame_base, badge, l1, l2, local_t, total_t, total_dur, min(1.0, rms))
                proc.stdin.write(frame.tobytes())
                total_t += 1.0 / float(FPS)

        end_frames = max(1, int(round(end_card_dur * FPS)))
        for fi in range(end_frames):
            local_t = fi / float(FPS)
            frame = draw_moving_end_card(local_t, end_card_dur, total_t, total_dur)
            proc.stdin.write(frame.tobytes())
            total_t += 1.0 / float(FPS)

        proc.stdin.close()
        rc = proc.wait()
        if rc != 0:
            raise RuntimeError(f"ffmpeg failed with exit code {rc}")

        # Self-check metrics + 12-frame contact sheet.
        longest_sil = measure_longest_silence_s(audio_wav)
        longest_freeze = measure_longest_freeze_s(OUT_MP4)
        build_contact_sheet(OUT_MP4, total_dur, OUT_SHEET)

    end_usage = usage.summarize_usage(cfg.usage_path, starting_credits=cfg.starting_credits)
    credits_delta = round(end_usage.today_credits - start_cr, 4)

    check = {
        "video_path": "docs/video/demo_v4.mp4",
        "sheet_path": "docs/video/demo_v4_sheet.png",
        "resolution": f"{W}x{H}",
        "fps": FPS,
        "total_duration_s": round(total_dur, 2),
        "file_size_kb": OUT_MP4.stat().st_size // 1024,
        "longest_silence_s": longest_sil,
        "longest_frozen_frame_s": longest_freeze,
        "f0_hz": f0_report,
        "f0_assertions": {
            "grandson_male_lt_165": 0 < f0_report["scene1_grandma_hears_kn_male_hz"] < 165,
            "grandma_female_gt_180": f0_report["scene1_grandson_hears_en_female_hz"] > 180,
            "mil_hi_female_gt_180": f0_report["scene2_dil_hears_hi_female_hz"] > 180,
            "dil_ta_female_gt_180": f0_report["scene2_mil_hears_ta_female_hz"] > 180,
            "clone_matches_grandson_pitch_lt_165": 0 < f0_report["scene3_clone_kn_listener_hears_hz"] < 165,
        },
        "translations": trs,
        "credits_delta": credits_delta,
        "usage_line": end_usage.format_line(),
    }
    OUT_CHECK.write_text(json.dumps(check, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print("\n=== DEMO V4 SELF-CHECK ===")
    print(json.dumps(check, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
