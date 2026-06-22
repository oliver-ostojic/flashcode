"""Attempt CRUD — enforces one-per-day rule and calls the scheduler seam."""

from __future__ import annotations

from datetime import datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from practice.tracker.domain import scheduler as scheduler_domain
from practice.tracker.domain.result import Result, err, ok
from practice.tracker.domain.validate import validate_attempt
from practice.tracker.models import (
    Attempt,
    MistakeTag,
    Problem,
    TrackerConfig,
)
from practice.tracker.domain.problems import _resolve_tags, _save_umpire_notes


def log_attempt(
    s: Session,
    problem_id: int,
    attempt_data: dict,
    scheduler,
) -> Result:
    """Validate and persist a new attempt, then call the scheduler.

    Enforces: one attempt per problem per date.
    The ``scheduler`` argument is the injection seam; pass
    ``domain.scheduler.run`` (no-op in Phase 1, SM-2 in Phase 2).
    Grade is computed by the scheduler from the attempt inputs — not submitted.
    """
    problem = s.get(Problem, problem_id)
    if problem is None:
        return err("Problem not found.")

    errors = validate_attempt(attempt_data)
    if errors:
        return err(*errors)

    date = attempt_data["date"].strip()
    duplicate = s.execute(
        select(Attempt)
        .where(Attempt.problem_id == problem_id)
        .where(Attempt.date == date)
    ).scalar_one_or_none()
    if duplicate:
        return err(f"An attempt for this problem on {date} already exists.")

    mistake_tags = _resolve_tags(s, MistakeTag, attempt_data.get("mistake_tag_ids", []))
    if isinstance(mistake_tags, Result):
        return mistake_tags

    now = datetime.utcnow()
    attempt = Attempt(
        problem_id=problem_id,
        date=date,
        time_taken_minutes=int(attempt_data["time_taken_minutes"]),
        grade="",  # set by scheduler below
        syntax_hint_used=bool(attempt_data.get("syntax_hint_used", False)),
        solution_hint_used=bool(attempt_data.get("solution_hint_used", False)),
        edge_cases_met=attempt_data["edge_cases_met"],
        runtime_ideal=bool(attempt_data.get("runtime_ideal", False)),
        space_ideal=bool(attempt_data.get("space_ideal", False)),
        mistake_notes=attempt_data.get("mistake_notes", ""),
        runtime_complexity=attempt_data.get("runtime_complexity"),
        space_complexity=attempt_data.get("space_complexity"),
        mistake_tags=mistake_tags,
        created_at=now,
        updated_at=now,
    )
    s.add(attempt)
    s.flush()

    _save_umpire_notes(s, attempt.id, attempt_data.get("umpire_notes", {}))

    config = s.execute(select(TrackerConfig)).scalar_one_or_none()
    scheduler(problem, attempt, config)

    s.commit()
    return ok(attempt)


def update_attempt(s: Session, attempt_id: int, patch: dict) -> Result:
    """Patch an existing attempt, recompute grade, and save.

    Re-runs validation and date-uniqueness check. Does not re-run SM-2 — the
    schedule was advanced at the time of the original log.
    """
    attempt = s.get(Attempt, attempt_id)
    if attempt is None:
        return err("Attempt not found.")

    errors = validate_attempt(patch)
    if errors:
        return err(*errors)

    new_date = patch["date"].strip()
    if new_date != attempt.date:
        duplicate = s.execute(
            select(Attempt)
            .where(Attempt.problem_id == attempt.problem_id)
            .where(Attempt.date == new_date)
            .where(Attempt.id != attempt_id)
        ).scalar_one_or_none()
        if duplicate:
            return err(f"An attempt for this problem on {new_date} already exists.")

    mistake_tags = _resolve_tags(s, MistakeTag, patch.get("mistake_tag_ids", []))
    if isinstance(mistake_tags, Result):
        return mistake_tags

    attempt.date = new_date
    attempt.time_taken_minutes = int(patch["time_taken_minutes"])
    attempt.syntax_hint_used = bool(patch.get("syntax_hint_used", False))
    attempt.solution_hint_used = bool(patch.get("solution_hint_used", False))
    attempt.edge_cases_met = patch["edge_cases_met"]
    attempt.runtime_ideal = bool(patch.get("runtime_ideal", False))
    attempt.space_ideal = bool(patch.get("space_ideal", False))
    attempt.mistake_notes = patch.get("mistake_notes", "")
    attempt.runtime_complexity = patch.get("runtime_complexity")
    attempt.space_complexity = patch.get("space_complexity")
    attempt.mistake_tags = mistake_tags

    _replace_umpire_notes(s, attempt, patch.get("umpire_notes", {}))

    problem = s.get(Problem, attempt.problem_id)
    config = s.execute(select(TrackerConfig)).scalar_one_or_none()
    scheduler_domain.regrade(problem, attempt, config)

    s.commit()
    return ok(attempt)


def delete_attempt(s: Session, attempt_id: int) -> Result:
    """Delete an attempt and recompute the problem's SM-2 schedule from remaining attempts."""
    attempt = s.get(Attempt, attempt_id)
    if attempt is None:
        return err("Attempt not found.")
    problem = s.get(Problem, attempt.problem_id)
    s.delete(attempt)
    s.flush()
    config = s.execute(select(TrackerConfig)).scalar_one_or_none()
    scheduler_domain.recompute_schedule(problem, config)
    s.commit()
    return ok()


def bulk_delete_attempts(s: Session, problem_id: int, attempt_ids: list[int]) -> Result:
    """Delete multiple attempts and recompute the schedule once at the end."""
    problem = s.get(Problem, problem_id)
    if problem is None:
        return err("Problem not found.")
    for aid in attempt_ids:
        attempt = s.get(Attempt, aid)
        if attempt and attempt.problem_id == problem_id:
            s.delete(attempt)
    s.flush()
    config = s.execute(select(TrackerConfig)).scalar_one_or_none()
    scheduler_domain.recompute_schedule(problem, config)
    s.commit()
    return ok()


# ── Private helpers ───────────────────────────────────────────────────────────

def _replace_umpire_notes(s: Session, attempt: Attempt, notes: dict) -> None:
    """Delete all existing UMPIRE notes for this attempt and write fresh ones."""
    for note in list(attempt.umpire_notes):
        s.delete(note)
    s.flush()
    _save_umpire_notes(s, attempt.id, notes)
