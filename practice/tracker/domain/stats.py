"""Pure statistics queries for the tracker progress page. No Flask, no side effects."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date, timedelta

from sqlalchemy import func, select
from sqlalchemy.orm import Session, selectinload

from practice.tracker.models import Attempt, Problem, TopicTag, TrackerConfig


_GRADE_TO_INT: dict[str, int] = {"Easy": 4, "Good": 3, "Hard": 2, "Failed": 1}
_MONTHS = [
    "Jan", "Feb", "Mar", "Apr", "May", "Jun",
    "Jul", "Aug", "Sep", "Oct", "Nov", "Dec",
]


@dataclass
class WeekBlock:
    """Stats for one Mon–Sun calendar week."""

    week_label: str
    week_start: date
    week_end: date
    under_at_count: int
    over_count: int
    avg_time_by_difficulty: dict[str, float | None]  # keys: "Easy", "Medium", "Hard"
    avg_problems_per_day: float
    avg_grade_label: str | None
    grade_mix: dict[str, int]  # keys: "A", "B", "C", "F"


@dataclass
class TagStatRow:
    """All-time stats for one topic tag; each attempt fans out to every tag on its problem."""

    tag_name: str
    problems_solved: int
    under_at_count: int
    over_count: int
    avg_time_minutes: float | None
    avg_grade_label: str | None


# ── Private helpers ───────────────────────────────────────────────────────────

def _load_baselines(session: Session) -> dict[str, int]:
    config = session.execute(select(TrackerConfig)).scalar_one_or_none()
    if config is None:
        return {"Easy": 10, "Medium": 25, "Hard": 45}
    return {
        "Easy": config.baseline_easy,
        "Medium": config.baseline_medium,
        "Hard": config.baseline_hard,
    }


def _grade_to_int(grade: str) -> int | None:
    return _GRADE_TO_INT.get(grade)


def _avg_to_grade_label(avg: float) -> str:
    """Map numeric average to letter grade matching the tracker's A/B/C/F scale."""
    if avg >= 3.5:
        return "A"
    if avg >= 2.5:
        return "B"
    if avg >= 1.5:
        return "C"
    return "F"


def _week_label(monday: date, sunday: date) -> str:
    m_mon = _MONTHS[monday.month - 1]
    m_sun = _MONTHS[sunday.month - 1]
    if monday.month == sunday.month:
        return f"{m_mon} {monday.day} – {sunday.day}"
    return f"{m_mon} {monday.day} – {m_sun} {sunday.day}"


def _days_elapsed_in_week(week_monday: date, today: date) -> int:
    """Days of this week that have happened so far (1-7).

    For a past week this is the full 7; for the current week it is how far
    into the week today is, so the per-day average reflects only days that
    could have had attempts.
    """
    week_sunday = week_monday + timedelta(days=6)
    if today >= week_sunday:
        return 7
    if today < week_monday:
        return 7
    return (today - week_monday).days + 1


def _build_week_block(
    week_monday: date,
    week_list: list[Attempt],
    baselines: dict[str, int],
    today: date,
) -> WeekBlock:
    week_sunday = week_monday + timedelta(days=6)

    under_at = 0
    over = 0
    time_by_diff: dict[str, list[int]] = {"Easy": [], "Medium": [], "Hard": []}
    grade_ints: list[int] = []
    grade_mix: dict[str, int] = {"A": 0, "B": 0, "C": 0, "F": 0}

    for attempt in week_list:
        diff = attempt.problem.official_difficulty
        baseline = baselines.get(diff, 0)
        if baseline == 0 or attempt.time_taken_minutes <= baseline:
            under_at += 1
        else:
            over += 1
        if diff in time_by_diff:
            time_by_diff[diff].append(attempt.time_taken_minutes)
        g = _grade_to_int(attempt.grade)
        if g is not None:
            grade_ints.append(g)
            label = _avg_to_grade_label(float(g))
            grade_mix[label] = grade_mix.get(label, 0) + 1

    avg_time_by_difficulty: dict[str, float | None] = {
        k: round(sum(v) / len(v), 1) if v else None
        for k, v in time_by_diff.items()
    }
    avg_grade_label = (
        _avg_to_grade_label(sum(grade_ints) / len(grade_ints)) if grade_ints else None
    )

    return WeekBlock(
        week_label=_week_label(week_monday, week_sunday),
        week_start=week_monday,
        week_end=week_sunday,
        under_at_count=under_at,
        over_count=over,
        avg_time_by_difficulty=avg_time_by_difficulty,
        avg_problems_per_day=round(len(week_list) / _days_elapsed_in_week(week_monday, today), 1),
        avg_grade_label=avg_grade_label,
        grade_mix=grade_mix,
    )


