"""M28 Two-States In-Law live round-trip evaluation runner.

Pipeline per item (all cached WAVs stored under app/caches/inlaw_eval/):
  source TEXT -> premium-TTS (fallback flash/v3) source WAV
              -> live STT (saaras:v4 WS, mode=transcribe)
              -> live translate (StreamingLLMTranslator w/ mayura hedge + guards)
              -> live TTS (PersistentTTSStream bulbul:v4-flash / bulbul:v3)
              -> STT back of output (saaras:v4 WS, mode=transcribe)

Logs EVERY hop to app/evals/inlaw_report.json and writes app/evals/INLAW_REPORT.md.
Budget guard stops cleanly if today's spend delta reaches MAX_BUDGET_CREDITS (15.0).

Usage (from workspace root):
    set -a && . spikes/.env && set +a && python3 app/tests/eval_inlaw_live.py
"""

from __future__ import annotations

import asyncio
import json
from pathlib import Path
import re
import sys
import time
from typing import Dict, List, Optional, Tuple
import wave

APP_DIR = Path(__file__).resolve().parent.parent
if str(APP_DIR) not in sys.path:
    sys.path.insert(0, str(APP_DIR))

from calls_translator import config, usage  # noqa: E402
from calls_translator.autotalk import wrap_pcm16_wav  # noqa: E402
from calls_translator.glossary import extract_digits, find_foreign_indic_chars  # noqa: E402
from calls_translator.languages import get_language  # noqa: E402
from calls_translator.sarvam_client import (  # noqa: E402
    PersistentSTTStream,
    PersistentTTSStream,
    PremiumTTSClient,
    StreamingLLMTranslator,
    TranslateClient,
)

PACK_PATH = APP_DIR / "evals" / "inlaw_pack.json"
REPORT_JSON = APP_DIR / "evals" / "inlaw_report.json"
REPORT_MD = APP_DIR / "evals" / "INLAW_REPORT.md"
CACHE_DIR = APP_DIR / "caches" / "inlaw_eval"
RATE = 16000
FRAME_BYTES = 320 * 2  # 20 ms PCM16
MAX_BUDGET_CREDITS = 9.2  # total M28 incl. cancelled partial run stays <= 15.0 cr


def _read_pcm(wav_path: Path) -> bytes:
    with wave.open(str(wav_path), "rb") as wf:
        return wf.readframes(wf.getnframes())


async def synth_source_audio(
    item: dict,
    cfg: config.Settings,
    premium: PremiumTTSClient,
    out_wav: Path,
) -> Tuple[bytes, str]:
    """Synthesize source TEXT via Sarvam's latest TTS model (or flash/v3 fallback), disk-cached."""
    if out_wav.is_file() and out_wav.stat().st_size > 100:
        return _read_pcm(out_wav), "cache"

    src_lang = item["src_lang"]
    text = item["src_text"]
    pcm = b""
    rate = RATE
    src_model = "none"

    if premium.is_available_for(src_lang):
        res = await premium.synthesize_pcm(
            text,
            src_lang,
            note=f"m28_src:{item['id']}",
            sample_rate=RATE,
        )
        if res is not None:
            pcm, rate = res
            src_model = "premium-tts"

    if not pcm:
        spec = get_language(src_lang)
        tts = PersistentTTSStream(cfg, src_lang, speaker=spec.recap_speaker)
        try:
            await tts.connect()
            chunks: List[bytes] = []

            async def _on_chunk(c: bytes, _ttfa: Optional[float]) -> None:
                if c:
                    chunks.append(c)

            await tts.stream_text(text, _on_chunk, clause_streaming=False)
            pcm = b"".join(chunks)
            rate = RATE
            src_model = spec.tts_model
        finally:
            await tts.close()

    if not pcm:
        raise RuntimeError(f"Empty source TTS audio for {item['id']}")
    out_wav.parent.mkdir(parents=True, exist_ok=True)
    out_wav.write_bytes(wrap_pcm16_wav(pcm, sample_rate=rate))
    return pcm, src_model


