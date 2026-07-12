"""Shared SVG progress-ring math used by every ring on the Study dashboard."""

from __future__ import annotations


def ring_dash(pct: float) -> str:
    """`stroke-dasharray` value for a ring drawn against `pathLength="100"`."""
    pct = max(0.0, min(100.0, pct))
    return f"{pct:g} {100 - pct:g}"


def stroke_for(pct: float) -> str:
    """Ring stroke color token: complete = good, in-progress = coral, empty = hairline."""
    if pct >= 100:
        return "var(--good)"
    if pct > 0:
        return "var(--coral)"
    return "var(--hairline)"
