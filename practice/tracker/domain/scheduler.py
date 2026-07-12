"""SM-2 scheduler — bridges pure SM-2 math, grade computation, and ORM models.

To swap in FSRS or another algorithm in Phase 3, replace the internals of
``run()`` only. The function signature is the stable seam.
"""

from __future__ import annotations

from practice.scheduling.sm2 import sm2
from practice.tracker.domain.grading import GRADE_TO_QUALITY, compute_grade
from practice.tracker.models import Attempt, Problem, TrackerConfig


def run(problem: Problem, attempt: Attempt, config: TrackerConfig) -> None:
    """Compute grade, update SM-2 schedule, and persist both on the ORM objects.

    This is the injection seam passed to log_attempt. The grade is derived from
    attempt inputs; the SM-2 math lives in sm2.py (pure).
    """
    baselines = _get_baselines(config)
    attempt.grade = compute_grade(
        attempt.syntax_hint_used,
        attempt.solution_hint_used,
        attempt.time_taken_minutes,
        problem.official_difficulty,
        baselines,
        attempt.edge_cases_met,
        attempt.runtime_ideal,
        attempt.space_ideal,
    )

    mastery_days = config.mastery_threshold_days if config else 90
    schedule_in = _to_dict(problem)
    quality = GRADE_TO_QUALITY[attempt.grade]
    sm2_kwargs = _get_sm2_params(config)
    new_schedule = sm2(schedule_in, quality, attempt.date, mastery_days, **sm2_kwargs)
    _apply(problem, new_schedule)
    problem.schedule_overridden = False


def regrade(problem: Problem, attempt: Attempt, config: TrackerConfig) -> None:
    """Recompute the grade for an existing attempt without touching the SM-2 schedule.

    Used when an attempt is edited — the schedule was already advanced by the
    original log, so we only need to correct the stored grade.
    """
    baselines = _get_baselines(config)
    attempt.grade = compute_grade(
        attempt.syntax_hint_used,
        attempt.solution_hint_used,
        attempt.time_taken_minutes,
        problem.official_difficulty,
        baselines,
        attempt.edge_cases_met,
        attempt.runtime_ideal,
        attempt.space_ideal,
    )


def _get_baselines(config: TrackerConfig | None) -> dict[str, int]:
    if config:
        return {
            "Easy": config.baseline_easy,
            "Medium": config.baseline_medium,
            "Hard": config.baseline_hard,
        }
    return {"Easy": 10, "Medium": 20, "Hard": 35}


def _get_sm2_params(config: TrackerConfig | None) -> dict:
    if config:
        return {
            "min_ease": config.sm2_min_ease,
            "easy_bonus": config.sm2_easy_bonus,
            "first_interval": config.sm2_first_interval,
            "second_interval": config.sm2_second_interval,
            "interval_mod": config.sm2_interval_mod,
        }
    return {}


def _to_dict(problem: Problem) -> dict:
    return {
        "n": problem.schedule_n,
        "ease": problem.schedule_ease,
        "interval": problem.schedule_interval,
        "next_review": problem.schedule_next_review,
        "status": problem.schedule_status,
    }


def recompute_schedule(problem: Problem, config: TrackerConfig | None) -> None:
    """Reset schedule to defaults then replay all remaining attempts chronologically.

    Call this after deleting an attempt so the problem's SM-2 state reflects
    only what was actually logged.
    """
    _reset_schedule(problem, config)
    for attempt in sorted(problem.attempts, key=lambda a: a.date):
        run(problem, attempt, config)


def _reset_schedule(problem: Problem, config: TrackerConfig | None = None) -> None:
    problem.schedule_n = 0
    problem.schedule_ease = config.sm2_start_ease if config else 2.5
    problem.schedule_interval = 0
    problem.schedule_next_review = None
    problem.schedule_status = "new"
    problem.schedule_overridden = False


def _apply(problem: Problem, schedule: dict) -> None:
    problem.schedule_n = schedule["n"]
    problem.schedule_ease = schedule["ease"]
    problem.schedule_interval = schedule["interval"]
    problem.schedule_next_review = schedule["next_review"]
    problem.schedule_status = schedule["status"]
