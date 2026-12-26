"""Append-only Sarvam API usage meter and credit budget tracker.

Every Sarvam call appends one JSON line to app/usage.jsonl:
  {"ts": ..., "date": "YYYY-MM-DD", "api": ..., "model": ..., "units": ..., "est_credits": ...}

CLI:
  python3 -m app.usage                 # from workspace root
  python3 -m calls_translator.usage    # from app/
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
import sys
import threading

IST = timezone(timedelta(hours=5, minutes=30))
DEFAULT_USAGE_PATH = Path(__file__).resolve().parent.parent / "usage.jsonl"

# Verified cost assumptions (1 credit = INR 1)
STT_PER_MINUTE = 0.50
TTS_PER_1K_CHARS = 2.00
TRANSLATE_PER_1K_CHARS = 2.00
LLM_IN_PER_1M_TOKENS = 10.00
LLM_OUT_PER_1M_TOKENS = 25.00

STARTING_CREDITS = 1100.0
FREEZE_THRESHOLD = 520.0
FINAL_DAY_DATE = "2026-12-29"
DAILY_BUILD_CAP = 120.0
DAILY_FINAL_CAP = 100.0

_LOCK = threading.Lock()


def estimate_credits(
    api: str,
    *,
    audio_sec: float = 0.0,
    chars: int = 0,
    input_tokens: int = 0,
    output_tokens: int = 0,
) -> float:
    if api == "stt":
        return round((max(0.0, audio_sec) / 60.0) * STT_PER_MINUTE, 6)
    if api == "tts":
        return round((max(0, chars) / 1000.0) * TTS_PER_1K_CHARS, 6)
    if api == "translate":
        return round((max(0, chars) / 1000.0) * TRANSLATE_PER_1K_CHARS, 6)
    if api == "llm":
        return round(
            (max(0, input_tokens) / 1_000_000.0) * LLM_IN_PER_1M_TOKENS
            + (max(0, output_tokens) / 1_000_000.0) * LLM_OUT_PER_1M_TOKENS,
            6,
        )
    return 0.0


def record_usage(
    api: str,
    model: str,
    *,
    audio_sec: float = 0.0,
    chars: int = 0,
    input_tokens: int = 0,
    output_tokens: int = 0,
    note: str = "",
    path: Path | None = None,
    now: datetime | None = None,
) -> dict:
    ts_dt = (now or datetime.now(IST)).astimezone(IST)
    est = estimate_credits(
        api,
        audio_sec=audio_sec,
        chars=chars,
        input_tokens=input_tokens,
        output_tokens=output_tokens,
    )
    row = {
        "ts": ts_dt.isoformat(timespec="seconds"),
        "date": ts_dt.strftime("%Y-%m-%d"),
        "api": api,
        "model": model,
        "audio_sec": round(audio_sec, 3) if audio_sec else 0,
        "chars": int(chars),
        "input_tokens": int(input_tokens),
        "output_tokens": int(output_tokens),
        "est_credits": est,
    }
    if note:
        row["note"] = note
    target = path or DEFAULT_USAGE_PATH
    target.parent.mkdir(parents=True, exist_ok=True)
    with _LOCK:
        with target.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(row, ensure_ascii=False) + "\n")
    from .budget import add_spend
    add_spend(est)
    return row


@dataclass(frozen=True)
class UsageSummary:
    date: str
    today_credits: float
    total_credits: float
    remaining_credits: float
    daily_cap: float
    today_calls: int
    total_calls: int
    by_api: dict[str, float]
    freeze_active: bool
    daily_cap_reached: bool

    def format_line(self) -> str:
        flags = []
        if self.freeze_active:
            flags.append("FREEZE(<520)")
        if self.daily_cap_reached:
            flags.append("DAILY_CAP_REACHED")
        flag_str = f" [{', '.join(flags)}]" if flags else ""
        return (
            f"usage ({self.date}): today={self.today_credits:.4f}/{self.daily_cap:.0f} "
            f"({self.today_calls} calls) | total={self.total_credits:.4f} | "
            f"remaining={self.remaining_credits:.4f}/{STARTING_CREDITS:.0f}{flag_str}"
        )


def daily_cap_for(date_str: str) -> float:
    return DAILY_FINAL_CAP if date_str >= FINAL_DAY_DATE else DAILY_BUILD_CAP


def summarize_usage(
    path: Path | None = None,
    *,
    date_str: str | None = None,
    starting_credits: float = STARTING_CREDITS,
) -> UsageSummary:
    today = date_str or datetime.now(IST).strftime("%Y-%m-%d")
    target = path or DEFAULT_USAGE_PATH
    today_sum = 0.0
    total_sum = 0.0
    today_calls = 0
    total_calls = 0
    by_api: dict[str, float] = {}

    if target.is_file():
        for raw in target.read_text(encoding="utf-8").splitlines():
            raw = raw.strip()
            if not raw:
                continue
            try:
                rec = json.loads(raw)
            except json.JSONDecodeError:
                continue
            cost = float(rec.get("est_credits", 0.0))
            api = str(rec.get("api", "unknown"))
            total_sum += cost
            total_calls += 1
            by_api[api] = round(by_api.get(api, 0.0) + cost, 6)
            if rec.get("date") == today:
                today_sum += cost
                today_calls += 1

    remaining = max(0.0, starting_credits - total_sum)
    cap = daily_cap_for(today)
    freeze = (today < FINAL_DAY_DATE) and (remaining < FREEZE_THRESHOLD)
    return UsageSummary(
        date=today,
        today_credits=round(today_sum, 4),
        total_credits=round(total_sum, 4),
        remaining_credits=round(remaining, 4),
        daily_cap=cap,
        today_calls=today_calls,
        total_calls=total_calls,
        by_api=by_api,
        freeze_active=freeze,
        daily_cap_reached=today_sum >= cap,
    )


def summarize_cost_per_minute(path: Path | None = None) -> dict:
    """Compute real call unit economics (INR/min) from room:* rows in usage.jsonl.

    Each two-way call opens two STT streams, so total `stt_audio_sec` across both legs
    corresponds to approximately `stt_audio_sec / 2` wall-clock two-way call minutes.
    """
    target = path or DEFAULT_USAGE_PATH
    rooms: dict[str, dict] = {}
    if target.is_file():
        for raw in target.read_text(encoding="utf-8").splitlines():
            raw = raw.strip()
            if not raw:
                continue
            try:
                rec = json.loads(raw)
            except json.JSONDecodeError:
                continue
            note = str(rec.get("note", ""))
            if not note.startswith("room:"):
                continue
            parts = note.split(":")
            rid = parts[1] if len(parts) > 1 else "unknown"
            bucket = rooms.setdefault(
                rid,
                {"stt_sec": 0.0, "credits": 0.0, "by_api": {}, "calls": 0, "stt_legs": set()},
            )
            cost = float(rec.get("est_credits", 0.0))
            api = str(rec.get("api", "unknown"))
            bucket["credits"] += cost
            bucket["by_api"][api] = bucket["by_api"].get(api, 0.0) + cost
            bucket["calls"] += 1
            if api == "stt":
                bucket["stt_sec"] += float(rec.get("audio_sec", 0.0))
                if len(parts) > 2:
                    bucket["stt_legs"].add(parts[2])

    total_stt_sec = sum(r["stt_sec"] for r in rooms.values())
    total_credits = sum(r["credits"] for r in rooms.values())
    by_api_total: dict[str, float] = {}
    for r in rooms.values():
        for k, v in r["by_api"].items():
            by_api_total[k] = round(by_api_total.get(k, 0.0) + v, 6)

    leg_min = total_stt_sec / 60.0
    twoway_min = leg_min / 2.0
    full_twoway = [r for r in rooms.values() if len(r["stt_legs"]) >= 2 and r["stt_sec"] >= 60.0]
    full_min = sum(r["stt_sec"] for r in full_twoway) / 120.0
    full_credits = sum(r["credits"] for r in full_twoway)

    return {
        "rooms_analyzed": len(rooms),
        "total_stt_leg_min": round(leg_min, 2),
        "est_twoway_call_min": round(twoway_min, 2),
        "total_room_credits": round(total_credits, 4),
        "inr_per_stt_leg_min": round(total_credits / leg_min, 2) if leg_min > 0 else 0.0,
        "inr_per_twoway_call_min": round(total_credits / twoway_min, 2) if twoway_min > 0 else 0.0,
        "full_calls_ge_30s": len(full_twoway),
        "full_calls_inr_per_min": round(full_credits / full_min, 2) if full_min > 0 else 0.0,
        "by_api": by_api_total,
    }


def main(argv: list[str] | None = None) -> int:
    args = argv or sys.argv[1:]
    summary = summarize_usage()
    print(summary.format_line())
    if summary.by_api:
        breakdown = ", ".join(f"{k}={v:.4f}" for k, v in sorted(summary.by_api.items()))
        print(f"by_api: {breakdown}")
    if "--cost" in args:
        cost = summarize_cost_per_minute()
        print(
            f"cost_per_min: rooms={cost['rooms_analyzed']} "
            f"leg_min={cost['total_stt_leg_min']} twoway_min={cost['est_twoway_call_min']} "
            f"INR/twoway_min={cost['inr_per_twoway_call_min']:.2f} "
            f"(>=30s 2-leg calls: {cost['full_calls_inr_per_min']:.2f} INR/min, n={cost['full_calls_ge_30s']})"
        )
    if "--json" in args:
        payload = dict(summary.__dict__)
        if "--cost" in args:
            payload["cost_per_minute"] = summarize_cost_per_minute()
        print(json.dumps(payload, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
