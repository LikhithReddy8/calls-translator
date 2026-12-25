"""Record v3 draft demo video (<=75s) + refresh all 390x844 README screenshots (M24).

Timeline (~55-58 s total):
  0.0 -  3.0 s: Callee sees elder-first Kannada incoming-call screen (Answer/Decline).
  3.0 -  7.2 s: Callee taps Answer -> plays cached one-line Kannada greeting (0 extra API calls).
  7.2 - 42.0 s: Real 4-turn two-way call (caller en <-> callee kn), highlighting Number Guard (Dolo 650).
 42.0 - ~57 s: Bilingual Call Memory card + extracted care reminders + voice recap audio.

Burnt-in English subtitles are rendered via Pillow PNG overlays and composited with ffmpeg
`overlay` so the video works completely muted (no ffmpeg libfreetype/libass dependency).

Usage (from workspace root):
    set -a && . spikes/.env && set +a && python3 app/scripts/record_demo_video.py
"""

from __future__ import annotations

import array
import asyncio
import base64
import io
import shutil
import subprocess
import sys
import tempfile
import time
import wave
from pathlib import Path

from aiohttp import web
from PIL import Image, ImageDraw, ImageFont
from playwright.async_api import async_playwright

APP_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(APP_DIR))
from calls_translator import config, server, usage  # noqa: E402

RATE = 16000
BPS = 2  # PCM16 mono
DEMO = APP_DIR / "demo_assets"
OUT_DIR = APP_DIR / "docs" / "video"
SCREENS_DIR = APP_DIR / "docs" / "screens"
CHROME = "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"
VIEW = {"width": 390, "height": 844}
CANVAS_W = VIEW["width"] * 2 + 20  # 800 px side-by-side
CANVAS_H = VIEW["height"]          # 844 px
SUB_H = 124                        # dedicated bottom subtitle band (never covers phone buttons)

ANSWER_AT_S = 3.0
CALL_END_S = 50.0

# (global_start_s, role, clip)
SCRIPT = [
    (7.4, "caller", "demo_02_caller_en"),   # "Did you take your Dolo 650 after lunch?"
    (18.0, "callee", "demo_01_callee_kn"),  # "Yes child, I just ate, BP is good."
    (28.0, "caller", "demo_03_caller_en"),  # "Thatha, Amma said she will bring Metformin..."
    (40.0, "callee", "demo_04_callee_kn"),  # "Okay child, call again on Sunday."
]

# (start_s, end_s, badge, line1, line2)
SUBTITLES = [
    (0.0, 3.0, "INCOMING CALL", "Grandma's phone rings, in Kannada", "Big Answer and Decline buttons, no English on her screen"),
    (3.0, 7.2, "ANSWERED", "She taps Answer and hears a short greeting in Kannada", "\"A call is coming in. Just speak normally.\""),
    (7.2, 17.8, "GRANDSON SPEAKS ENGLISH", "\"Did you take your Dolo 650 after lunch?\"", "Grandma hears it in Kannada. The medicine and \"650\" stay exact"),
    (17.8, 27.8, "GRANDMA REPLIES IN KANNADA", "\"Yes child, I ate now, BP is good.\"", "Grandson hears it in English, under half a second later"),
    (27.8, 39.8, "MEDICINE NAMES STAY EXACT", "\"Thatha, Amma said she will bring metformin tomorrow morning.\"", "Family words and medicine names come through correctly"),
    (39.8, 50.0, "A PROMISE TO CALL AGAIN", "\"Okay child, call again on Sunday.\"", "Saved as a reminder in the call memory"),
]


def read_pcm(path: Path) -> bytes:
    with wave.open(str(path), "rb") as wf:
        assert wf.getframerate() == RATE and wf.getnchannels() == 1 and wf.getsampwidth() == BPS, path
        return wf.readframes(wf.getnframes())


