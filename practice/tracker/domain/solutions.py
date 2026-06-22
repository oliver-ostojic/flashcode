"""Solution CRUD — create and manage solutions for a problem."""

from __future__ import annotations

from datetime import datetime

from sqlalchemy.orm import Session

from practice.tracker.domain.result import Result, err, ok
from practice.tracker.models import Problem, Solution


def create_solution(s: Session, problem_id: int, data: dict) -> Result:
    """Validate and persist a new solution for a problem.

    Maps form fields: kind, approach_name, subtitle (→ d_insight),
    note (→ d_bruteforce), time_complexity, space_complexity, code.
    Sets is_primary=True when kind == 'Optimal'.
    """
    problem = s.get(Problem, problem_id)
    if problem is None:
        return err("Problem not found.")

    approach_name = data.get("approach_name", "").strip()
    if not approach_name:
        return err("Solution name is required.")

    kind = data.get("kind", "").strip()
    now = datetime.utcnow()
    solution = Solution(
        problem_id=problem_id,
        kind=kind or None,
        approach_name=approach_name,
        d_insight=data.get("subtitle", "").strip(),
        d_bruteforce=data.get("note", "").strip(),
        time_complexity=data.get("time_complexity", "").strip(),
        space_complexity=data.get("space_complexity", "").strip(),
        code=data.get("code", "").strip(),
        is_primary=(kind == "Optimal"),
        order=len(problem.solutions),
        created_at=now,
        updated_at=now,
    )
    s.add(solution)
    s.commit()
    return ok(solution)