async def run_stt_round(
    cfg: config.Settings,
    lang_code: str,
    pcm: bytes,
    note: str,
) -> Tuple[str, float]:
    """Stream PCM16 into saaras:v4 WS (mode=transcribe) with trailing silence and return transcript."""
    stt = PersistentSTTStream(cfg, lang_code, mode="transcribe", vad_silence_ms=350)
    finals: List[str] = []
    last_partial = ""
    t0 = time.perf_counter()
    try:
        await stt.connect()

        send_done = asyncio.Event()

        async def _reader() -> None:
            nonlocal last_partial
            try:
                async for ev in stt.events():
                    et = ev.get("event") or ev.get("type") or ""
                    if et == "transcript.final":
                        tx = (ev.get("text") or (ev.get("data") or {}).get("transcript") or "").strip()
                        if tx:
                            finals.append(tx)
                        if send_done.is_set():
                            return
                    elif et == "transcript.partial":
                        tx = (ev.get("text") or (ev.get("data") or {}).get("transcript") or "").strip()
                        if tx:
                            last_partial = tx
                    elif et == "vad.speech_end" and send_done.is_set() and finals:
                        return
                    elif et == "error":
                        return
            except Exception:
                pass

        rtask = asyncio.create_task(_reader())
        padded = pcm + (b"\x00" * (RATE * 2 * 1))  # 1.0 s trailing silence
        for off in range(0, len(padded), FRAME_BYTES):
            chunk = padded[off : off + FRAME_BYTES]
            if len(chunk) < FRAME_BYTES:
                chunk += b"\x00" * (FRAME_BYTES - len(chunk))
            await stt.send_audio(chunk)
            await asyncio.sleep(0.008)  # 2.5x real-time keeps stream fast & ordered
        send_done.set()
        await stt.finish()
        try:
            await asyncio.wait_for(rtask, timeout=2.5)
        except asyncio.TimeoutError:
            rtask.cancel()
        dt_ms = (time.perf_counter() - t0) * 1000.0
        text = " ".join(finals).strip() or last_partial.strip()
        return text, round(dt_ms, 1)
    finally:
        await stt.close(note=note)


async def synth_live_tts(
    cfg: config.Settings,
    lang_code: str,
    text: str,
    out_wav: Path,
) -> Tuple[bytes, str, Optional[float]]:
    spec = get_language(lang_code)
    tts = PersistentTTSStream(cfg, lang_code, speaker=spec.chat_speaker)
    chunks: List[bytes] = []
    first_ttfa: Optional[float] = None
    try:
        await tts.connect()

        async def _on_chunk(c: bytes, ttfa: Optional[float]) -> None:
            nonlocal first_ttfa
            if c:
                chunks.append(c)
            if ttfa is not None and first_ttfa is None:
                first_ttfa = round(ttfa, 1)

        await tts.stream_text(text, _on_chunk, clause_streaming=False)
        pcm = b"".join(chunks)
        if pcm:
            out_wav.write_bytes(wrap_pcm16_wav(pcm, sample_rate=RATE))
        return pcm, spec.tts_model, first_ttfa
    finally:
        await tts.close()