# ── Public API ────────────────────────────────────────────────────────────────

def get_weekly_stat_blocks(session: Session, n_weeks: int = 8) -> list[WeekBlock]:
    """Return up to n_weeks WeekBlocks for the most recent weeks, oldest-first.

    The current week is always included (as an empty block if it has no attempts
    yet) so "this week" — offset 0 — never silently falls back to an older week
    that happens to have data.
    """
    baselines = _load_baselines(session)

    all_attempts = session.execute(
        select(Attempt).options(selectinload(Attempt.problem))
    ).scalars().all()

    week_map: dict[date, list[Attempt]] = {}
    for attempt in all_attempts:
        attempt_date = date.fromisoformat(attempt.date)
        week_monday = attempt_date - timedelta(days=attempt_date.weekday())
        week_map.setdefault(week_monday, []).append(attempt)

    today = date.today()
    current_monday = today - timedelta(days=today.weekday())
    week_map.setdefault(current_monday, [])

    recent_mondays = sorted(week_map.keys())[-n_weeks:]
    return [_build_week_block(m, week_map[m], baselines, today) for m in recent_mondays]


def get_neetcode_diff_stats(session: Session) -> dict[str, int]:
    """Return count of solved NeetCode problems (1–250) grouped by difficulty."""
    rows = session.execute(
        select(Problem.official_difficulty, func.count(func.distinct(Problem.id)))
        .join(Attempt, Problem.id == Attempt.problem_id)
        .where(Problem.number.is_not(None))
        .where(Problem.number >= 1)
        .where(Problem.number <= 250)
        .group_by(Problem.official_difficulty)
    ).all()
    return {diff: count for diff, count in rows}


def get_all_diff_stats(session: Session) -> dict[str, int]:
    """Return count of all attempted (distinct) problems grouped by difficulty."""
    rows = session.execute(
        select(Problem.official_difficulty, func.count(func.distinct(Problem.id)))
        .join(Attempt, Problem.id == Attempt.problem_id)
        .group_by(Problem.official_difficulty)
    ).all()
    return {diff: count for diff, count in rows}


def get_neetcode_solved_numbers(session: Session) -> set[int]:
    """Return set of NeetCode problem numbers (1–250) with at least one attempt."""
    rows = session.execute(
        select(Problem.number)
        .join(Attempt, Problem.id == Attempt.problem_id)
        .where(Problem.number.is_not(None))
        .where(Problem.number >= 1)
        .where(Problem.number <= 250)
        .distinct()
    ).scalars().all()
    return set(rows)


def get_attempted_problem_count(session: Session) -> int:
    """Return the number of distinct problems with at least one attempt (capped at 250)."""
    count = session.execute(
        select(func.count(func.distinct(Attempt.problem_id)))
    ).scalar_one()
    return min(count, 250)


def get_all_time_tag_stats(session: Session) -> list[TagStatRow]:
    """Return per-tag stats; each attempt counts toward every tag on its problem."""
    baselines = _load_baselines(session)

    tags = session.execute(
        select(TopicTag)
        .options(selectinload(TopicTag.problems).selectinload(Problem.attempts))
        .order_by(TopicTag.name)
    ).scalars().all()

    rows: list[TagStatRow] = []
    for tag in tags:
        problems_with_attempts = {p.id for p in tag.problems if p.attempts}
        if not problems_with_attempts:
            continue

        under_at = 0
        over = 0
        all_times: list[int] = []
        all_grades: list[int] = []

        for problem in tag.problems:
            baseline = baselines.get(problem.official_difficulty, 0)
            for attempt in problem.attempts:
                if baseline == 0 or attempt.time_taken_minutes <= baseline:
                    under_at += 1
                else:
                    over += 1
                all_times.append(attempt.time_taken_minutes)
                g = _grade_to_int(attempt.grade)
                if g is not None:
                    all_grades.append(g)

        avg_time = round(sum(all_times) / len(all_times), 1) if all_times else None
        avg_grade_label = (
            _avg_to_grade_label(sum(all_grades) / len(all_grades)) if all_grades else None
        )

        rows.append(TagStatRow(
            tag_name=tag.name,
            problems_solved=len(problems_with_attempts),
            under_at_count=under_at,
            over_count=over,
            avg_time_minutes=avg_time,
            avg_grade_label=avg_grade_label,
        ))

    rows.sort(key=lambda r: r.problems_solved, reverse=True)
    return rows
