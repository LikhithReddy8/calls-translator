"""M71: Final night live regression across 5 real calls on 127.0.0.1:8000.

Runs 5 calls (en<->kn, hi<->ta, en<->hi, te<->en, mr<->en), 1 turn each way,
verifying:
  - caption + translated audio each turn
  - no unexpected '⚠' warning in captions
  - find_foreign_indic_chars == [] and no rare Devanagari (ऩ/ऱ/ऴ) in hi/mr
  - gzip encoding on GET /
  - Call 1 memory saved with 16-char (96-bit) id, listed for same ct_owner cookie only

Credit cap: 2.00 cr (hard pre-turn stop at 1.90 cr). Never prints keys.
Output: app/evals/M71_SMOKE.md
"""

from __future__ import annotations

import argparse
import asyncio
import json
import os
from pathlib import Path
import sys
from typing import Any, Dict, List

import aiohttp

APP_DIR = Path(__file__).resolve().parent.parent
if str(APP_DIR) not in sys.path:
    sys.path.insert(0, str(APP_DIR))

from calls_translator import config, usage  # noqa: E402
from calls_translator.glossary import find_foreign_indic_chars  # noqa: E402
from scripts.smoke_live_m48 import BASE_URL, BPS, RATE, drain_ws, read_wav_slice, stream_turn  # noqa: E402

OUT_MD = APP_DIR / "evals" / "M71_SMOKE.md"
HARD_CAP_CREDITS = 1.90
RARE_DEVA = set("ऩऱऴ")


def load_clips() -> Dict[str, bytes]:
    return {
        "en_1": read_wav_slice(APP_DIR / "demo_assets" / "demo_02_caller_en.wav"),
        "en_2": read_wav_slice(APP_DIR / "demo_assets" / "demo_03_caller_en.wav"),
        "kn_1": read_wav_slice(APP_DIR / "demo_assets" / "demo_01_callee_kn.wav"),
        "hi_1": read_wav_slice(APP_DIR / "caches" / "noise_eval" / "hi_med.wav"),
        "hi_2": read_wav_slice(APP_DIR / "caches" / "noise_eval" / "hi_bp.wav"),
        "ta_1": read_wav_slice(APP_DIR / "caches" / "noise_eval" / "ta_med.wav"),
        "te_1": read_wav_slice(APP_DIR / "caches" / "noise_eval" / "te_med.wav"),
        "mr_1": read_wav_slice(APP_DIR / "caches" / "inlaw_eval" / "IL18_src.wav"),
    }


CALLS = [
    ("Call 1", "en-IN", "kn-IN", "en_1", "kn_1"),
    ("Call 2", "hi-IN", "ta-IN", "hi_1", "ta_1"),
    ("Call 3", "en-IN", "hi-IN", "en_2", "hi_2"),
    ("Call 4", "te-IN", "en-IN", "te_1", "en_1"),
    ("Call 5", "mr-IN", "en-IN", "mr_1", "en_2"),
]


MR_ONLY_TURNS = [
    ("mr_il18", "mr-IN", "en-IN", "mr_1"),
    ("kn_reply", "kn-IN", "en-IN", "kn_1"),
    ("hi_bp", "hi-IN", "en-IN", "hi_2"),
    ("te_med", "te-IN", "en-IN", "te_1"),
    ("ta_med", "ta-IN", "hi-IN", "ta_1"),
]


def check_caption_clean(tgt_text: str, tgt_lang: str) -> List[str]:
    errs: List[str] = []
    if not tgt_text.strip():
        errs.append("empty_caption")
    if "⚠" in tgt_text:
        errs.append("unexpected_warning")
    foreign = find_foreign_indic_chars(tgt_text, tgt_lang)
    if foreign:
        errs.append(f"foreign_indic:{''.join(foreign)}")
    if tgt_lang in ("hi-IN", "mr-IN"):
        rare = [ch for ch in tgt_text if ch in RARE_DEVA]
        if rare:
            errs.append(f"rare_deva:{''.join(rare)}")
    return errs


def _new_translate_models(usage_path: Path, start_line: int) -> tuple[List[str], int]:
    """Return (models logged for llm/translate since start_line, new line count)."""
    if not usage_path.is_file():
        return [], start_line
    lines = usage_path.read_text(encoding="utf-8").splitlines()
    models: List[str] = []
    for raw in lines[start_line:]:
        try:
            rec = json.loads(raw)
        except json.JSONDecodeError:
            continue
        if rec.get("api") in ("llm", "translate"):
            m = str(rec.get("model", ""))
            if m and m not in models:
                models.append(m)
    return models, len(lines)


def _usage_line_count(usage_path: Path) -> int:
    if not usage_path.is_file():
        return 0
    return len(usage_path.read_text(encoding="utf-8").splitlines())


