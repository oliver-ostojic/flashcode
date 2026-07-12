"""Read-only view of today's due LeetCode problems, sourced from the real tracker."""

from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session

from practice.tracker.domain.selectors import due_queue
from practice.tracker.models import Attempt

_DIFF_CHIP = {
    "Easy": ("var(--b-green-bg)", "var(--b-green-fg)"),
    "Medium": ("var(--b-amber-bg)", "var(--b-amber-fg)"),
    "Hard": ("var(--b-coral-bg)", "var(--b-coral-fg)"),
}


def leet_rows(s: Session, today: str) -> list[dict]:
    """Today's due tracker problems, each flagged with whether it was solved today."""
    due = due_queue(s, today)
    if not due:
        return []
    solved_ids = set(
        s.execute(
            select(Attempt.problem_id).where(
                Attempt.problem_id.in_([p.id for p in due]), Attempt.date == today
            )
        ).scalars().all()
    )
    rows = []
    for p in due:
        bg, fg = _DIFF_CHIP.get(p.official_difficulty, _DIFF_CHIP["Medium"])
        rows.append({
            "id": p.id,
            "title": p.title,
            "number": p.number,
            "difficulty": p.official_difficulty,
            "diff_bg": bg,
            "diff_fg": fg,
            "solved_today": p.id in solved_ids,
        })
    return rows
