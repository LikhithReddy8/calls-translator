"""Pure low-latency primitives: echo gate, clause splitter, speculative tracker, latency HUD, judge caps."""

from __future__ import annotations

from collections import deque
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
import re
import time
from typing import Deque, Dict, List, Optional, Tuple

IST = timezone(timedelta(hours=5, minutes=30))


class EchoGate:
    """Server-side half-duplex mute + playback hangover gate."""

    def __init__(self, hangover_ms: int = 250) -> None:
        self.hangover_s = max(0, hangover_ms) / 1000.0
        self.muted = False
        self.gate_until = 0.0
        self.forwarded_frames = 0
        self.dropped_frames = 0

    def trigger_playback(self, duration_s: float, now: float | None = None) -> None:
        ts = time.monotonic() if now is None else now
        self.gate_until = max(self.gate_until, ts + max(0.0, duration_s) + self.hangover_s)

    def is_gated(self, now: float | None = None) -> bool:
        ts = time.monotonic() if now is None else now
        return self.muted or (ts < self.gate_until)

    def allow(self, now: float | None = None) -> bool:
        if self.is_gated(now):
            self.dropped_frames += 1
            return False
        self.forwarded_frames += 1
        return True

    def snapshot(self, now: float | None = None) -> dict:
        ts = time.monotonic() if now is None else now
        return {
            "muted": self.muted,
            "gated": self.is_gated(ts),
            "hangover_ms_left": max(0, round((self.gate_until - ts) * 1000)),
            "forwarded_frames": self.forwarded_frames,
            "dropped_frames": self.dropped_frames,
        }


# Clause-level boundaries suitable for streaming translated text into Bulbul WS early
_CLAUSE_BOUNDARY_RE = re.compile(r"(?<=[,.;:!?।॥])\s+")


def split_clauses(text: str, *, min_chars: int = 12) -> List[str]:
    """Split a sentence into natural speakable clauses so TTS starts on clause 1."""
    cleaned = " ".join(text.strip().split())
    if not cleaned:
        return []
    parts = [p.strip() for p in _CLAUSE_BOUNDARY_RE.split(cleaned) if p.strip()]
    if len(parts) <= 1:
        return [cleaned]
    merged: List[str] = []
    for part in parts:
        if merged and len(merged[-1]) < min_chars:
            merged[-1] = f"{merged[-1]} {part}"
        else:
            merged.append(part)
    return merged


@dataclass
class SpeculativeDecision:
    action: str  # "wait" | "speculate" | "commit_hit" | "commit_patch"
    text: str
    reason: str = ""


class SpeculativeTracker:
    """Starts translation/TTS on stable partials and reconciles cleanly on final.

    If a partial stays unchanged across `min_stable` consecutive updates (and meets
    `min_words`), emit `speculate`. On `final`: if it matches the speculated text
    (ignoring case/punctuation/whitespace), emit `commit_hit` (0 ms extra work!);
    otherwise emit `commit_patch` so the caller cancels/updates audio.
    """

    def __init__(self, min_stable: int = 2, min_words: int = 2) -> None:
        self.min_stable = max(1, min_stable)
        self.min_words = max(1, min_words)
        self._last_norm = ""
        self._repeat_count = 0
        self._speculated_text: Optional[str] = None
        self._speculated_norm: Optional[str] = None

    @staticmethod
    def _norm(text: str) -> str:
        t = re.sub(r"[^\w\s\u0900-\u0DFF]", "", text.lower(), flags=re.UNICODE)
        return " ".join(t.split())

    def reset(self) -> None:
        self._last_norm = ""
        self._repeat_count = 0
        self._speculated_text = None
        self._speculated_norm = None

    def on_partial(self, text: str) -> SpeculativeDecision:
        cleaned = text.strip()
        norm = self._norm(cleaned)
        if not norm or len(norm.split()) < self.min_words:
            return SpeculativeDecision("wait", cleaned, "too_short")
        if norm == self._last_norm:
            self._repeat_count += 1
        else:
            self._last_norm = norm
            self._repeat_count = 1
        if self._speculated_norm == norm:
            return SpeculativeDecision("wait", cleaned, "already_speculated")
        if self._repeat_count >= self.min_stable:
            self._speculated_text = cleaned
            self._speculated_norm = norm
            return SpeculativeDecision("speculate", cleaned, f"stable_x{self._repeat_count}")
        return SpeculativeDecision("wait", cleaned, f"count_{self._repeat_count}")

    def on_final(self, text: str) -> SpeculativeDecision:
        cleaned = text.strip()
        norm = self._norm(cleaned)
        had_spec = self._speculated_norm
        self.reset()
        if had_spec is not None and had_spec == norm:
            return SpeculativeDecision("commit_hit", cleaned, "matched_speculation")
        if had_spec is not None:
            return SpeculativeDecision("commit_patch", cleaned, "diverged_from_speculation")
        return SpeculativeDecision("commit_patch", cleaned, "no_speculation")


_TERMINAL_PUNCT_RE = re.compile(r"[.?!।॥]\s*$")


