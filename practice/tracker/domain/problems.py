"""Problem CRUD — thin wrappers that validate, build models, and persist."""

from __future__ import annotations

from datetime import date, datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from practice.tracker.domain.result import Result, err, ok
from practice.tracker.domain.validate import validate_attempt, validate_problem
from practice.tracker.models import (
    Attempt,
    AttemptUmpireNote,
    MistakeTag,
    Problem,
    TopicTag,
)


def get_problem(s: Session, problem_id: int) -> Problem | None:
    """Return a Problem by id, or None."""
    return s.get(Problem, problem_id)


def create_problem(
    s: Session,
    problem_data: dict,
    first_attempt_data: dict | None = None,
    scheduler=None,
) -> Result:
    """Create a Problem, optionally with its first Attempt in one transaction.

    Args:
        s: SQLAlchemy session.
        problem_data: Fields for the Problem row.
        first_attempt_data: Optional fields for the first Attempt. When None,
            the problem is saved as never-solved (status="new") and appears in
            the New Problems queue until its first attempt is logged separately.
        scheduler: Callable(problem, attempt, config) → None. Required when
            first_attempt_data is provided.

    Returns:
        Result with value=Problem on success, errors on failure.
    """
    errors = list(validate_problem(problem_data))
    if first_attempt_data is not None:
        errors += validate_attempt(first_attempt_data)
    if errors:
        return err(*errors)

    topic_tags = _resolve_tags(s, TopicTag, problem_data.get("topic_tag_ids", []))
    if isinstance(topic_tags, Result):
        return topic_tags

    now = datetime.utcnow()
    problem = _build_problem(problem_data, topic_tags, now)
    s.add(problem)
    s.flush()

    if first_attempt_data is not None:
        mistake_tags = _resolve_tags(s, MistakeTag, first_attempt_data.get("mistake_tag_ids", []))
        if isinstance(mistake_tags, Result):
            return mistake_tags

        attempt = _build_attempt(problem.id, first_attempt_data, mistake_tags, now)
        s.add(attempt)
        s.flush()

        _save_umpire_notes(s, attempt.id, first_attempt_data.get("umpire_notes", {}))

        from practice.tracker.models import TrackerConfig
        config = s.execute(select(TrackerConfig)).scalar_one_or_none()
        scheduler(problem, attempt, config)

    s.commit()
    return ok(problem)


def update_problem(s: Session, problem_id: int, patch: dict) -> Result:
    """Patch allowed fields on an existing problem."""
    problem = s.get(Problem, problem_id)
    if problem is None:
        return err("Problem not found.")

    errors = validate_problem(patch)
    if errors:
        return err(*errors)

    topic_tags = _resolve_tags(s, TopicTag, patch.get("topic_tag_ids", []))
    if isinstance(topic_tags, Result):
        return topic_tags

    _apply_problem_fields(problem, patch)
    problem.topic_tags = topic_tags
    s.commit()
    return ok(problem)


def delete_problem(s: Session, problem_id: int) -> Result:
    """Delete a problem and all its attempts (cascade)."""
    problem = s.get(Problem, problem_id)
    if problem is None:
        return err("Problem not found.")
    s.delete(problem)
    s.commit()
    return ok()


# ── Private helpers ───────────────────────────────────────────────────────────

def _resolve_tags(s: Session, model_class, tag_ids: list[int]) -> list | Result:
    """Return ORM objects for the given ids, or an err Result if any are missing."""
    tags = []
    for tag_id in tag_ids:
        tag = s.get(model_class, tag_id)
        if tag is None:
            return err(f"{model_class.__tablename__} id={tag_id} not found.")
        tags.append(tag)
    return tags


def _build_problem(data: dict, topic_tags: list, now: datetime) -> Problem:
    number = int(data["number"]) if data.get("number") else None
    return Problem(
        title=data["title"].strip(),
        number=number,
        url=data.get("url") or None,
        official_difficulty=data["official_difficulty"],
        description=data.get("description", ""),
        true_pattern=data.get("true_pattern", ""),
        optimal_time=data.get("optimal_time", ""),
        optimal_space=data.get("optimal_space", ""),
        key_insight=data.get("key_insight", ""),
        source=data.get("source") or None,
        topic_tags=topic_tags,
        created_at=now,
        updated_at=now,
    )


def _apply_problem_fields(problem: Problem, data: dict) -> None:
    problem.title = data["title"].strip()
    problem.number = int(data["number"]) if data.get("number") else None
    problem.url = data.get("url") or None
    problem.official_difficulty = data["official_difficulty"]
    problem.description = data.get("description", "")
    problem.true_pattern = data.get("true_pattern", "")
    problem.optimal_time = data.get("optimal_time", "")
    problem.optimal_space = data.get("optimal_space", "")
    problem.key_insight = data.get("key_insight", "")
    problem.source = data.get("source") or None


def _build_attempt(
    problem_id: int, data: dict, mistake_tags: list, now: datetime
) -> Attempt:
    return Attempt(
        problem_id=problem_id,
        date=data["date"].strip(),
        time_taken_minutes=int(data["time_taken_minutes"]),
        grade="",  # set by scheduler after flush
        hint_used=data.get("hint_used", "none"),
        edge_cases_met=data.get("edge_cases_met", "all"),
        runtime_ideal=bool(data.get("runtime_ideal", False)),
        space_ideal=bool(data.get("space_ideal", False)),
        mistake_notes=data.get("mistake_notes", ""),
        mistake_tags=mistake_tags,
        created_at=now,
        updated_at=now,
    )


def _save_umpire_notes(s: Session, attempt_id: int, notes: dict) -> None:
    """Persist non-blank UMPIRE notes keyed by section_id (int)."""
    for section_id, content in notes.items():
        if str(content).strip():
            s.add(AttemptUmpireNote(
                attempt_id=attempt_id,
                section_id=int(section_id),
                content=content,
            ))


def set_next_review(s: Session, problem_id: int, iso_date: str) -> Result:
    """Override the next review date without touching SM-2 state (n, ease, interval).

    Sets schedule_overridden=True so the UI can surface the override indicator.
    The next logged attempt re-runs SM-2 normally and clears the override flag.
    """
    problem = s.get(Problem, problem_id)
    if problem is None:
        return err("Problem not found.")
    try:
        date.fromisoformat(iso_date)
    except ValueError:
        return err("Date must be in YYYY-MM-DD format.")
    problem.schedule_next_review = iso_date
    problem.schedule_overridden = True
    s.commit()
    return ok(problem)
