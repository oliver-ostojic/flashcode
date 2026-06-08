"""Pure date helpers — no I/O, no clock reads. Today is always passed in."""

from __future__ import annotations

from datetime import date, timedelta


def add_days(iso_date: str, n: int) -> str:
    """Return iso_date + n days as a YYYY-MM-DD string."""
    return str(date.fromisoformat(iso_date) + timedelta(days=n))


def is_on_or_before(a: str, b: str) -> bool:
    """Return True if date a is on or before date b."""
    return date.fromisoformat(a) <= date.fromisoformat(b)


def diff_days(a: str, b: str) -> int:
    """Return (b - a) in days. Positive means b is after a."""
    return (date.fromisoformat(b) - date.fromisoformat(a)).days
