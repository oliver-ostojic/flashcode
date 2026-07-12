"""Pure math for the job-prep punch clock. No Flask, no DB writes here."""

from __future__ import annotations

from datetime import datetime

JOB_PREP_GOAL_MIN = 90


def fmt_clock(total_seconds: float) -> str:
    """'12:03' under an hour, '1:02:03' at/past an hour."""
    total_seconds = max(0, round(total_seconds))
    hours, remainder = divmod(total_seconds, 3600)
    minutes, seconds = divmod(remainder, 60)
    if hours > 0:
        return f"{hours}:{minutes:02d}:{seconds:02d}"
    return f"{minutes:02d}:{seconds:02d}"


def fmt_duration(total_minutes: float) -> str:
    """'45m', or '1h 30m' at/past an hour."""
    total_minutes = max(0, round(total_minutes))
    hours, minutes = divmod(total_minutes, 60)
    if hours > 0:
        return f"{hours}h {minutes}m"
    return f"{minutes}m"


def live_elapsed_seconds(start_at: datetime, now: datetime) -> float:
    return max(0.0, (now - start_at).total_seconds())


def today_seconds(sealed_minutes: float, running: bool, start_at: datetime | None, now: datetime) -> float:
    """Today's total job-prep seconds: sealed minutes plus the live running session, if any."""
    total = sealed_minutes * 60
    if running and start_at is not None:
        total += live_elapsed_seconds(start_at, now)
    return total


def goal_pct(today_minutes: float) -> float:
    return max(0.0, min(100.0, today_minutes / JOB_PREP_GOAL_MIN * 100))
