"""Persisted daily history: today's snapshot plus Week/Month/Year view-model shaping.

Replaces the design prototype's synthesized (fake) history with real data —
`StudyDayLog` accumulates one row per day as the app is actually used.
"""

from __future__ import annotations

import calendar as _cal
from dataclasses import dataclass
from datetime import date, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from practice.study.domain.clock import fmt_duration
from practice.study.domain.rings import ring_dash, stroke_for
from practice.study.models import StudyDayLog

_WEEKDAY_LABELS = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]
_MONTH_NAMES = [
    "January", "February", "March", "April", "May", "June",
    "July", "August", "September", "October", "November", "December",
]
_MONTH_SHORT = [m[:3] for m in _MONTH_NAMES]
_WEEKDAY_HEADS = ["Sun", "Mon", "Tue", "Wed", "Thu", "Fri", "Sat"]


def _get_or_create(s: Session, day: str) -> StudyDayLog:
    log = s.get(StudyDayLog, day)
    if log is None:
        log = StudyDayLog(date=day, pct=0, minutes=0.0)
        s.add(log)
    return log


def seal_pct(s: Session, today: str, pct: int) -> None:
    """Upsert today's completion percentage. Called on every request."""
    _get_or_create(s, today).pct = pct
    s.commit()


def add_minutes(s: Session, today: str, delta_minutes: float) -> None:
    """Fold elapsed job-prep minutes into today's sealed total (punch-out, +/-1min)."""
    log = _get_or_create(s, today)
    log.minutes = max(0.0, log.minutes + delta_minutes)
    s.commit()


def sealed_minutes(s: Session, day: str) -> float:
    log = s.get(StudyDayLog, day)
    return log.minutes if log else 0.0


def _log_for(s: Session, day: str) -> StudyDayLog | None:
    return s.get(StudyDayLog, day)


# ── Week ─────────────────────────────────────────────────────────────────────


def week_cells(s: Session, today: str, today_pct: int, today_minutes: float) -> list[dict]:
    """The real Mon..Sun week containing `today`, with today's own cell highlighted.

    Not a fixed Mon..Sat placeholder + a bolted-on "Today" slot — that layout
    (carried over from the original design mockup, which hardcoded 6 fake days
    plus a separate "Today" pill) put today's cell in the 7th/last position
    regardless of which weekday it actually was, so on any day other than
    Sunday the highlighted cell sat where Sunday belongs. Real calendar dates
    for all 7 days fixes that.
    """
    today_d = date.fromisoformat(today)
    monday = today_d - timedelta(days=today_d.weekday())

    cells = []
    for i in range(7):
        day = monday + timedelta(days=i)
        day_str = day.isoformat()
        is_today = day_str == today
        if is_today:
            pct, minutes = today_pct, today_minutes
        else:
            log = _log_for(s, day_str)
            pct, minutes = (log.pct, log.minutes) if log else (0, 0.0)
        cells.append({
            "label": _WEEKDAY_LABELS[i],
            "dash": ring_dash(pct),
            "stroke": "var(--coral)" if is_today else stroke_for(pct),
            "weight": "600" if is_today else "400",
            "label_color": "var(--ink)" if is_today else "var(--muted)",
            "big": str(pct),
            "cell_bg": "var(--coral-tint)" if is_today else "transparent",
            "cell_border": "var(--coral)" if is_today else "var(--hairline)",
            "time_label": fmt_duration(minutes),
            "minutes": minutes,
            "is_today": is_today,
        })
    return cells


# ── Week: "Time by day" line chart (Today.dc.html:805-817) ─────────────────


_CHART_VB_W = 700
_CHART_VB_H = 120
_CHART_TOP_Y = 26
_CHART_BASE_Y = 84


def week_time_chart(cells: list[dict]) -> dict:
    """Line-chart points for the "Time by day" chart under the week ring row.

    Ported from the design's weekLineDots/weekLinePoints math, but keyed off
    each cell's real `is_today` flag (from week_cells) instead of always
    treating the last array entry as "today" — same bug class as the ring row.
    """
    n_days = len(cells)
    max_minutes = max([1.0, *(c["minutes"] for c in cells)])

    dots = []
    for i, cell in enumerate(cells):
        cx = ((i + 0.5) / n_days) * _CHART_VB_W
        cy = _CHART_BASE_Y - (cell["minutes"] / max_minutes) * (_CHART_BASE_Y - _CHART_TOP_Y)
        is_today = cell["is_today"]
        dots.append({
            "cx": cx,
            "cy": cy,
            "r": 5.5 if is_today else 4,
            "fill": "var(--coral)" if is_today else "var(--coral-soft)",
            "value_label": fmt_duration(cell["minutes"]),
            "label": cell["label"],
            "label_color": "var(--ink)" if is_today else "var(--muted)",
            "weight": "600" if is_today else "400",
            "left_pct": (cx / _CHART_VB_W) * 100,
            "value_top_pct": ((cy - 10) / _CHART_VB_H) * 100,
            "label_top_pct": (102 / _CHART_VB_H) * 100,
        })

    return {
        "points": " ".join(f"{d['cx']:g},{d['cy']:g}" for d in dots),
        "dots": dots,
    }


# ── Month ────────────────────────────────────────────────────────────────────


def _green_for(pct: int) -> str:
    if pct >= 81:
        return "var(--good)"
    if pct >= 41:
        return "#5cbd97"
    if pct >= 1:
        return "#a7ddc7"
    return "var(--hairline)"


