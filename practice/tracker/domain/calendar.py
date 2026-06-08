"""Pure calendar helpers — no I/O, no DB, no Flask.

Generates the month grid data needed by the Jinja calendar template and
computes which months are worth showing in the navigation.
"""

from __future__ import annotations

import calendar
from datetime import date, timedelta


def visible_months(today: str, review_dates: set[str]) -> list[tuple[int, int]]:
    """Return (year, month) pairs the user can navigate to.

    Includes today's month unconditionally, plus any future month that
    contains at least one review date. Past months are excluded even if
    they have overdue reviews — those show up when clicking today.
    """
    t = date.fromisoformat(today)
    current = (t.year, t.month)

    extras: set[tuple[int, int]] = set()
    for d in review_dates:
        parsed = date.fromisoformat(d)
        ym = (parsed.year, parsed.month)
        if ym >= current:
            extras.add(ym)

    extras.add(current)
    return sorted(extras)


def build_calendar_month(
    year: int,
    month: int,
    review_dates: set[str],
    today: str,
    selected: str,
) -> list[list[dict]]:
    """Return a 6-row × 7-col grid of day dicts for the Jinja calendar.

    Overflow cells (days from adjacent months that fill the grid) are included
    with real dates so the component can display them as greyed-out cells.

    Each dict has:
        date        YYYY-MM-DD string
        day         int day-of-month
        in_month    bool
        is_today    bool
        is_selected bool
        has_review  bool
        is_past     bool (before today, excluding today)
    """
    today_d = date.fromisoformat(today)
    selected_d = date.fromisoformat(selected)

    first_day = date(year, month, 1)
    # Monday = 0; walk back to the nearest Monday on or before the 1st
    start = first_day - timedelta(days=first_day.weekday())

    all_weeks: list[list[dict]] = []
    current = start
    for _ in range(6):
        week: list[dict] = []
        for _ in range(7):
            iso = current.isoformat()
            week.append({
                "date": iso,
                "day": current.day,
                "in_month": current.month == month,
                "is_today": current == today_d,
                "is_selected": current == selected_d,
                "has_review": iso in review_dates,
                "is_past": current < today_d,
            })
            current += timedelta(days=1)
        all_weeks.append(week)

    # Drop trailing (and leading) rows that contain no days from this month
    return [w for w in all_weeks if any(d["in_month"] for d in w)]


def month_window(months: list[tuple[int, int]]) -> tuple[str, str]:
    """Return (start_date, end_date) covering all given (year, month) pairs.

    Used to build the date range passed to review_dates_in_window.
    """
    if not months:
        today = date.today()
        first_day = date(today.year, today.month, 1)
        last_day = _last_day_of_month(today.year, today.month)
        return first_day.isoformat(), last_day.isoformat()

    first_ym = months[0]
    last_ym = months[-1]
    start = date(first_ym[0], first_ym[1], 1).isoformat()
    end = _last_day_of_month(last_ym[0], last_ym[1]).isoformat()
    return start, end


def _last_day_of_month(year: int, month: int) -> date:
    _, last = calendar.monthrange(year, month)
    return date(year, month, last)