async def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--base", default=BASE_URL, help="Base server URL")
    ap.add_argument("--out", default=str(OUT_MD), help="Output path (.json or .md)")
    ap.add_argument(
        "--only",
        default="",
        choices=["", "mr", "amma"],
        help="mr = IL18 + 4 punctuation-less clips; amma = 3 en->mr Amma setups",
    )
    args = ap.parse_args()
    base_url = args.base.rstrip("/")
    out_path = Path(args.out)

    cfg = config.Settings.from_env()
    start_cr = usage.summarize_usage(cfg.usage_path, starting_credits=cfg.starting_credits).today_credits
    clips = load_clips()

    def _guard(stage: str) -> None:
        cur = usage.summarize_usage(cfg.usage_path, starting_credits=cfg.starting_credits).today_credits
        if (cur - start_cr) >= HARD_CAP_CREDITS:
            raise RuntimeError(f"Hard cap reached at {stage}: {cur - start_cr:.3f} >= {HARD_CAP_CREDITS:.2f}")

    access_key = os.environ.get("ACCESS_KEY", "").strip()
    cookies = {"ct_access": access_key} if access_key else None

    turn_rows: List[Dict[str, Any]] = []
    room1_id = ""
    mem_id = ""
    mem_summary = ""
    owner_listed = False
    other_listed = True
    gzip_ok = False
    status_snap: dict = {}

    async with aiohttp.ClientSession(cookies=cookies, cookie_jar=aiohttp.CookieJar(unsafe=True)) as sess:
        async with sess.get(f"{base_url}/", headers={"Accept-Encoding": "gzip"}) as r_home:
            assert r_home.status == 200
            gzip_ok = r_home.headers.get("Content-Encoding") == "gzip"

        if args.only == "mr":
            for clip_label, la, lb, ck in MR_ONLY_TURNS:
                _guard(clip_label)
                async with sess.post(f"{base_url}/api/rooms", json={"lang_a": la, "lang_b": lb}) as r:
                    assert r.status == 201, f"{clip_label} create failed: {r.status}"
                    room_id = (await r.json())["room_id"]
                ws_a = await sess.ws_connect(f"{base_url}/ws/call/{room_id}/caller")
                await ws_a.receive()
                await asyncio.sleep(0.3)
                ws_b = await sess.ws_connect(f"{base_url}/ws/call/{room_id}/callee")
                await ws_b.receive()
                await asyncio.sleep(0.3)
                await drain_ws(ws_a)
                await drain_ws(ws_b)
                try:
                    res = await stream_turn(ws_a, ws_b, clips[ck])
                    extra_caps = 0
                    extra_tgts: List[str] = []
                    for _ in range(12):
                        try:
                            msg = await asyncio.wait_for(ws_b.receive(), timeout=0.1)
                            if msg.type == aiohttp.WSMsgType.TEXT:
                                d = json.loads(msg.data)
                                if d.get("type") == "caption":
                                    extra_caps += 1
                                    extra_tgts.append(d.get("tgt_text", ""))
                        except asyncio.TimeoutError:
                            break
                    issues = check_caption_clean(res["tgt_text"], lb)
                    if res["audio_bytes"] <= 0:
                        issues.append("no_audio")
                    turn_rows.append({
                        "leg": clip_label,
                        "dir": f"{la}→{lb}",
                        **res,
                        "turns": 1 + extra_caps,
                        "extra_caps": extra_caps,
                        "extra_tgts": extra_tgts,
                        "issues": issues,
                    })
                    print(
                        f"  [{clip_label}] {la}→{lb}: turns={1 + extra_caps} clip={res['clip_eos_ms']}ms "
                        f"src={res['src_text']!r} -> tgt={res['tgt_text']!r}",
                        flush=True,
                    )
                finally:
                    for ws in (ws_a, ws_b):
                        if not ws.closed:
                            await ws.send_json({"type": "hangup"})
                            await ws.close()
                    await asyncio.sleep(0.25)
        elif args.only == "amma":
            # demo_03_caller_en.wav has a 300 ms pause at 0.66-0.96 s right after "Thatha,"
            # Slice at 0.86 s (100 ms clean lead-in silence before "Amma").
            en_no_thatha = clips["en_2"][int(0.86 * RATE * BPS) :]
            setups = (
                ("fresh_with_thatha", "en-IN", "mr-IN", None, clips["en_2"]),
                ("after_mr_il18", "mr-IN", "en-IN", clips["mr_1"], clips["en_2"]),
                ("fresh_no_thatha", "en-IN", "mr-IN", None, en_no_thatha),
            )
            for label, la, lb, warmup_pcm, target_pcm in setups:
                _guard(label)
                async with sess.post(f"{base_url}/api/rooms", json={"lang_a": la, "lang_b": lb}) as r:
                    assert r.status == 201, f"{label} create failed: {r.status}"
                    room_id = (await r.json())["room_id"]
                ws_a = await sess.ws_connect(f"{base_url}/ws/call/{room_id}/caller")
                await ws_a.receive()
                await asyncio.sleep(0.3)
                ws_b = await sess.ws_connect(f"{base_url}/ws/call/{room_id}/callee")
                await ws_b.receive()
                await asyncio.sleep(0.3)
                await drain_ws(ws_a)
                await drain_ws(ws_b)
                try:
                    if warmup_pcm is not None:
                        wres = await stream_turn(ws_a, ws_b, warmup_pcm)
                        await asyncio.sleep(max(0.8, wres["audio_bytes"] / float(RATE * BPS) + 0.5))
                        await drain_ws(ws_a)
                        await drain_ws(ws_b)
                        send_ws, recv_ws = ws_b, ws_a
                    else:
                        send_ws, recv_ws = ws_a, ws_b

                    u_start = _usage_line_count(cfg.usage_path)
                    res = await stream_turn(send_ws, recv_ws, target_pcm)
                    extra_caps = 0
                    extra_tgts: List[str] = []
                    glossary_notes: List[str] = []
                    speculative = False
                    for _ in range(12):
                        try:
                            msg = await asyncio.wait_for(recv_ws.receive(), timeout=0.1)
                            if msg.type == aiohttp.WSMsgType.TEXT:
                                d = json.loads(msg.data)
                                if d.get("type") == "caption":
                                    extra_caps += 1
                                    extra_tgts.append(d.get("tgt_text", ""))
                                    glossary_notes.extend(d.get("glossary_notes") or [])
                                    speculative = speculative or bool(d.get("speculative"))
                        except asyncio.TimeoutError:
                            break
                    models, _ = _new_translate_models(cfg.usage_path, u_start)
                    issues = check_caption_clean(res["tgt_text"], "mr-IN")
                    if res["audio_bytes"] <= 0:
                        issues.append("no_audio")
                    caption_frames = 1 + extra_caps
                    turn_rows.append({
                        "leg": label,
                        "dir": "en-IN→mr-IN",
                        **res,
                        "models": models,
                        "caption_frames": caption_frames,
                        "in_clauses": caption_frames > 1,
                        "extra_caps": extra_caps,
                        "extra_tgts": extra_tgts,
                        "glossary_notes": glossary_notes,
                        "speculative": speculative,
                        "issues": issues,
                    })
                    print(
                        f"  [{label}] models={models} caption_frames={caption_frames} "
                        f"in_clauses={caption_frames > 1} src={res['src_text']!r} "
                        f"-> tgt={res['tgt_text']!r} extra={extra_tgts} notes={glossary_notes}",
                        flush=True,
                    )
                finally:
                    for ws in (ws_a, ws_b):
                        if not ws.closed:
                            await ws.send_json({"type": "hangup"})
                            await ws.close()
                    await asyncio.sleep(0.25)
        else:
            for cname, la, lb, ca, cb in CALLS:
                _guard(cname)
                async with sess.post(f"{base_url}/api/rooms", json={"lang_a": la, "lang_b": lb}) as r:
                    assert r.status == 201, f"{cname} create failed: {r.status}"
                    room_id = (await r.json())["room_id"]
                if cname == "Call 1":
                    room1_id = room_id

                ws_a = await sess.ws_connect(f"{base_url}/ws/call/{room_id}/caller")
                await ws_a.receive()
                await asyncio.sleep(0.3)
                ws_b = await sess.ws_connect(f"{base_url}/ws/call/{room_id}/callee")
                await ws_b.receive()
                await asyncio.sleep(0.3)
                await drain_ws(ws_a)
                await drain_ws(ws_b)

                try:
                    for idx, (leg, send_ws, recv_ws, sl, tl, ck) in enumerate((
                        (f"{cname}.1", ws_a, ws_b, la, lb, ca),
                        (f"{cname}.2", ws_b, ws_a, lb, la, cb),
                    )):
                        _guard(leg)
                        res = await stream_turn(send_ws, recv_ws, clips[ck])
                        extra_caps = 0
                        for _ in range(5):
                            try:
                                msg = await asyncio.wait_for(recv_ws.receive(), timeout=0.1)
                                if msg.type == aiohttp.WSMsgType.TEXT and json.loads(msg.data).get("type") == "caption":
                                    extra_caps += 1
                            except asyncio.TimeoutError:
                                break
                        issues = check_caption_clean(res["tgt_text"], tl)
                        if res["audio_bytes"] <= 0:
                            issues.append("no_audio")
                        turn_rows.append({"leg": leg, "dir": f"{sl}→{tl}", **res, "turns": 1 + extra_caps, "extra_caps": extra_caps, "issues": issues})
                        print(
                            f"  [{leg}] {sl}→{tl}: bytes={res['audio_bytes']} extra_caps={extra_caps} issues={issues} "
                            f"| src={res['src_text']!r} -> tgt={res['tgt_text']!r}",
                            flush=True,
                        )
                        if idx == 0:
                            await asyncio.sleep(max(0.8, res["audio_bytes"] / float(RATE * BPS) + 0.5))
                            await drain_ws(ws_a)
                            await drain_ws(ws_b)
                finally:
                    for ws in (ws_a, ws_b):
                        if not ws.closed:
                            await ws.send_json({"type": "hangup"})
                            await ws.close()
                    await asyncio.sleep(0.25)

                if cname == "Call 1":
                    _guard("Call 1 memory")
                    async with sess.post(f"{base_url}/api/rooms/{room1_id}/memory") as rm:
                        assert rm.status in (200, 201), f"memory failed: {rm.status}"
                        mdata = await rm.json()
                        mem_id = mdata["memory"]["memory_id"]
                        mem_summary = mdata["memory"].get("summary_a", "")
                    async with sess.get(f"{base_url}/api/memories") as rl1:
                        ids1 = [m["memory_id"] for m in (await rl1.json()).get("memories", [])]
                        owner_listed = mem_id in ids1
                    async with aiohttp.ClientSession(
                        cookies={**(cookies or {}), "ct_owner": "other-device-m71"},
                        cookie_jar=aiohttp.CookieJar(unsafe=True),
                    ) as sess2:
                        async with sess2.get(f"{base_url}/api/memories") as rl2:
                            ids2 = [m["memory_id"] for m in (await rl2.json()).get("memories", [])]
                            other_listed = mem_id in ids2

        async with sess.get(f"{base_url}/api/status") as rs:
            assert rs.status == 200
            status_snap = await rs.json()

    end_usage = usage.summarize_usage(cfg.usage_path, starting_credits=cfg.starting_credits)
    delta = round(end_usage.today_credits - start_cr, 4)

    all_issues = [f"{r['leg']}:{','.join(r['issues'])}" for r in turn_rows if r["issues"]]
    if not args.only:
        assert len(mem_id) == 16, f"Expected 16-char 96-bit memory_id, got {mem_id!r}"
        assert owner_listed and not other_listed, f"Owner scoping failed: owner={owner_listed}, other={other_listed}"
    assert gzip_ok, "Expected gzip Content-Encoding on GET /"
    assert not all_issues, f"Turn issues found: {all_issues}"

    if out_path.suffix == ".json":
        out_path.write_text(
            json.dumps(
                {"base": base_url, "only": args.only or "all", "credits_delta": delta, "rows": turn_rows, "usage_line": end_usage.format_line()},
                ensure_ascii=False,
                indent=2,
            ) + "\n",
            encoding="utf-8",
        )
        print(f"\nSaved -> {out_path} | {len(turn_rows)} turns OK | Credits={delta:.4f}")
        print("[USAGE]", end_usage.format_line())
        return 0

    md = [
        "# M71 — Final Night Live Smoke Regression (`127.0.0.1:8000`)",
        "",
        f"- **Credits spent:** `{delta:.4f}` cr (cap `2.00` cr).",
        f"- **Gzip on `GET /`:** `{gzip_ok}`.",
        f"- **Memory ID (`96-bit`):** `{mem_id}` (`len={len(mem_id)}`), `owner_listed={owner_listed}`, `other_listed={other_listed}`.",
        f"- **Call 1 summary:** `{mem_summary}`",
        f"- **Server `/api/status` `turn_health`:** `{json.dumps(status_snap.get('turn_health', {}))}`.",
        f"- **Issues across 10 turns:** `0` (`{len(turn_rows)}/10` ok).",
        "",
        "| Leg | Direction | Audio (B) | `clip_EOS→Audio` / `vad` | Source (`src_text`) | Caption (`tgt_text`) | Extra Caps | Issues |",
        "|---|---|---:|---:|---|---|---:|---|",
    ]
    for r in turn_rows:
        md.append(f"| {r['leg']} | `{r['dir']}` | {r['audio_bytes']} | {r['clip_eos_ms']} / {r['vad_ms']} ms | `{r['src_text']}` | `{r['tgt_text']}` | {r['extra_caps']} | {','.join(r['issues']) or 'none'} |")
    out_path.write_text("\n".join(md) + "\n", encoding="utf-8")
    print(f"\nSaved -> {out_path} | 10/10 turns OK | mem_id={mem_id} (len={len(mem_id)}) | Credits={delta:.4f}")
    print("[USAGE]", end_usage.format_line())
    return 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
