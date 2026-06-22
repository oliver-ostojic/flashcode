"""Pure derived reads — never modify state, always take a Session.

Today is always passed in as a string; these functions never read the clock.
"""

from __future__ import annotations

from sqlalchemy import func, select
from sqlalchemy.orm import Session, selectinload

from practice.scheduling.dates import is_on_or_before
from practice.tracker.models import Attempt, Problem

_DIFFICULTY_RANK: dict[str, int] = {"Hard": 0, "Medium": 1, "Easy": 2}
_NEW_DIFFICULTY_RANK: dict[str, int] = {"Easy": 0, "Medium": 1, "Hard": 2}


def attempts_for_problem(s: Session, problem_id: int) -> list[Attempt]:
    """Return all attempts for a problem, sorted by date descending."""
    return list(
        s.execute(
            select(Attempt)
            .where(Attempt.problem_id == problem_id)
            .order_by(Attempt.date.desc())
        ).scalars()
    )


def attempt_count(s: Session, problem_id: int) -> int:
    """Return the number of attempts for a problem."""
    result = s.execute(
        select(func.count()).where(Attempt.problem_id == problem_id)
    ).scalar()
    return result or 0


def last_attempted(s: Session, problem_id: int) -> str | None:
    """Return the most recent attempt date (YYYY-MM-DD), or None."""
    return s.execute(
        select(func.max(Attempt.date)).where(Attempt.problem_id == problem_id)
    ).scalar()


def success_rate(s: Session, problem_id: int) -> float:
    """Return share of attempts graded other than 'Failed' (0.0–1.0)."""
    total = attempt_count(s, problem_id)
    if total == 0:
        return 0.0
    passed = s.execute(
        select(func.count())
        .where(Attempt.problem_id == problem_id)
        .where(Attempt.grade != "Failed")
    ).scalar() or 0
    return passed / total


# ── Queue selectors (Phase 2) ─────────────────────────────────────────────────

def is_due(problem: Problem, today: str) -> bool:
    """Return True if the problem has a review due on or before today.

    Mastered problems never appear in the queue.
    Today is injected — never read from the clock inside this function.
    """
    if problem.schedule_status == "mastered":
        return False
    if not problem.schedule_next_review:
        return False
    return is_on_or_before(problem.schedule_next_review, today)


def new_problems(s: Session, limit: int | None = None) -> list[Problem]:
    """Return never-solved problems ordered Easy → Medium → Hard, then oldest first.

    A problem is "new" when schedule_status == "new" (set at creation and never
    changed until the first attempt is logged via log_attempt).

    Note: deleting all attempts from a problem does NOT revert it to "new" —
    the status reflects the SM-2 state, not attempt count. Acceptable for a
    solo tool where edits are rare.

    Today is not needed here — new problems have no next_review date.
    """
    problems = s.execute(
        select(Problem)
        .where(Problem.schedule_status == "new")
        .options(selectinload(Problem.topic_tags))
    ).scalars().all()

    sorted_problems = sorted(
        problems,
        key=lambda p: (
            _NEW_DIFFICULTY_RANK.get(p.official_difficulty, 3),
            p.created_at,
        ),
    )
    return sorted_problems[:limit] if limit is not None else sorted_problems


def review_dates_in_window(s: Session, start: str, end: str) -> set[str]:
    """Return set of YYYY-MM-DD dates that have at least one scheduled review.

    Only includes non-mastered problems with a next_review date in [start, end].
    Used to determine which calendar dates are clickable.
    """
    rows = s.execute(
        select(Problem.schedule_next_review)
        .where(Problem.schedule_status != "mastered")
        .where(Problem.schedule_next_review.is_not(None))
        .where(Problem.schedule_next_review >= start)
        .where(Problem.schedule_next_review <= end)
    ).scalars()
    return set(rows)


def attempts_per_day(s: Session, start: str, end: str) -> dict[str, int]:
    """Return {YYYY-MM-DD: attempt_count} for each day in [start, end] with attempts."""
    rows = s.execute(
        select(Attempt.date, func.count().label("cnt"))
        .where(Attempt.date >= start)
        .where(Attempt.date <= end)
        .group_by(Attempt.date)
    ).all()
    return {row.date: row.cnt for row in rows}


def problems_due_on(s: Session, date: str) -> list[Problem]:
    """Return problems scheduled for exactly this date, most overdue-ordered first.

    Unlike due_queue, this does NOT accumulate cards from earlier dates.
    Used for future calendar dates where accumulation is not desired.
    """
    problems = s.execute(
        select(Problem)
        .where(Problem.schedule_status != "mastered")
        .where(Problem.schedule_next_review == date)
        .options(
            selectinload(Problem.topic_tags),
            selectinload(Problem.attempts),
        )
    ).scalars().all()

    return sorted(
        problems,
        key=lambda p: (
            _DIFFICULTY_RANK.get(p.official_difficulty, 3),
            p.title,
        ),
    )


def due_queue(s: Session, today: str) -> list[Problem]:
    """Return all problems due on or before today, most overdue first.

    Sort: next_review ascending → difficulty (Hard first) → title.
    Mastered problems and problems with no next_review are excluded.
    Today is injected — never read from the clock inside this function.
    """
    problems = s.execute(
        select(Problem)
        .where(Problem.schedule_status != "mastered")
        .where(Problem.schedule_next_review.is_not(None))
        .where(Problem.schedule_next_review <= today)
        .options(
            selectinload(Problem.topic_tags),
            selectinload(Problem.attempts),
        )
    ).scalars().all()

    return sorted(
        problems,
        key=lambda p: (
            p.schedule_next_review,
            _DIFFICULTY_RANK.get(p.official_difficulty, 3),
            p.title,
        ),
    )
