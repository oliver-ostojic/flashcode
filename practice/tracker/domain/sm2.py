"""Pure SM-2 engine — no I/O, no ORM, no clock reads.

Convention: the ease factor (EF) is recomputed on every review, then clamped
to a floor of 1.3.  This is the standard SM-2 variant used by SuperMemo 2.

Call sites stay unchanged when this module is swapped for FSRS in a future
phase — the boundary is the ``sm2`` function's signature.
"""

from __future__ import annotations

from practice.tracker.domain.dates import add_days

_MIN_EASE = 1.3


def sm2(
    schedule: dict,
    quality: int,
    attempt_date: str,
    mastery_threshold_days: int,
) -> dict:
    """Compute the next schedule from the current state and a grade.

    Args:
        schedule: Current schedule dict with keys n, ease, interval, next_review, status.
        quality: SM-2 quality integer (0-5). Use GRADE_TO_QUALITY from grading.py.
        attempt_date: Date of this solve as "YYYY-MM-DD". Never read from the clock here.
        mastery_threshold_days: Interval beyond which the problem is considered mastered.

    Returns:
        A NEW schedule dict — the input is never mutated.

    Worked example (Good every time, starting fresh):
        Intervals produced: 1 → 6 → 15 → 38 → 95 → 238
        The step producing 238 (> 180) flips status to "mastered".
    """
    n = schedule["n"]
    ease = schedule["ease"]
    interval = schedule.get("interval", 0)

    if quality >= 3:            # correct (Hard / Good / Easy)
        if n == 0:
            interval = 1
        elif n == 1:
            interval = 6
        else:
            interval = round(interval * ease)
        n = n + 1
    else:                       # lapse (Failed)
        n = 0
        interval = 1

    # EF update — applied on every review including failures
    ease = ease + (0.1 - (5 - quality) * (0.08 + (5 - quality) * 0.02))
    if ease < _MIN_EASE:
        ease = _MIN_EASE

    next_review = add_days(attempt_date, interval)

    if interval > mastery_threshold_days:
        status = "mastered"
    elif n >= 2:
        status = "review"
    else:
        status = "learning"

    return {
        "n": n,
        "ease": ease,
        "interval": interval,
        "next_review": next_review,
        "status": status,
    }
