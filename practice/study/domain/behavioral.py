"""Pure queue/ordering logic for the behavioral-interview practice column."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date

from practice.study.models import BehavioralQuestion

CATEGORIES = ["Conflict", "Failure", "Project", "Leadership", "Teamwork", "Ambiguity", "Other"]

CATEGORY_TONE: dict[str, str] = {
    "Conflict": "violet",
    "Failure": "amber",
    "Project": "blue",
    "Leadership": "blue",
    "Teamwork": "green",
    "Ambiguity": "neutral",
    "Other": "neutral",
}

_QUEUE_DISPLAY_CAP = 3


def tone_for(category: str) -> str:
    """Map a behavioral category to its chip color tone. Unknown categories fall back to blue."""
    return CATEGORY_TONE.get(category, "blue")


def is_answered_today(question: BehavioralQuestion, today: str) -> bool:
    return question.last_answered_date == today


def ago_label(last_answered_date: str | None, today: str) -> str:
    """Human "time since answered" label, e.g. 'Today', '3d ago', '2w ago'."""
    if not last_answered_date:
        return "New"
    days = (date.fromisoformat(today) - date.fromisoformat(last_answered_date)).days
    if days <= 0:
        return "Today"
    if days == 1:
        return "1d ago"
    if days < 7:
        return f"{days}d ago"
    return f"{days // 7}w ago"


@dataclass
class BehavioralBoard:
    """The behavioral column's shape for a given day: active cards, queue, and solved-today."""

    active: list[BehavioralQuestion]
    in_queue: list[BehavioralQuestion]
    queue_total: int
    solved_today: list[BehavioralQuestion]
    solved_today_count: int
    goal: int
    remaining_goal: int


def build_board(questions: list[BehavioralQuestion], today: str, goal: int) -> BehavioralBoard:
    """Split questions into active/in-queue/solved-today, matching the design's ordering.

    Never-answered questions sort first (highest priority); among answered-but-not-today
    questions, the least-recently-answered comes first. Today's already-answered
    questions are shown separately, most-recent first.
    """
    goal = max(1, goal)
    solved_today = [q for q in questions if is_answered_today(q, today)]
    remaining_goal = max(0, goal - len(solved_today))

    due = [q for q in questions if not is_answered_today(q, today)]
    due_sorted = sorted(due, key=lambda q: q.last_answered_date or "")
    active = due_sorted[:remaining_goal]
    rest = due_sorted[remaining_goal:]

    solved_today_sorted = sorted(
        solved_today, key=lambda q: q.last_answered_date or "", reverse=True
    )

    return BehavioralBoard(
        active=active,
        in_queue=rest[:_QUEUE_DISPLAY_CAP],
        queue_total=len(rest),
        solved_today=solved_today_sorted,
        solved_today_count=len(solved_today),
        goal=goal,
        remaining_goal=remaining_goal,
    )
