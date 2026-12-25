"""Pick the best translation model for each language direction, live.

Two inputs decide the model:

1. A measured routing table (evals/routing_table.json, produced by
   scripts/mt_route_table.py). For each direction it lists candidate models
   best-first by judged quality, with latency as the tie-break. Nothing here is a
   hand-written word list; the order comes from the harness.
2. Live health. Each model keeps a smoothed first-token latency and a count of
   recent errors. A model that errors twice in a minute, or whose first token is
   consistently slower than `slow_ms`, is benched for `cooldown_s` and the next
   candidate takes over. It comes back automatically when the cooldown ends.

If the table is missing, built-in defaults reproduce the earlier measured
routing: Indian<->Indian goes to Gemma 4 on Token Factory, anything with
English goes to sarvam-105b.
"""
from __future__ import annotations

import json
import os
import threading
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, List, Optional, Tuple

V1_CHAT_URL = "https://api.sarvam.ai/v1/chat/completions"
V2_CHAT_URL = "https://api.sarvam.ai/v2/chat/completions"
SARVAM_105B = "sarvam-105b-conversations"
GEMMA4 = "gemma4"

# Which endpoint serves which model.
MODEL_URLS: Dict[str, str] = {
    SARVAM_105B: V1_CHAT_URL,
    GEMMA4: V2_CHAT_URL,
}

DEFAULT_TABLE_PATH = Path(__file__).resolve().parent.parent / "evals" / "routing_table.json"


def _is_english(lang: str) -> bool:
    return lang in ("en-IN", "unknown")


def default_order(src_lang: str, tgt_lang: str) -> List[str]:
    if not _is_english(src_lang) and not _is_english(tgt_lang):
        return [GEMMA4, SARVAM_105B]
    return [SARVAM_105B, GEMMA4]


@dataclass
class _Health:
    ewma_ms: Optional[float] = None
    errors: List[float] = field(default_factory=list)
    benched_until: float = 0.0


class ModelRouter:
    def __init__(
        self,
        table_path: Optional[Path] = None,
        *,
        slow_ms: float = 900.0,
        error_window_s: float = 60.0,
        max_errors: int = 2,
        cooldown_s: float = 60.0,
        alpha: float = 0.3,
        clock=time.monotonic,
    ) -> None:
        self.slow_ms = slow_ms
        self.error_window_s = error_window_s
        self.max_errors = max_errors
        self.cooldown_s = cooldown_s
        self.alpha = alpha
        self._clock = clock
        self._lock = threading.Lock()
        self._health: Dict[str, _Health] = {}
        self.routes: Dict[str, List[str]] = {}
        self._load(table_path or Path(os.environ.get("ROUTING_TABLE", DEFAULT_TABLE_PATH)))

    def _load(self, path: Path) -> None:
        try:
            data = json.loads(Path(path).read_text())
        except (OSError, ValueError):
            return
        for key, entry in (data.get("routes") or {}).items():
            order = [m for m in (entry or {}).get("order", []) if m in MODEL_URLS]
            if not order or ">" not in key:
                continue
            src, tgt = key.split(">", 1)
            default = default_order(src, tgt)
            scores = (entry or {}).get("scores") or {}
            if order[0] != default[0] and scores and not self._clear_win(scores, order[0], default[0]):
                order = default  # small samples: switch only on a clear measured win
            self.routes[key] = order

    MIN_MEANING_GAIN = 0.3
    MIN_FEWER_ADDITIONS = 2
    # A 6-item win flipped two directions that then added words on the 70-item harness,
    # so a switch away from the default needs at least this many judged items.
    MIN_ITEMS = 12

    @classmethod
    def _clear_win(cls, scores: Dict[str, Dict[str, float]], challenger: str, incumbent: str) -> bool:
        c, i = scores.get(challenger), scores.get(incumbent)
        if not c or not i:
            return True  # no numbers to argue with: trust the table's order
        if min(int(c.get("n", 0)), int(i.get("n", 0))) < cls.MIN_ITEMS:
            return False
        gain = float(c.get("meaning", 0)) - float(i.get("meaning", 0))
        fewer_added = float(i.get("added", 0)) - float(c.get("added", 0))
        return gain >= cls.MIN_MEANING_GAIN or (fewer_added >= cls.MIN_FEWER_ADDITIONS and gain >= 0)

    def candidates(self, src_lang: str, tgt_lang: str) -> List[str]:
        order = self.routes.get(f"{src_lang}>{tgt_lang}") or default_order(src_lang, tgt_lang)
        # Every known model stays available as a last resort.
        return order + [m for m in default_order(src_lang, tgt_lang) if m not in order]

    def _h(self, model: str) -> _Health:
        return self._health.setdefault(model, _Health())

    def is_benched(self, model: str) -> bool:
        with self._lock:
            return self._h(model).benched_until > self._clock()

    def pick(self, src_lang: str, tgt_lang: str) -> Tuple[str, str]:
        """(model, url) for this direction right now."""
        cands = self.candidates(src_lang, tgt_lang)
        for m in cands:
            if not self.is_benched(m):
                return m, MODEL_URLS[m]
        return cands[0], MODEL_URLS[cands[0]]  # everything benched: use the measured best

    def next_after(self, model: str, src_lang: str, tgt_lang: str) -> Optional[Tuple[str, str]]:
        """The next healthy candidate after `model`, for a one-shot retry."""
        cands = self.candidates(src_lang, tgt_lang)
        after = cands[cands.index(model) + 1:] if model in cands else cands
        for m in after:
            if not self.is_benched(m):
                return m, MODEL_URLS[m]
        return None

    def record_latency(self, model: str, first_token_ms: float) -> None:
        with self._lock:
            h = self._h(model)
            h.ewma_ms = first_token_ms if h.ewma_ms is None else (
                self.alpha * first_token_ms + (1 - self.alpha) * h.ewma_ms
            )
            if h.ewma_ms > self.slow_ms:
                h.benched_until = self._clock() + self.cooldown_s
                h.ewma_ms = None  # start fresh when it returns

    def record_error(self, model: str) -> None:
        with self._lock:
            now = self._clock()
            h = self._h(model)
            h.errors = [t for t in h.errors if now - t < self.error_window_s] + [now]
            if len(h.errors) >= self.max_errors:
                h.benched_until = now + self.cooldown_s
                h.errors = []

    def snapshot(self) -> Dict[str, Dict[str, object]]:
        with self._lock:
            now = self._clock()
            return {
                m: {
                    "ewma_ms": None if h.ewma_ms is None else round(h.ewma_ms),
                    "benched": h.benched_until > now,
                }
                for m, h in self._health.items()
            }


_ROUTER: Optional[ModelRouter] = None


def get_router() -> ModelRouter:
    global _ROUTER
    if _ROUTER is None:
        _ROUTER = ModelRouter()
    return _ROUTER
