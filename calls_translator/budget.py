"""Hard per-run credit cap for eval scripts and utilities (zero overhead on live calls)."""

from __future__ import annotations

from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass
from typing import Iterator, Optional


class BudgetExceeded(RuntimeError):
    """Raised before a Sarvam API call once spend since entry reaches max_credits."""


@dataclass
class _Budget:
    max_credits: float
    note: str = ""
    spent: float = 0.0


_ACTIVE_BUDGET: ContextVar[Optional[_Budget]] = ContextVar("ct_active_budget", default=None)


def active_budget() -> Optional[_Budget]:
    return _ACTIVE_BUDGET.get()


def add_spend(credits: float) -> None:
    b = _ACTIVE_BUDGET.get()
    if b is not None and credits > 0:
        b.spent += float(credits)


def check_budget(upcoming: float = 0.0) -> None:
    """Raise if the cap is reached, or would be by a call whose cost is known up front (`upcoming`)."""
    b = _ACTIVE_BUDGET.get()
    if b is not None and (b.spent >= b.max_credits or b.spent + max(0.0, upcoming) > b.max_credits):
        label = f" ({b.note})" if b.note else ""
        raise BudgetExceeded(
            f"Credit cap reached{label}: spent {b.spent:.4f} >= {b.max_credits:.4f} credits."
        )


@contextmanager
def credit_cap(max_credits: float, note: str = "") -> Iterator[_Budget]:
    """Enforce a hard credit cap inside this context across all APIs and fallbacks."""
    if max_credits <= 0:
        raise ValueError("max_credits must be positive")
    b = _Budget(max_credits=float(max_credits), note=note)
    token = _ACTIVE_BUDGET.set(b)
    try:
        yield b
    finally:
        _ACTIVE_BUDGET.reset(token)