def write_wav(path: Path, pcm: bytes) -> None:
    with wave.open(str(path), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(BPS)
        wf.setframerate(RATE)
        wf.writeframes(pcm)


def place(track: bytearray, start_s: float, pcm: bytes) -> None:
    """Mix pcm into track at start_s (sample-wise add with clipping)."""
    off = max(0, int(start_s * RATE) * BPS)
    need = off + len(pcm)
    if need > len(track):
        track.extend(b"\x00" * (need - len(track)))
    dst = array.array("h", bytes(track[off:need]))
    src = array.array("h", pcm)
    for i in range(len(src)):
        v = dst[i] + src[i]
        dst[i] = 32767 if v > 32767 else (-32768 if v < -32768 else v)
    track[off:need] = dst.tobytes()


def role_mic_track(role: str, join_offset_s: float, total_s: float) -> bytes:
    track = bytearray(int(total_s * RATE) * BPS)
    for start_global, r, clip in SCRIPT:
        if r == role:
            local_start = start_global - join_offset_s
            if local_start >= 0:
                place(track, local_start, read_pcm(DEMO / f"{clip}.wav"))
    return bytes(track)


def _load_font(size: int, bold: bool = False) -> ImageFont.FreeTypeFont:
    candidates = (
        ["/System/Library/Fonts/Supplemental/Arial Bold.ttf", "/System/Library/Fonts/Helvetica.ttc"]
        if bold
        else ["/System/Library/Fonts/Supplemental/Arial.ttf", "/System/Library/Fonts/Helvetica.ttc"]
    )
    for path in candidates:
        if Path(path).is_file():
            try:
                return ImageFont.truetype(path, size=size)
            except Exception:
                continue
    return ImageFont.load_default()


def render_subtitle_png(path: Path, badge: str, line1: str, line2: str) -> None:
    """Render a high-contrast burnt-in subtitle bar PNG (CANVAS_W x 116)."""
    bar_w, bar_h = CANVAS_W, 116
    img = Image.new("RGBA", (bar_w, bar_h), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)
    pad_x = 18
    draw.rounded_rectangle(
        [pad_x, 8, bar_w - pad_x, bar_h - 10],
        radius=16,
        fill=(12, 26, 32, 236),
        outline=(15, 118, 110, 220),
        width=2,
    )
    f_badge = _load_font(15, bold=True)
    f_l1 = _load_font(21, bold=True)
    f_l2 = _load_font(17, bold=False)

    # Pill badge
    bw = int(draw.textlength(badge, font=f_badge)) + 20
    draw.rounded_rectangle([pad_x + 16, 18, pad_x + 16 + bw, 40], radius=10, fill=(6, 118, 71, 255))
    draw.text((pad_x + 26, 20), badge, font=f_badge, fill=(255, 255, 255, 255))

    draw.text((pad_x + 16, 46), line1, font=f_l1, fill=(255, 255, 255, 255))
    if line2:
        draw.text((pad_x + 16, 75), line2, font=f_l2, fill=(207, 236, 234, 255))
    img.save(path)


async def main() -> int:
    clean_mode = "--clean" in sys.argv
    if not shutil.which("ffmpeg"):
        print("ffmpeg not found (brew install ffmpeg)")
        return 2
    cfg = config.Settings.from_env()
    assert cfg.sarvam_api_key, "SARVAM_API_KEY not set"
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    SCREENS_DIR.mkdir(parents=True, exist_ok=True)

    with tempfile.TemporaryDirectory() as td:
        tdp = Path(td)
        caller_join_offset = 0.2
        callee_join_offset = ANSWER_AT_S
        mic = {
            "caller": tdp / "caller_mic.wav",
            "callee": tdp / "callee_mic.wav",
        }
        write_wav(mic["caller"], role_mic_track("caller", caller_join_offset, CALL_END_S + 2.0))
        write_wav(mic["callee"], role_mic_track("callee", callee_join_offset, CALL_END_S + 2.0))

        app = server.create_app(cfg)
        runner = web.AppRunner(app)
        await runner.setup()
        site = web.TCPSite(runner, "127.0.0.1", 0)
        await site.start()
        base = f"http://127.0.0.1:{site._server.sockets[0].getsockname()[1]}"

        received: dict[str, list[tuple[float, bytes]]] = {"caller": [], "callee": []}
        t_rec_zero: float = 0.0
        errors: list[str] = []
        greeting_pcm = b""
        greeting_path = Path(cfg.cache_dir) / "greetings" / "kn-IN.wav"
        if greeting_path.is_file():
            try:
                greeting_pcm = read_pcm(greeting_path)
            except Exception:
                greeting_pcm = b""

        def monitor(page, role):
            page.on("pageerror", lambda e: errors.append(f"{role}: {e}"))

            def on_ws(ws):
                def on_frame(payload):
                    if isinstance(payload, (bytes, bytearray)) and t_rec_zero > 0:
                        received[role].append((time.monotonic() - t_rec_zero, bytes(payload)))
                ws.on("framereceived", on_frame)
            page.on("websocket", on_ws)

        try:
            async with async_playwright() as p:
                def launch(wav: Path):
                    return p.chromium.launch(
                        executable_path=CHROME if Path(CHROME).is_file() else None,
                        headless=True,
                        args=[
                            "--use-fake-ui-for-media-stream",
                            "--use-fake-device-for-media-stream",
                            f"--use-file-for-fake-audio-capture={wav}%noloop",
                            "--autoplay-policy=no-user-gesture-required",
                            "--no-sandbox",
                        ],
                    )

                # Capture fresh home & /try mobile screenshots (390x844) + create room.
                setup_browser = await p.chromium.launch(headless=True)
                sctx = await setup_browser.new_context(viewport=VIEW)
                sp = await sctx.new_page()
                await sp.goto(base, wait_until="networkidle")
                await sp.screenshot(path=str(SCREENS_DIR / "home_mobile.png"))
                await sp.fill("#nameA", "Rohan")
                await sp.fill("#nameB", "Amma")
                await sp.click("button[type='submit']")
                await sp.wait_for_selector("#linksCard:not(.hidden)", timeout=5000)
                caller_href = await sp.get_attribute("#callerLink", "href")
                callee_href = await sp.get_attribute("#calleeLink", "href")
                room_id = caller_href.split("/call/")[1].split("?")[0]
                urls = {"caller": base + caller_href, "callee": base + callee_href}

                await sp.goto(f"{base}/try", wait_until="networkidle")
                await sp.screenshot(path=str(SCREENS_DIR / "try_mobile.png"))
                await setup_browser.close()

                browsers, ctxs, pages = {}, {}, {}
                for role in ("caller", "callee"):
                    browsers[role] = await launch(mic[role])
                    ctxs[role] = await browsers[role].new_context(
                        viewport=VIEW, record_video_dir=str(tdp / f"vid_{role}"), record_video_size=VIEW
                    )
                    pages[role] = await ctxs[role].new_page()
                    # Hide 'Dev stats' chip in the judge demo video without altering the real app UI.
                    await pages[role].add_init_script(
                        "document.addEventListener('DOMContentLoaded', () => {"
                        " const s = document.createElement('style');"
                        " s.textContent = '#devStatsToggle { display: none !important; }';"
                        " document.head.appendChild(s);"
                        "});"
                    )
                    monitor(pages[role], role)
                for role in ("caller", "callee"):
                    await pages[role].goto(urls[role], wait_until="networkidle")

                # Start aligned recording timeline.
                t_rec_zero = time.monotonic()
                await pages["callee"].screenshot(path=str(SCREENS_DIR / "callee_incoming_mobile.png"))
                await asyncio.sleep(caller_join_offset)
                await pages["caller"].click("#joinBtn")
                await asyncio.sleep(max(0.0, ANSWER_AT_S - (time.monotonic() - t_rec_zero)))
                await pages["callee"].click("#answerBtn")

                remaining = max(1.0, CALL_END_S - (time.monotonic() - t_rec_zero))
                await asyncio.sleep(remaining)

                # Save fresh live-call mobile screenshots (390x844).
                await pages["caller"].screenshot(path=str(SCREENS_DIR / "caller_mobile.png"))
                await pages["callee"].screenshot(path=str(SCREENS_DIR / "callee_mobile.png"))

                chips = {r: (await pages[r].locator("#latencyChip").text_content() or "").strip() for r in pages}
                bubbles = {r: await pages[r].locator("#captions .bubble").count() for r in pages}
                video_paths = {}
                for role in ("caller", "callee"):
                    video = pages[role].video
                    await ctxs[role].close()
                    video_paths[role] = Path(await video.path())
                    await browsers[role].close()

                # Reuse the cached Call Memory + voice recap WAV if available (saves LLM + TTS calls).
                cached_mem = None
                mem_json = Path(cfg.cache_dir) / "memories" / "memories.json"
                if mem_json.is_file():
                    import json as _json
                    for m in _json.loads(mem_json.read_text(encoding="utf-8")):
                        wav_p = Path(cfg.cache_dir) / "memories" / "audio" / f"{m.get('memory_id', '')}.wav"
                        if m.get("recap_audio_ready") and m.get("owner") and wav_p.is_file():
                            cached_mem = (m, wav_p)
                            break

                mem_browser = await p.chromium.launch(headless=True)
                mem_view = {"width": CANVAS_W, "height": CANVAS_H}
                mem_ctx = await mem_browser.new_context(
                    viewport=mem_view, record_video_dir=str(tdp / "vid_mem"), record_video_size=mem_view
                )
                mem_vid_t0 = time.monotonic()
                mem_page = await mem_ctx.new_page()
                recap_pcm = b""
                if cached_mem is not None:
                    m_obj, wav_p = cached_mem
                    await mem_ctx.add_cookies([{
                        "name": "ct_owner",
                        "value": m_obj["owner"],
                        "url": base,
                        "httpOnly": True,
                        "sameSite": "Lax",
                    }])
                    raw_wav = wav_p.read_bytes()
                    if raw_wav[:4] == b"RIFF":
                        with wave.open(io.BytesIO(raw_wav), "rb") as wf:
                            recap_pcm = wf.readframes(wf.getnframes())
                else:
                    await mem_page.goto(base, wait_until="networkidle")
                    mem_resp = await mem_page.evaluate(
                        """async (rid) => {
                            const r = await fetch(`/api/rooms/${encodeURIComponent(rid)}/memory`, { method: 'POST' });
                            return await r.json();
                        }""",
                        room_id,
                    )
                    recap_url = (mem_resp.get("memory") or {}).get("recap_audio_url")
                    if recap_url:
                        wav_b64 = await mem_page.evaluate(
                            """async (u) => {
                                const buf = new Uint8Array(await (await fetch(u)).arrayBuffer());
                                let s = ''; for (let i = 0; i < buf.length; i++) s += String.fromCharCode(buf[i]);
                                return btoa(s);
                            }""",
                            recap_url,
                        )
                        raw_wav = base64.b64decode(wav_b64)
                        if raw_wav[:4] == b"RIFF":
                            with wave.open(io.BytesIO(raw_wav), "rb") as wf:
                                recap_pcm = wf.readframes(wf.getnframes())
                recap_dur_s = min(16.0, max(8.0, (len(recap_pcm) / float(RATE * BPS)) + 1.5)) if recap_pcm else 8.0
                await mem_page.goto(f"{base}/memories", wait_until="networkidle")
                mem_lead = max(0.0, time.monotonic() - mem_vid_t0)
                await asyncio.sleep(recap_dur_s)
                mem_video = mem_page.video
                # Dedicated 390x844 mobile screenshot in the same context (preserves ct_owner cookie).
                mm_page = await mem_ctx.new_page()
                await mm_page.set_viewport_size(VIEW)
                await mm_page.goto(f"{base}/memories", wait_until="networkidle")
                await mm_page.screenshot(path=str(SCREENS_DIR / "memory_mobile.png"))
                await mem_ctx.close()
                video_paths["memory"] = Path(await mem_video.path())
                await mem_browser.close()
        finally:
            await runner.cleanup()

        print(f"bubbles={bubbles} chips={chips} recap_s={recap_dur_s:.1f} received_frames={ {r: len(v) for r, v in received.items()} }")
        if errors:
            print("JS errors:", errors)

        # Soundtrack: greeting + original voices + translated audio + Call Memory voice recap.
        track = bytearray()
        if greeting_pcm:
            place(track, ANSWER_AT_S + 0.1, greeting_pcm)
        for start_global, _r, clip in SCRIPT:
            place(track, start_global, read_pcm(DEMO / f"{clip}.wav"))
        # Play received TTS chunks back-to-back like the phone's audio queue does. Chunks
        # arrive faster than real time; placing each at its arrival time overlapped them.
        for role in ("caller", "callee"):
            play_at = 0.0
            for t, pcm in received[role]:
                start = max(t, play_at)
                if start - play_at > 1.5:  # a new turn: start at its own arrival time
                    start = t
                place(track, start, pcm)
                play_at = start + len(pcm) / float(RATE * BPS)
        if recap_pcm:
            place(track, CALL_END_S + 0.6, recap_pcm)
        # Normalise to a -1 dBFS peak so voices are clear without clipping.
        samples = array.array("h", bytes(track))
        peak = max((abs(x) for x in samples), default=0)
        if peak > 0:
            gain = (0.89 * 32767) / peak
            samples = array.array("h", (max(-32768, min(32767, int(x * gain))) for x in samples))
        audio = tdp / "soundtrack.wav"
        write_wav(audio, samples.tobytes())

        # Encode raw call + memory concat first.
        call_mp4 = tdp / "call_part.mp4"
        mem_mp4 = tdp / "mem_part.mp4"
        raw_concat = tdp / "raw_concat.mp4"
        total_out_dur = min(72.0, CALL_END_S + recap_dur_s)
        mem_clip_dur = max(6.0, total_out_dur - CALL_END_S)

        subprocess.run([
            "ffmpeg", "-y", "-loglevel", "error",
            "-t", f"{CALL_END_S:.2f}", "-i", str(video_paths["caller"]),
            "-t", f"{CALL_END_S:.2f}", "-i", str(video_paths["callee"]),
            "-filter_complex",
            "[0:v]pad=iw+20:ih:0:0:color=0xF4F7F7[l];[l][1:v]hstack=inputs=2,fps=25,format=yuv420p[v]",
            "-map", "[v]", "-c:v", "libx264", "-preset", "veryfast", "-crf", "23", "-an", str(call_mp4),
        ], check=True)
        subprocess.run([
            "ffmpeg", "-y", "-loglevel", "error",
            "-ss", f"{mem_lead:.2f}", "-t", f"{mem_clip_dur:.2f}", "-i", str(video_paths["memory"]),
            "-vf", f"scale={CANVAS_W}:{CANVAS_H},fps=25,format=yuv420p",
            "-c:v", "libx264", "-preset", "veryfast", "-crf", "23", "-an", str(mem_mp4),
        ], check=True)
        concat_list = tdp / "concat.txt"
        concat_list.write_text(f"file '{call_mp4}'\nfile '{mem_mp4}'\n", encoding="utf-8")
        subprocess.run([
            "ffmpeg", "-y", "-loglevel", "error",
            "-f", "concat", "-safe", "0", "-i", str(concat_list),
            "-c", "copy", str(raw_concat),
        ], check=True)

        if clean_mode:
            out_clean = OUT_DIR / "demo_clean.mp4"
            subprocess.run([
                "ffmpeg", "-y", "-loglevel", "error",
                "-i", str(raw_concat),
                "-i", str(audio),
                "-map", "0:v", "-map", "1:a",
                "-c:v", "libx264", "-preset", "veryfast", "-crf", "23", "-pix_fmt", "yuv420p",
                "-c:a", "aac", "-b:a", "128k",
                "-t", f"{total_out_dur:.2f}", "-shortest",
                str(out_clean),
            ], check=True)
            poster_clean = OUT_DIR / "demo_clean_poster.png"
            subprocess.run([
                "ffmpeg", "-y", "-loglevel", "error",
                "-ss", "41.5", "-i", str(out_clean), "-frames:v", "1", str(poster_clean),
            ], check=True)
            print(f"Saved clean {out_clean} ({out_clean.stat().st_size // 1024} KB, ~{total_out_dur:.1f}s)")
            print("[USAGE]", usage.summarize_usage(cfg.usage_path, starting_credits=cfg.starting_credits).format_line())
            return 0 if all(bubbles.values()) and not errors else 1

        # Render Pillow subtitle PNGs and burn them in via ffmpeg overlay chain.
        all_subs = list(SUBTITLES) + [
            (
                CALL_END_S,
                total_out_dur + 0.5,
                "4 · CALL MEMORY & RECAP",
                "Bilingual memory card + extracted care reminders",
                "Voice recap powered by Sarvam's latest TTS model",
            )
        ]
        sub_inputs: list[str] = []
        filter_parts: list[str] = [
            f"[0:v]pad={CANVAS_W}:{CANVAS_H + SUB_H}:0:0:color=0x0C1A20[base]"
        ]
        prev_label = "base"
        for idx, (s0, s1, badge, l1, l2) in enumerate(all_subs):
            png_path = tdp / f"sub_{idx}.png"
            render_subtitle_png(png_path, badge, l1, l2)
            sub_inputs.extend(["-i", str(png_path)])
            out_label = f"v{idx}"
            filter_parts.append(
                f"[{prev_label}][{idx + 1}:v]overlay=0:{CANVAS_H + 4}:enable='between(t,{s0:.2f},{s1:.2f})'[{out_label}]"
            )
            prev_label = out_label

        out = OUT_DIR / "demo_draft.mp4"
        subprocess.run([
            "ffmpeg", "-y", "-loglevel", "error",
            "-i", str(raw_concat),
            *sub_inputs,
            "-i", str(audio),
            "-filter_complex", ";".join(filter_parts),
            "-map", f"[{prev_label}]",
            "-map", f"{len(all_subs) + 1}:a",
            "-c:v", "libx264", "-preset", "veryfast", "-crf", "23", "-pix_fmt", "yuv420p",
            "-c:a", "aac", "-b:a", "128k",
            "-t", f"{total_out_dur:.2f}", "-shortest",
            str(out),
        ], check=True)

        # Meaningful poster frame showing all 4 bilingual turns + green latency chip!
        poster = OUT_DIR / "demo_draft_poster.png"
        subprocess.run([
            "ffmpeg", "-y", "-loglevel", "error",
            "-ss", "41.5", "-i", str(out), "-frames:v", "1", str(poster),
        ], check=True)
        print(f"Saved {out} ({out.stat().st_size // 1024} KB, ~{total_out_dur:.1f}s)")
        print(f"Saved poster {poster} + 6 mobile screenshots -> {SCREENS_DIR}")
        print("[USAGE]", usage.summarize_usage(cfg.usage_path, starting_credits=cfg.starting_credits).format_line())
    return 0 if all(bubbles.values()) and not errors else 1


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
