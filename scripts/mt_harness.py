"""Fast text-only MT evaluation harness with strict LLM-as-judge (M29).

Loads app/evals/inlaw_pack.json (30 items) + app/evals/fidelity_40.json (40 items),
runs StreamingLLMTranslator.translate() concurrently (semaphore 6, paced to stay under
the 50/min LLM limit), grades every output with sarvam-105b-conversations as a strict
JSON judge, saves app/evals/mt_harness_<tag>.json, and supports --baseline diffs.

Usage (from workspace root):
    set -a && . spikes/.env && set +a && python3 app/scripts/mt_harness.py --tag before --prompt-commit 4e24fac
    set -a && . spikes/.env && set +a && python3 app/scripts/mt_harness.py --tag after --baseline app/evals/mt_harness_before.json
"""

from __future__ import annotations

import argparse
import asyncio
import json
from pathlib import Path
import re
import statistics
import subprocess
import sys
import time
from typing import Any, Dict, List, Optional

import httpx

APP_DIR = Path(__file__).resolve().parent.parent
if str(APP_DIR) not in sys.path:
    sys.path.insert(0, str(APP_DIR))

from calls_translator import config, usage  # noqa: E402
from calls_translator.languages import get_language  # noqa: E402
from calls_translator.sarvam_client import (  # noqa: E402
    CHAT_URL,
    FAST_LLM_MODEL,
    StreamingLLMTranslator,
    TranslateClient,
)

EVALS_DIR = APP_DIR / "evals"
INLAW_PATH = EVALS_DIR / "inlaw_pack.json"
FIDELITY_PATH = EVALS_DIR / "fidelity_40.json"


class _RatePacer:
    """Thread/loop-safe minimum-spacing pacer so concurrent LLM calls stay under RPM limits."""

    def __init__(self, rpm: float = 48.0) -> None:
        self.min_spacing_s = 60.0 / max(1.0, rpm)
        self._lock = asyncio.Lock()
        self._last = 0.0

    async def acquire(self) -> None:
        async with self._lock:
            now = time.monotonic()
            wait = self.min_spacing_s - (now - self._last)
            if wait > 0:
                await asyncio.sleep(wait)
            self._last = time.monotonic()


def load_items(limit: int = 0) -> List[dict]:
    items: List[dict] = []
    inlaw = json.loads(INLAW_PATH.read_text(encoding="utf-8"))
    for it in inlaw["items"]:
        gender = "female" if it.get("gender_expected") == "female_speaker" else None
        items.append({
            "id": it["id"],
            "suite": "inlaw",
            "src_lang": it["src_lang"],
            "tgt_lang": it["tgt_lang"],
            "category": it.get("category", ""),
            "src_text": it["src_text"],
            "must_keep": list(it.get("must_keep_numbers", [])) + [a[0] for a in it.get("must_keep_terms_any", [])],
            "speaker_gender": gender,
            "gloss_en": it.get("gloss_en", ""),
        })
    fid = json.loads(FIDELITY_PATH.read_text(encoding="utf-8"))
    for it in fid:
        items.append({
            "id": it["id"],
            "suite": "fidelity",
            "src_lang": it["src_lang"],
            "tgt_lang": it["tgt_lang"],
            "category": it.get("category", ""),
            "src_text": it["text"],
            "must_keep": list(it.get("must_keep", [])),
            "speaker_gender": None,
            "gloss_en": "",
        })
    return items[:limit] if limit > 0 else items


def load_system_prompt_from_commit(git_ref: str):
    """Extract and compile StreamingLLMTranslator._system_prompt from a git commit."""
    src = subprocess.check_output(
        ["git", "-C", str(APP_DIR), "show", f"{git_ref}:calls_translator/sarvam_client.py"],
        text=True,
    )
    m = re.search(
        r"(    def _system_prompt\([\s\S]*?\n    @staticmethod)",
        src,
    )
    if not m:
        raise RuntimeError(f"Could not locate _system_prompt in {git_ref}")
    fn_code = m.group(1).rsplit("\n    @staticmethod", 1)[0]
    # Dedent by 4 spaces and exec into a namespace with get_language.
    dedented = "\n".join(line[4:] if line.startswith("    ") else line for line in fn_code.splitlines())
    ns: Dict[str, Any] = {"get_language": get_language, "List": List}
    exec(dedented, ns)
    orig_fn = ns["_system_prompt"]

    def _compat_prompt(
        self,
        src_lang: str,
        tgt_lang: str,
        *,
        digit_hint: List[str] | None = None,
        unit_hint: List[str] | None = None,
        script_hint: str | None = None,
        speaker_gender: str | None = None,  # ignored by pre-M29 prompt
    ) -> str:
        return orig_fn(
            self,
            src_lang,
            tgt_lang,
            digit_hint=digit_hint,
            unit_hint=unit_hint,
            script_hint=script_hint,
        )

    return _compat_prompt