class UtteranceBuffer:
    """Merges consecutive STT finals split by aggressive VAD (e.g. 280ms).

    If a final ends cleanly with terminal punctuation (., ?, !, ।, ॥), emit it
    immediately (0 ms added latency). Otherwise hold briefly up to `window_ms`
    so a continuation final like "lunch, Ajji?" merges with "Did you eat".
    """

    def __init__(self, window_ms: int = 600) -> None:
        self.window_s = max(0, window_ms) / 1000.0
        self._parts: List[str] = []
        self._deadline: float = 0.0

    def has_pending(self) -> bool:
        return bool(self._parts)

    def push_final(self, text: str, *, now: float | None = None) -> Optional[str]:
        """Add a final chunk; return merged utterance immediately if complete."""
        cleaned = " ".join(text.strip().split())
        if not cleaned:
            return None
        ts = time.monotonic() if now is None else now
        self._parts.append(cleaned)
        if _TERMINAL_PUNCT_RE.search(cleaned):
            return self.flush()
        self._deadline = ts + self.window_s
        return None

    def extend_on_speech(self, *, now: float | None = None) -> None:
        """If VAD detects speech restarting within the merge window, hold a bit longer."""
        if not self._parts:
            return
        ts = time.monotonic() if now is None else now
        self._deadline = max(self._deadline, ts + self.window_s)

    def remaining_s(self, *, now: float | None = None) -> float:
        if not self._parts:
            return 0.0
        ts = time.monotonic() if now is None else now
        return max(0.0, self._deadline - ts)

    def flush(self) -> Optional[str]:
        if not self._parts:
            return None
        merged = " ".join(self._parts)
        self._parts.clear()
        self._deadline = 0.0
        return merged


@dataclass
class TurnMetric:
    direction: str          # "direct" (X->en) or "translate" (lang_a->lang_b)
    src_lang: str
    tgt_lang: str
    eos_to_first_audio_ms: float
    stt_final_ms: float = 0.0
    translate_ms: float = 0.0
    tts_ttfa_ms: float = 0.0
    speculative_hit: bool = False
    ts: float = field(default_factory=time.time)

    def to_dict(self) -> dict:
        return {
            "direction": self.direction,
            "src_lang": self.src_lang,
            "tgt_lang": self.tgt_lang,
            "eos_to_first_audio_ms": round(self.eos_to_first_audio_ms),
            "stt_final_ms": round(self.stt_final_ms),
            "translate_ms": round(self.translate_ms),
            "tts_ttfa_ms": round(self.tts_ttfa_ms),
            "speculative_hit": self.speculative_hit,
        }


class LatencyTracker:
    """Tracks per-turn ms latencies and computes p50/p95 for the live HUD."""

    def __init__(self, window: int = 200) -> None:
        self._samples: Dict[str, Deque[float]] = {
            "direct": deque(maxlen=window),
            "translate": deque(maxlen=window),
            "tts_ttfa": deque(maxlen=window),
        }
        self.last_turn: Optional[TurnMetric] = None

    def record(self, metric: TurnMetric) -> None:
        self.last_turn = metric
        bucket = "direct" if metric.direction == "direct" else "translate"
        self._samples[bucket].append(metric.eos_to_first_audio_ms)
        if metric.tts_ttfa_ms > 0:
            self._samples["tts_ttfa"].append(metric.tts_ttfa_ms)

    @staticmethod
    def _percentile(vals: List[float], pct: float) -> Optional[int]:
        if not vals:
            return None
        s = sorted(vals)
        idx = min(len(s) - 1, max(0, int(round((pct / 100.0) * (len(s) - 1)))))
        return round(s[idx])

    def snapshot(self) -> dict:
        out: dict = {"last": self.last_turn.to_dict() if self.last_turn else None}
        for key, dq in self._samples.items():
            vals = list(dq)
            out[key] = {
                "count": len(vals),
                "p50_ms": self._percentile(vals, 50),
                "p95_ms": self._percentile(vals, 95),
            }
        return out


class JudgeLimiter:
    """Hosted demo protection: daily cap, per-IP cap, max duration, and kill switch."""

    def __init__(
        self,
        *,
        max_daily_calls: int = 20,
        max_calls_per_ip_day: int = 10,
        max_call_seconds: int = 180,
        disabled: bool = False,
    ) -> None:
        self.max_daily_calls = max_daily_calls
        self.max_calls_per_ip_day = max_calls_per_ip_day
        self.max_call_seconds = max_call_seconds
        self.disabled = disabled
        self._day = datetime.now(IST).strftime("%Y-%m-%d")
        self._total_today = 0
        self._by_ip: Dict[str, int] = {}

    def _roll_day(self, day: str | None = None) -> None:
        cur = day or datetime.now(IST).strftime("%Y-%m-%d")
        if cur != self._day:
            self._day = cur
            self._total_today = 0
            self._by_ip.clear()

    def check_and_allow(self, client_ip: str, *, day: str | None = None) -> Tuple[bool, str]:
        self._roll_day(day)
        if self.disabled:
            return False, "Demo is temporarily paused by the operator. Try again shortly."
        if self._total_today >= self.max_daily_calls:
            return False, f"Daily demo limit ({self.max_daily_calls} calls) reached. Resets at midnight IST."
        ip_count = self._by_ip.get(client_ip, 0)
        if ip_count >= self.max_calls_per_ip_day:
            return False, f"Per-device demo limit ({self.max_calls_per_ip_day} calls/day) reached."
        self._total_today += 1
        self._by_ip[client_ip] = ip_count + 1
        return True, ""

    def status(self, *, day: str | None = None) -> dict:
        self._roll_day(day)
        return {
            "disabled": self.disabled,
            "date": self._day,
            "calls_today": self._total_today,
            "max_daily_calls": self.max_daily_calls,
            "max_calls_per_ip_day": self.max_calls_per_ip_day,
            "max_call_seconds": self.max_call_seconds,
        }