@dataclass
class MonthCell:
    kind: str  # "blank" | "upcoming" | "day"
    day: str
    title: str
    border: str
    bar_height_pct: float
    bar_color: str
    day_color: str
    day_weight: str


def month_view(s: Session, today: str) -> dict:
    """Full Month tab view-model: label, legend-adjacent stats, and the 7xN cell grid."""
    today_d = date.fromisoformat(today)
    year, month, dom = today_d.year, today_d.month, today_d.day
    days_in_month = _cal.monthrange(year, month)[1]
    first_weekday = (_cal.weekday(year, month, 1) + 1) % 7  # Sunday-first

    day_pcts: list[int | None] = []
    day_minutes: list[float | None] = []
    for d in range(1, days_in_month + 1):
        if d <= dom:
            day_str = date(year, month, d).isoformat()
            log = _log_for(s, day_str)
            day_pcts.append(log.pct if log else 0)
            day_minutes.append(log.minutes if log else 0.0)
        else:
            day_pcts.append(None)
            day_minutes.append(None)

    known_minutes = [m for m in day_minutes if m is not None]
    max_minutes = max([1.0, *known_minutes])

    cells: list[MonthCell] = [
        MonthCell("blank", "", "", "1px solid transparent", 0, "transparent", "transparent", "400")
        for _ in range(first_weekday)
    ]
    for d in range(1, days_in_month + 1):
        pct = day_pcts[d - 1]
        minutes = day_minutes[d - 1]
        is_today = d == dom
        if pct is None:
            cells.append(MonthCell(
                "upcoming", str(d), "Upcoming",
                "1px dashed var(--hairline)", 0, "transparent", "var(--muted)", "400",
            ))
            continue
        bar_pct = max(0, min(100, round((minutes / max_minutes) * 100)))
        color = _green_for(pct)
        day_color = "#fff" if (bar_pct >= 52 and pct >= 41) else "var(--ink)"
        border = "2px solid var(--coral)" if is_today else "1px solid transparent"
        cells.append(MonthCell(
            "day", str(d),
            f"{d}: {fmt_duration(minutes)} logged · {pct}% done",
            border, bar_pct, color, day_color, "700" if is_today else "400",
        ))

    active_pcts = [p for p in day_pcts if p is not None]
    days_active = sum(1 for p in active_pcts if p > 0)
    month_avg = round(sum(active_pcts) / len(active_pcts)) if active_pcts else 0

    best_streak = 0
    run = 0
    for p in active_pcts:
        if p >= 100:
            run += 1
            best_streak = max(best_streak, run)
        else:
            run = 0

    month_minutes_total = sum(m for m in day_minutes if m is not None)

    return {
        "month_label": f"{_MONTH_NAMES[month - 1]} {year}",
        "weekday_heads": _WEEKDAY_HEADS,
        "stats": [
            {"label": "Days active", "value": f"{days_active}/{len(active_pcts)}", "sub": "days worked so far"},
            {"label": "Avg completion", "value": f"{month_avg}%", "sub": "across the month"},
            {"label": "Best streak", "value": str(best_streak), "sub": "full days in a row"},
            {"label": "Job prep time", "value": fmt_duration(month_minutes_total), "sub": "logged this month"},
        ],
        "cells": cells,
        "month_avg": month_avg,
        "month_minutes_total": month_minutes_total,
    }


# ── Year ─────────────────────────────────────────────────────────────────────


def year_view(s: Session, today: str, month_avg: int, month_minutes_total: float) -> dict:
    """Full Year tab view-model: 12 month tiles, past months from real StudyDayLog averages."""
    today_d = date.fromisoformat(today)
    year, current_month_idx = today_d.year, today_d.month - 1

    year_pcts: list[int] = []
    total_minutes_ytd = 0.0
    months = []
    for i in range(12):
        is_current = i == current_month_idx
        future = i > current_month_idx
        if future:
            pct = 0
        elif is_current:
            pct = month_avg
        else:
            pct, minutes = _month_average(s, year, i + 1)
            total_minutes_ytd += minutes

        if not future:
            year_pcts.append(pct)
        if is_current:
            total_minutes_ytd += month_minutes_total

        months.append({
            "label": _MONTH_SHORT[i],
            "big": "" if future else str(pct),
            "dash": ring_dash(pct),
            "stroke": "var(--hairline)" if future else ("var(--coral)" if is_current else stroke_for(pct)),
            "weight": "600" if is_current else "400",
            "label_color": "var(--ink)" if is_current else "var(--muted)",
            "pct_color": "var(--ink)" if is_current else "var(--body)",
            "cell_bg": "var(--coral-tint)" if is_current else "transparent",
            "cell_border": "var(--coral)" if is_current else "var(--hairline)",
        })

    year_avg = round(sum(year_pcts) / len(year_pcts)) if year_pcts else 0
    hours = round(total_minutes_ytd / 60)
    return {
        "year_label": str(year),
        "year_avg_label": f"{year_avg}% year to date · {hours}h job prep logged",
        "months": months,
    }


def _month_average(s: Session, year: int, month: int) -> tuple[int, float]:
    """Average pct and total minutes across StudyDayLog rows within a given month."""
    days_in_month = _cal.monthrange(year, month)[1]
    start = date(year, month, 1).isoformat()
    end = date(year, month, days_in_month).isoformat()
    rows = s.execute(
        select(StudyDayLog).where(StudyDayLog.date >= start, StudyDayLog.date <= end)
    ).scalars().all()
    if not rows:
        return 0, 0.0
    avg_pct = round(sum(r.pct for r in rows) / len(rows))
    total_minutes = sum(r.minutes for r in rows)
    return avg_pct, total_minutes