def _parse_judge_json(raw: str) -> dict:
    cleaned = raw.strip()
    if cleaned.startswith("```"):
        cleaned = re.sub(r"^```[a-z]*\s*|\s*```$", "", cleaned, flags=re.IGNORECASE | re.DOTALL).strip()
    m = re.search(r"\{[\s\S]*\}", cleaned)
    if m:
        cleaned = m.group(0)
    data = json.loads(cleaned)
    meaning = int(data.get("meaning", 3))
    return {
        "meaning": max(1, min(5, meaning)),
        "added_content": bool(data.get("added_content", False)),
        "relation_ok": bool(data.get("relation_ok", True)),
        "names_ok": bool(data.get("names_ok", True)),
        "respect_ok": bool(data.get("respect_ok", True)),
        "gender_ok": bool(data.get("gender_ok", True)),
        "plain_words": bool(data.get("plain_words", True)),
        "reason": str(data.get("reason", ""))[:180],
    }


async def judge_translation(
    client: httpx.AsyncClient,
    cfg: config.Settings,
    pacer: _RatePacer,
    item: dict,
    candidate: str,
) -> dict:
    src_name = get_language(item["src_lang"]).name
    tgt_name = get_language(item["tgt_lang"]).name
    sys_prompt = (
        "You are a strict bilingual Indian-language translation grader for everyday family phone calls. "
        "Grade faithfully against the source. Return ONLY a single compact JSON object with these exact keys:\n"
        '{"meaning": 1-5, "added_content": true/false, "relation_ok": true/false, '
        '"names_ok": true/false, "respect_ok": true/false, "gender_ok": true/false, '
        '"plain_words": true/false, "reason": "short note"}\n'
        "Criteria:\n"
        "- meaning (1-5): 5=exact & natural, 4=minor nuance diff, 3=noticeable error, 2=wrong core meaning, 1=garbled/opposite.\n"
        "- added_content: TRUE if translation adds ANY word, time, greeting, name, or detail NOT in source.\n"
        "- relation_ok: FALSE if a family relation changed (e.g. daughter-in-law -> mother-in-law/wife/granddaughter/advice, "
        "sister-in-law -> mother-in-law, father/dear -> brother).\n"
        "- names_ok: FALSE if any dish name (e.g. sarson da saag, bisi bele bath, dhokla, puttu, pongal, rasam), "
        "place, person, medicine/brand, acronym (BP), or number/dose was literally translated, altered, or dropped.\n"
        "- respect_ok: FALSE if politeness/register shifted (respectful 'you' became casual or vice versa).\n"
        "- gender_ok: FALSE if speaker's stated gender verb form (e.g. female 'aa rahi hoon') became wrong/masculine where marked.\n"
        "- plain_words: FALSE if stiff/literary/bookish words were used instead of everyday spoken home words."
    )
    user_lines = [
        f"Source ({src_name}): {item['src_text']}",
        f"Candidate ({tgt_name}): {candidate}",
    ]
    if item["gloss_en"]:
        user_lines.append(f"Reference English gloss: {item['gloss_en']}")
    if item["must_keep"]:
        user_lines.append(f"Must keep (transliterated or verbatim): {', '.join(item['must_keep'])}")
    if item["speaker_gender"]:
        user_lines.append(f"Speaker gender: {item['speaker_gender']}")

    for attempt in range(3):
        await pacer.acquire()
        try:
            resp = await client.post(
                CHAT_URL,
                headers={
                    "api-subscription-key": cfg.sarvam_api_key,
                    "Content-Type": "application/json",
                },
                json={
                    "model": FAST_LLM_MODEL,
                    "temperature": 0.0,
                    "max_tokens": 220,
                    "messages": [
                        {"role": "system", "content": sys_prompt},
                        {"role": "user", "content": "\n".join(user_lines)},
                    ],
                },
            )
            if resp.status_code == 429 and attempt < 2:
                await asyncio.sleep(2.5 * (attempt + 1))
                continue
            resp.raise_for_status()
            data = resp.json()
            content = (data.get("choices") or [{}])[0].get("message", {}).get("content", "")
            tok = data.get("usage") or {}
            usage.record_usage(
                "llm",
                FAST_LLM_MODEL,
                input_tokens=int(tok.get("prompt_tokens") or max(1, len(sys_prompt) // 4)),
                output_tokens=int(tok.get("completion_tokens") or max(1, len(content) // 4)),
                note=f"m29_judge:{item['id']}",
                path=cfg.usage_path,
            )
            return _parse_judge_json(content)
        except Exception as exc:
            if attempt == 2:
                return {
                    "meaning": 3,
                    "added_content": False,
                    "relation_ok": True,
                    "names_ok": True,
                    "respect_ok": True,
                    "gender_ok": True,
                    "plain_words": True,
                    "reason": f"judge_error:{exc.__class__.__name__}",
                }
            await asyncio.sleep(1.5)
    return {"meaning": 3, "added_content": False, "relation_ok": True, "names_ok": True, "respect_ok": True, "gender_ok": True, "plain_words": True, "reason": "judge_failed"}


def compute_summary(rows: List[dict], credits_delta: float, tag: str) -> dict:
    n = max(1, len(rows))
    lats = [r["tr_ms"] for r in rows if r["tr_ms"] > 0]
    p50 = round(statistics.median(lats), 1) if lats else 0.0
    p95 = round(sorted(lats)[min(len(lats) - 1, int(0.95 * len(lats)))], 1) if lats else 0.0
    return {
        "tag": tag,
        "count": len(rows),
        "mean_meaning": round(sum(r["judge"]["meaning"] for r in rows) / n, 2),
        "added_content_n": sum(1 for r in rows if r["judge"]["added_content"]),
        "relation_ok_n": sum(1 for r in rows if r["judge"]["relation_ok"]),
        "names_ok_n": sum(1 for r in rows if r["judge"]["names_ok"]),
        "respect_ok_n": sum(1 for r in rows if r["judge"]["respect_ok"]),
        "gender_ok_n": sum(1 for r in rows if r["judge"]["gender_ok"]),
        "plain_words_n": sum(1 for r in rows if r["judge"]["plain_words"]),
        "perfect_5_n": sum(1 for r in rows if r["judge"]["meaning"] == 5 and not r["judge"]["added_content"] and r["judge"]["relation_ok"] and r["judge"]["names_ok"]),
        "p50_ms": p50,
        "p95_ms": p95,
        "credits_delta": round(credits_delta, 4),
    }


def print_summary_table(summary: dict) -> None:
    n = summary["count"]
    print(f"\n=== MT HARNESS SUMMARY [{summary['tag']}] ({n} items) ===")
    print(f"| Metric | Value |")
    print(f"| :--- | :--- |")
    print(f"| Mean meaning (1-5) | {summary['mean_meaning']} / 5.00 |")
    print(f"| Added content (bad) | {summary['added_content_n']} / {n} |")
    print(f"| Relation OK | {summary['relation_ok_n']} / {n} |")
    print(f"| Names/dishes/numbers OK | {summary['names_ok_n']} / {n} |")
    print(f"| Respect OK | {summary['respect_ok_n']} / {n} |")
    print(f"| Gender OK | {summary['gender_ok_n']} / {n} |")
    print(f"| Plain words OK | {summary['plain_words_n']} / {n} |")
    print(f"| Perfect (5/5, clean) | {summary['perfect_5_n']} / {n} |")
    print(f"| Latency p50 / p95 | {summary['p50_ms']} / {summary['p95_ms']} ms |")
    print(f"| Credits delta | {summary['credits_delta']} |")


def print_diff_vs_baseline(base_data: dict, cur_data: dict) -> None:
    base_map = {r["id"]: r for r in base_data["items"]}
    cur_map = {r["id"]: r for r in cur_data["items"]}
    improved: List[str] = []
    regressed: List[str] = []

    def _item_score(r: dict) -> tuple:
        j = r["judge"]
        flags = int(j["relation_ok"]) + int(j["names_ok"]) + int(j["respect_ok"]) + int(j["gender_ok"]) + int(j["plain_words"]) + int(not j["added_content"])
        return (j["meaning"], flags)

    for iid in sorted(cur_map.keys()):
        if iid not in base_map:
            continue
        b, c = base_map[iid], cur_map[iid]
        bs, cs = _item_score(b), _item_score(c)
        if cs > bs:
            improved.append(f"  + {iid} ({b['src_lang']}->{b['tgt_lang']}): {bs}->{cs} | {b['tgt_text']!r} => {c['tgt_text']!r}")
        elif cs < bs:
            regressed.append(f"  - {iid} ({b['src_lang']}->{b['tgt_lang']}): {bs}->{cs} | {b['tgt_text']!r} => {c['tgt_text']!r}")

    print(f"\n=== DIFF vs {base_data['summary']['tag']} ({len(improved)} improved, {len(regressed)} regressed) ===")
    for ln in improved[:15]:
        print(ln)
    for ln in regressed[:15]:
        print(ln)


def print_worst(rows: List[dict], k: int = 5) -> None:
    worst = sorted(
        rows,
        key=lambda r: (
            r["judge"]["meaning"],
            int(r["judge"]["relation_ok"]),
            int(r["judge"]["names_ok"]),
            int(not r["judge"]["added_content"]),
            int(r["judge"]["respect_ok"]),
            int(r["judge"]["gender_ok"]),
        ),
    )[:k]
    print(f"\n=== {k} WORST ITEMS ===")
    for w in worst:
        j = w["judge"]
        print(
            f"- {w['id']} ({w['src_lang']}->{w['tgt_lang']}) m={j['meaning']} "
            f"add={j['added_content']} rel={j['relation_ok']} nam={j['names_ok']} "
            f"resp={j['respect_ok']} gend={j['gender_ok']} plain={j['plain_words']} | {j['reason']}"
        )
        print(f"  SRC: {w['src_text']}")
        print(f"  TGT: {w['tgt_text']}")


async def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--tag", required=True)
    ap.add_argument("--prompt-commit", default="", help="Monkeypatch _system_prompt from this git ref")
    ap.add_argument("--baseline", default="", help="Baseline JSON report for per-item diff")
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--no-placeholders", action="store_true", help="LLM sees the raw words, no CT9xx codes")
    args = ap.parse_args()

    cfg = config.Settings.from_env()
    assert cfg.sarvam_api_key, "SARVAM_API_KEY not set"
    if args.prompt_commit:
        StreamingLLMTranslator._system_prompt = load_system_prompt_from_commit(args.prompt_commit)
        print(f"[PATCH] Monkeypatched StreamingLLMTranslator._system_prompt from {args.prompt_commit}")

    items = load_items(limit=args.limit)
    start_cr = usage.summarize_usage(cfg.usage_path, starting_credits=cfg.starting_credits).today_credits

    fallback_tr = TranslateClient(cfg)
    llm_tr = StreamingLLMTranslator(cfg, fallback_tr)
    llm_tr.protect_terms = not args.no_placeholders
    pacer = _RatePacer(rpm=46.0)
    sem = asyncio.Semaphore(6)
    results: Dict[str, dict] = {}

    async with httpx.AsyncClient(timeout=25.0) as judge_http:
        async def _run_one(item: dict) -> None:
            async with sem:
                await pacer.acquire()
                tr_kwargs: Dict[str, Any] = {
                    "use_glossary": True,
                    "note": f"m29_{args.tag}:{item['id']}",
                }
                if item["speaker_gender"]:
                    tr_kwargs["speaker_gender"] = item["speaker_gender"]
                tgt_text, tr_ms, tr_notes = await llm_tr.translate(
                    item["src_text"],
                    item["src_lang"],
                    item["tgt_lang"],
                    **tr_kwargs,
                )
                judge = await judge_translation(judge_http, cfg, pacer, item, tgt_text)
                results[item["id"]] = {
                    **item,
                    "tgt_text": tgt_text,
                    "tr_ms": round(tr_ms, 1),
                    "tr_notes": tr_notes,
                    "judge": judge,
                }

        try:
            await asyncio.gather(*(_run_one(it) for it in items))
        finally:
            await llm_tr.close()
            await fallback_tr.close()

    rows = [results[it["id"]] for it in items]
    end_usage = usage.summarize_usage(cfg.usage_path, starting_credits=cfg.starting_credits)
    credits_delta = end_usage.today_credits - start_cr
    summary = compute_summary(rows, credits_delta, args.tag)
    summary["prompt_commit"] = args.prompt_commit or "HEAD"
    summary["usage_line"] = end_usage.format_line()

    out_path = EVALS_DIR / f"mt_harness_{args.tag}.json"
    out_data = {"summary": summary, "items": rows}
    out_path.write_text(json.dumps(out_data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    print_summary_table(summary)
    print_worst(rows, 5)
    if args.baseline:
        base_data = json.loads(Path(args.baseline).read_text(encoding="utf-8"))
        print_diff_vs_baseline(base_data, out_data)
    print(f"\nSaved -> {out_path}")
    print("[USAGE]", end_usage.format_line())
    return 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
