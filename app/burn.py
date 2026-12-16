"""Burn-rate math (Google SRE Workbook, multi-window alerting).

Burn rate = observed error ratio / allowed error ratio. A burn rate of 1
consumes the whole error budget exactly over the SLO window; 14.4 burns a
30-day budget in ~2 days, which is why it pages.
"""

from __future__ import annotations

from dataclasses import dataclass

from app.models import Severity

# (window_hours, burn threshold, severity) — fast burn pages, slow burn tickets.
ALERT_WINDOWS: tuple[tuple[int, float, Severity], ...] = (
    (1, 14.4, Severity.PAGE),
    (6, 6.0, Severity.PAGE),
    (24, 3.0, Severity.TICKET),
    (72, 1.0, Severity.TICKET),
)


@dataclass(frozen=True)
class WindowResult:
    window_hours: int
    threshold: float
    severity: Severity
    total: int
    bad: int
    error_ratio: float | None
    burn_rate: float | None
    firing: bool
    sufficient_data: bool


def burn_rate(total: int, bad: int, target_ratio: float) -> float | None:
    if total <= 0:
        return None
    allowed = 1.0 - target_ratio
    if allowed <= 0:
        raise ValueError("target_ratio must be < 1")
    return (bad / total) / allowed


def evaluate_window(
    window_hours: int,
    threshold: float,
    severity: Severity,
    total: int,
    bad: int,
    target_ratio: float,
    min_events: int,
) -> WindowResult:
    sufficient = total >= min_events
    rate = burn_rate(total, bad, target_ratio)
    return WindowResult(
        window_hours=window_hours,
        threshold=threshold,
        severity=severity,
        total=total,
        bad=bad,
        error_ratio=(bad / total) if total else None,
        burn_rate=rate,
        # Without enough samples a ratio is noise: never fire on it.
        firing=bool(sufficient and rate is not None and rate >= threshold),
        sufficient_data=sufficient,
    )


@dataclass(frozen=True)
class ErrorBudget:
    window_days: int
    total: int
    bad: int
    allowed_bad: float
    consumed_ratio: float | None  # bad / allowed_bad; >1 means budget exhausted
    remaining_ratio: float | None


def error_budget(
    total: int, bad: int, target_ratio: float, window_days: int
) -> ErrorBudget:
    allowed_bad = total * (1.0 - target_ratio)
    consumed = (bad / allowed_bad) if allowed_bad > 0 else None
    return ErrorBudget(
        window_days=window_days,
        total=total,
        bad=bad,
        allowed_bad=allowed_bad,
        consumed_ratio=consumed,
        remaining_ratio=(1.0 - consumed) if consumed is not None else None,
    )
