"""Pure "today" progress math for the Study dashboard. No Flask, no side effects."""

from __future__ import annotations

from dataclasses import dataclass

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from practice.study.models import (
    BehavioralQuestion,
    StudyProject,
    StudyProjectCheckin,
    StudyTask,
    StudyTaskCheckin,
)
from practice.tracker.domain.selectors import due_queue
from practice.tracker.models import Attempt

BEHAV_GOAL = 3


@dataclass
class TodayProgress:
    """Today's completion snapshot across every board column."""

    leet_total: int
    leet_done: int
    tasks_total: int
    tasks_done: int
    projects_total: int
    projects_done: int
    behav_goal: int
    behav_done: int
    total_units: int
    done_units: int
    pct: int
    all_done: bool


def _leet_counts(s: Session, today: str) -> tuple[int, int]:
    due = due_queue(s, today)
    if not due:
        return 0, 0
    due_ids = [p.id for p in due]
    solved_today = s.execute(
        select(func.count(func.distinct(Attempt.problem_id))).where(
            Attempt.problem_id.in_(due_ids), Attempt.date == today
        )
    ).scalar_one()
    return len(due), solved_today


def _tasks_done(s: Session, today: str) -> int:
    return s.execute(
        select(func.count(func.distinct(StudyTaskCheckin.task_id))).where(
            StudyTaskCheckin.date == today
        )
    ).scalar_one()


def _projects_done(s: Session, today: str) -> int:
    return s.execute(
        select(func.count(func.distinct(StudyProjectCheckin.project_id))).where(
            StudyProjectCheckin.date == today
        )
    ).scalar_one()


def _behav_done_today(s: Session, today: str) -> int:
    return s.execute(
        select(func.count(BehavioralQuestion.id)).where(
            BehavioralQuestion.last_answered_date == today
        )
    ).scalar_one()


def compute_today_progress(s: Session, today: str) -> TodayProgress:
    """Compute the day's completion counts and percentage.

    Mirrors the design's formula exactly: total units = due LeetCode problems
    + all tasks + all projects + the behavioral daily goal (not the full
    question bank, since only `behav_goal` questions are "due" per day).
    """
    leet_total, leet_done = _leet_counts(s, today)
    tasks_total = s.execute(select(func.count(StudyTask.id))).scalar_one()
    projects_total = s.execute(select(func.count(StudyProject.id))).scalar_one()
    tasks_done = _tasks_done(s, today)
    projects_done = _projects_done(s, today)
    behav_done = min(_behav_done_today(s, today), BEHAV_GOAL)

    total_units = leet_total + tasks_total + projects_total + BEHAV_GOAL
    done_units = leet_done + tasks_done + projects_done + behav_done
    pct = round(done_units / total_units * 100) if total_units else 0

    return TodayProgress(
        leet_total=leet_total,
        leet_done=leet_done,
        tasks_total=tasks_total,
        tasks_done=tasks_done,
        projects_total=projects_total,
        projects_done=projects_done,
        behav_goal=BEHAV_GOAL,
        behav_done=behav_done,
        total_units=total_units,
        done_units=done_units,
        pct=pct,
        all_done=total_units > 0 and done_units == total_units,
    )
