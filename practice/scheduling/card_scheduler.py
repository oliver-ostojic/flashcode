"""Card-level SM-2 scheduler.

Bridges the pure SM-2 kernel and the Question/QuestionAttempt ORM models.
Unlike the tracker scheduler, grade is an explicit input (self-graded or
cloze auto-graded) rather than derived from performance metrics.
"""

from __future__ import annotations

from practice.models import Question, QuestionAttempt
from practice.scheduling.sm2 import sm2

GRADE_TO_QUALITY: dict[str, int] = {
    "Again": 2,
    "Hard": 3,
    "Good": 4,
    "Easy": 5,
}

DEFAULT_MASTERY_THRESHOLD_DAYS = 180


def run(
    question: Question,
    attempt: QuestionAttempt,
    mastery_threshold_days: int = DEFAULT_MASTERY_THRESHOLD_DAYS,
    today: str | None = None,
) -> None:
    """Map attempt.grade → quality → sm2() and apply the new schedule to question.

    Args:
        question: The card being reviewed; schedule fields are mutated in-place.
        attempt: The graded attempt; must have grade set to a valid key.
        mastery_threshold_days: Interval (days) at which the card is considered mastered.
        today: Local date as YYYY-MM-DD. Defaults to answered_at's date (used when
               replaying historical attempts). Pass date.today().isoformat() for live
               scheduling so UTC drift doesn't shift next_review by an extra day.

    Raises:
        ValueError: If attempt.grade is not a recognised grade key.
    """
    quality = _grade_to_quality(attempt.grade)
    attempt_date = today if today is not None else attempt.answered_at.date().isoformat()
    new_schedule = sm2(_to_dict(question), quality, attempt_date, mastery_threshold_days)
    _apply(question, new_schedule)
    question.schedule_overridden = False


def recompute_schedule(
    question: Question,
    attempts: list[QuestionAttempt],
    mastery_threshold_days: int = DEFAULT_MASTERY_THRESHOLD_DAYS,
) -> None:
    """Reset schedule to defaults then replay graded attempts chronologically.

    Call this after editing or deleting an attempt so the card's SM-2 state
    reflects only what was actually logged.

    Args:
        question: Card whose schedule will be reset and replayed.
        attempts: All attempts for the card (ungraded ones are skipped).
        mastery_threshold_days: Forwarded to run().
    """
    _reset_schedule(question)
    for attempt in sorted(attempts, key=lambda a: a.answered_at):
        if attempt.grade not in GRADE_TO_QUALITY:
            continue
        run(question, attempt, mastery_threshold_days)


def _grade_to_quality(grade: str) -> int:
    if grade not in GRADE_TO_QUALITY:
        raise ValueError(
            f"Unknown grade {grade!r}. Valid grades: {list(GRADE_TO_QUALITY)}"
        )
    return GRADE_TO_QUALITY[grade]


def _to_dict(question: Question) -> dict:
    return {
        "n": question.schedule_n,
        "ease": question.schedule_ease,
        "interval": question.schedule_interval,
        "next_review": question.schedule_next_review,
        "status": question.schedule_status,
    }


def _apply(question: Question, schedule: dict) -> None:
    question.schedule_n = schedule["n"]
    question.schedule_ease = schedule["ease"]
    question.schedule_interval = schedule["interval"]
    question.schedule_next_review = schedule["next_review"]
    question.schedule_status = schedule["status"]


def _reset_schedule(question: Question) -> None:
    question.schedule_n = 0
    question.schedule_ease = 2.5
    question.schedule_interval = 0
    question.schedule_next_review = None
    question.schedule_status = "new"
    question.schedule_overridden = False