def score_item(item: dict, stt_in: str, tgt_text: str, stt_back: str) -> dict:
    tgt_low = tgt_text.lower()
    back_low = stt_back.lower()
    tgt_digits = extract_digits(tgt_text)
    stt_in_digits = extract_digits(stt_in)
    foreign_chars = find_foreign_indic_chars(tgt_text, item["tgt_lang"])

    # Numbers check
    missing_nums = [n for n in item.get("must_keep_numbers", []) if n not in tgt_digits]

    # Protected food/place/medicine terms check (any alias matches in tgt_text)
    missing_terms: List[str] = []
    for aliases in item.get("must_keep_terms_any", []):
        if not any(a.lower() in tgt_low for a in aliases):
            missing_terms.append(aliases[0])

    kept_names_numbers = not missing_nums and not missing_terms

    # Respect level check
    respect_exp = item.get("respect_expected", "neutral")
    if respect_exp == "neutral" or not item.get("respect_markers_any"):
        respect_ok: Optional[bool] = None
    else:
        has_bad = any(b.lower() in tgt_low for b in item.get("respect_bad", []))
        has_good = any(m.lower() in tgt_low for m in item.get("respect_markers_any", []))
        respect_ok = (not has_bad) and has_good

    # Gender form check
    gender_exp = item.get("gender_expected", "neutral")
    if gender_exp == "neutral" or not item.get("gender_markers_any"):
        gender_ok: Optional[bool] = None
    else:
        has_gbad = any(b.lower() in tgt_low for b in item.get("gender_bad", []))
        has_ggood = any(m.lower() in tgt_low for m in item.get("gender_markers_any", []))
        gender_ok = (not has_gbad) and has_ggood

    # Composite meaning heuristic (1-5) — flags drops, foreign script, empty hops, missing numbers/terms
    score = 5
    if not stt_in.strip():
        score = 1
    elif not tgt_text.strip():
        score = 1
    else:
        if len(stt_in) < max(6, len(item["src_text"]) * 0.45):
            score -= 2
        if missing_nums:
            score -= 2
        if missing_terms:
            score -= 1
        if foreign_chars:
            score -= 1
        if respect_ok is False:
            score -= 1
        if gender_ok is False:
            score -= 1
        if stt_back and len(stt_back) < max(5, len(tgt_text) * 0.4):
            score -= 1
    score = max(1, min(5, score))

    # Back-STT token overlap indicator (sanity check that output audio was intelligible)
    src_in_ratio = round(len(stt_in) / max(1, len(item["src_text"])), 2)
    back_ratio = round(len(stt_back) / max(1, len(tgt_text)), 2)

    return {
        "meaning_1_5": score,
        "kept_names_numbers": kept_names_numbers,
        "missing_nums": missing_nums,
        "missing_terms": missing_terms,
        "stt_in_dropped_nums": [n for n in item.get("must_keep_numbers", []) if n not in stt_in_digits],
        "foreign_chars": foreign_chars,
        "respect_ok": respect_ok,
        "gender_ok": gender_ok,
        "stt_in_len_ratio": src_in_ratio,
        "stt_back_len_ratio": back_ratio,
    }


def write_markdown_report(summary: dict, rows: List[dict]) -> None:
    lines = [
        "# M28 Two-States In-Law Evaluation Report",
        "",
        f"Live round-trip: `source TEXT → premium-TTS (fallback flash/v3) → saaras:v4 STT → sarvam-105b translate (mayura hedge) → live bulbul TTS → saaras:v4 STT-back`.",
        "",
        "## Summary",
        "",
        f"- **Items tested:** `{summary['count']}` across 6 non-English pairs (`ta⇄hi`, `kn⇄te`, `bn⇄ml`, `mr⇄gu`, `pa⇄ta`, `kn⇄hi`)",
        f"- **Mean meaning score:** **`{summary['mean_meaning']} / 5.00`**",
        f"- **Names & numbers preserved:** **`{summary['kept_names_numbers_pct']}%`** (`{summary['kept_names_numbers_ok']}/{summary['count']}`)",
        f"- **Respect level OK:** **`{summary['respect_ok_pct']}%`** (`{summary['respect_ok']}/{summary['respect_checked']}` checked)",
        f"- **Gender verb form OK:** **`{summary['gender_ok_pct']}%`** (`{summary['gender_ok']}/{summary['gender_checked']}` checked)",
        f"- **Foreign Indic script leaks:** **`{summary['foreign_script_items']}`** items",
        f"- **Credits spent (M28 delta):** **`{summary['credits_delta']}`** (limit `<= 15.0`)",
        "",
        "## Per-Pair Averages",
        "",
        "| Pair | Items | Mean (1–5) | Kept Names/# | Respect OK | Gender OK | Foreign Script |",
        "| :--- | ---: | ---: | ---: | ---: | ---: | ---: |",
    ]
    for pair, ps in summary["by_pair"].items():
        lines.append(
            f"| `{pair}` | {ps['n']} | {ps['mean_meaning']} | {ps['kept_ok']}/{ps['n']} | "
            f"{ps['respect_ok']}/{ps['respect_n']} | {ps['gender_ok']}/{ps['gender_n']} | {ps['foreign_n']} |"
        )
    lines.extend([
        "",
        "## Full Results Table",
        "",
        "| ID | Pair | Category | Meaning | Names/# | Respect | Gender | Notes |",
        "| :--- | :--- | :--- | :---: | :---: | :---: | :---: | :--- |",
    ])
    for r in rows:
        sc = r["scores"]
        notes: List[str] = []
        if sc["missing_nums"]:
            notes.append(f"miss#={','.join(sc['missing_nums'])}")
        if sc["missing_terms"]:
            notes.append(f"missT={','.join(sc['missing_terms'])}")
        if sc["foreign_chars"]:
            notes.append(f"foreign={''.join(sc['foreign_chars'])}")
        if sc["stt_in_dropped_nums"]:
            notes.append(f"sttDrop#={','.join(sc['stt_in_dropped_nums'])}")
        rk = "n/a" if sc["respect_ok"] is None else ("PASS" if sc["respect_ok"] else "FAIL")
        gk = "n/a" if sc["gender_ok"] is None else ("PASS" if sc["gender_ok"] else "FAIL")
        nk = "PASS" if sc["kept_names_numbers"] else "FAIL"
        lines.append(
            f"| `{r['id']}` | `{r['pair']}` | {r['category']} | {sc['meaning_1_5']}/5 | {nk} | {rk} | {gk} | {'; '.join(notes) or 'ok'} |"
        )

    worst = sorted(rows, key=lambda x: (x["scores"]["meaning_1_5"], int(x["scores"]["kept_names_numbers"]), -len(x["scores"]["foreign_chars"])))[:5]
    lines.extend(["", "## 5 Worst Failures (Verbatim)", ""])
    for w in worst:
        lines.append(f"- **`{w['id']}` (`{w['src_lang']}→{w['tgt_lang']}`, {w['scores']['meaning_1_5']}/5):**")
        lines.append(f"  - src: `{w['src_text']}`")
        lines.append(f"  - stt_in: `{w['stt_in']}`")
        lines.append(f"  - tgt: `{w['tgt_text']}`")
        lines.append(f"  - stt_back: `{w['stt_back']}`")
    REPORT_MD.write_text("\n".join(lines) + "\n", encoding="utf-8")


async def main() -> int:
    cfg = config.Settings.from_env()
    assert cfg.sarvam_api_key, "SARVAM_API_KEY not set"
    CACHE_DIR.mkdir(parents=True, exist_ok=True)
    pack = json.loads(PACK_PATH.read_text(encoding="utf-8"))
    items = pack["items"]

    start_usage = usage.summarize_usage(cfg.usage_path, starting_credits=cfg.starting_credits)
    start_credits = start_usage.today_credits

    premium = PremiumTTSClient(cfg)
    fallback_tr = TranslateClient(cfg)
    llm_tr = StreamingLLMTranslator(cfg, fallback_tr)

    rows: List[dict] = []
    try:
        for idx, item in enumerate(items, start=1):
            cur_usage = usage.summarize_usage(cfg.usage_path, starting_credits=cfg.starting_credits)
            spent = round(cur_usage.today_credits - start_credits, 4)
            if spent >= MAX_BUDGET_CREDITS:
                print(f"[BUDGET STOP] spent={spent} >= {MAX_BUDGET_CREDITS}; stopping at {item['id']}")
                break

            src_wav = CACHE_DIR / f"{item['id']}_src.wav"
            out_wav = CACHE_DIR / f"{item['id']}_out.wav"

            # Hop 1: source TEXT -> premium TTS (or flash/v3 fallback)
            src_pcm, src_tts_model = await synth_source_audio(item, cfg, premium, src_wav)
            await asyncio.sleep(0.18)

            # Hop 2: live STT on source audio
            stt_in, stt_in_ms = await run_stt_round(cfg, item["src_lang"], src_pcm, note=f"m28_sttin:{item['id']}")
            await asyncio.sleep(0.18)

            # Hop 3: live translate (real StreamingLLMTranslator + guards)
            tr_in = stt_in if stt_in else item["src_text"]
            tgt_text, tr_ms, tr_notes = await llm_tr.translate(
                tr_in,
                item["src_lang"],
                item["tgt_lang"],
                use_glossary=True,
                note=f"m28_tr:{item['id']}",
            )
            await asyncio.sleep(0.18)

            # Hop 4: live TTS on translated text
            out_pcm, live_tts_model, live_tts_ttfa = b"", "skipped", None
            if tgt_text.strip():
                out_pcm, live_tts_model, live_tts_ttfa = await synth_live_tts(cfg, item["tgt_lang"], tgt_text, out_wav)
                await asyncio.sleep(0.18)

            # Hop 5: STT back of output audio
            stt_back, stt_back_ms = "", 0.0
            if out_pcm:
                stt_back, stt_back_ms = await run_stt_round(cfg, item["tgt_lang"], out_pcm, note=f"m28_sttback:{item['id']}")
                await asyncio.sleep(0.18)

            scores = score_item(item, stt_in, tgt_text, stt_back)
            row = {
                "id": item["id"],
                "pair": item["pair"],
                "src_lang": item["src_lang"],
                "tgt_lang": item["tgt_lang"],
                "category": item["category"],
                "gloss_en": item["gloss_en"],
                "src_text": item["src_text"],
                "src_tts_model": src_tts_model,
                "stt_in": stt_in,
                "stt_in_ms": stt_in_ms,
                "tgt_text": tgt_text,
                "tr_ms": round(tr_ms, 1),
                "tr_notes": tr_notes,
                "live_tts_model": live_tts_model,
                "live_tts_ttfa_ms": live_tts_ttfa,
                "stt_back": stt_back,
                "stt_back_ms": stt_back_ms,
                "scores": scores,
            }
            rows.append(row)
            print(
                f"[{idx:02d}/{len(items)}] {item['id']} {item['src_lang']}->{item['tgt_lang']} "
                f"m={scores['meaning_1_5']}/5 kept={scores['kept_names_numbers']} "
                f"resp={scores['respect_ok']} gend={scores['gender_ok']} "
                f"for={scores['foreign_chars']} src={src_tts_model} tts={live_tts_model} "
                f"spent={spent:.2f}"
            )
    finally:
        await premium.close()
        await llm_tr.close()
        await fallback_tr.close()

    end_usage = usage.summarize_usage(cfg.usage_path, starting_credits=cfg.starting_credits)
    credits_delta = round(end_usage.today_credits - start_credits, 4)

    n = max(1, len(rows))
    kept_ok = sum(1 for r in rows if r["scores"]["kept_names_numbers"])
    resp_rows = [r for r in rows if r["scores"]["respect_ok"] is not None]
    resp_ok = sum(1 for r in resp_rows if r["scores"]["respect_ok"])
    gend_rows = [r for r in rows if r["scores"]["gender_ok"] is not None]
    gend_ok = sum(1 for r in gend_rows if r["scores"]["gender_ok"])
    foreign_n = sum(1 for r in rows if r["scores"]["foreign_chars"])

    by_pair: Dict[str, dict] = {}
    for pair in pack["pairs"]:
        pr = [r for r in rows if r["pair"] == pair]
        if not pr:
            continue
        p_resp = [r for r in pr if r["scores"]["respect_ok"] is not None]
        p_gend = [r for r in pr if r["scores"]["gender_ok"] is not None]
        by_pair[pair] = {
            "n": len(pr),
            "mean_meaning": round(sum(r["scores"]["meaning_1_5"] for r in pr) / len(pr), 2),
            "kept_ok": sum(1 for r in pr if r["scores"]["kept_names_numbers"]),
            "respect_ok": sum(1 for r in p_resp if r["scores"]["respect_ok"]),
            "respect_n": len(p_resp),
            "gender_ok": sum(1 for r in p_gend if r["scores"]["gender_ok"]),
            "gender_n": len(p_gend),
            "foreign_n": sum(1 for r in pr if r["scores"]["foreign_chars"]),
        }

    summary = {
        "count": len(rows),
        "mean_meaning": round(sum(r["scores"]["meaning_1_5"] for r in rows) / n, 2),
        "kept_names_numbers_ok": kept_ok,
        "kept_names_numbers_pct": round(100.0 * kept_ok / n, 1),
        "respect_ok": resp_ok,
        "respect_checked": len(resp_rows),
        "respect_ok_pct": round(100.0 * resp_ok / max(1, len(resp_rows)), 1),
        "gender_ok": gend_ok,
        "gender_checked": len(gend_rows),
        "gender_ok_pct": round(100.0 * gend_ok / max(1, len(gend_rows)), 1),
        "foreign_script_items": foreign_n,
        "credits_delta": credits_delta,
        "usage_line": end_usage.format_line(),
        "by_pair": by_pair,
    }

    REPORT_JSON.write_text(json.dumps({"summary": summary, "items": rows}, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    write_markdown_report(summary, rows)
    print("\n=== M28 IN-LAW SUMMARY ===")
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
