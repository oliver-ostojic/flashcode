from __future__ import annotations

from collections import defaultdict

from sqlalchemy import case, func, select
from sqlalchemy.orm import Session

from practice.models import QuestionAttempt


def missed_recent(s: Session) -> list[int]:
    """Questions whose most recent attempt was wrong."""
    latest = (
        select(
            QuestionAttempt.question_id,
            func.max(QuestionAttempt.answered_at).label("max_at"),
        )
        .group_by(QuestionAttempt.question_id)
        .subquery()
    )
    rows = s.execute(
        select(QuestionAttempt.question_id)
        .join(
            latest,
            (QuestionAttempt.question_id == latest.c.question_id)
            & (QuestionAttempt.answered_at == latest.c.max_at),
        )
        .where(QuestionAttempt.was_correct_first_try == False)  # noqa: E712
    ).scalars().all()
    return list(rows)


def missed_threshold(
    s: Session,
    threshold: float = 0.3,
    min_attempts: int = 3,
) -> list[int]:
    """Questions with miss rate > threshold and at least min_attempts total."""
    stats = (
        select(
            QuestionAttempt.question_id,
            func.count().label("total"),
            func.sum(
                case((QuestionAttempt.was_correct_first_try == False, 1), else_=0)  # noqa: E712
            ).label("misses"),
        )
        .group_by(QuestionAttempt.question_id)
        .subquery()
    )
    rows = s.execute(
        select(stats.c.question_id)
        .where(stats.c.total >= min_attempts)
        .where(stats.c.misses * 1.0 / stats.c.total > threshold)
    ).scalars().all()
    return list(rows)


def missed_last_n(s: Session, n: int = 5) -> list[int]:
    """Questions where any of the last N attempts was wrong."""
    attempts = s.execute(
        select(QuestionAttempt).order_by(
            QuestionAttempt.question_id,
            QuestionAttempt.answered_at.desc(),
        )
    ).scalars().all()

    by_question: dict[int, list[QuestionAttempt]] = defaultdict(list)
    for a in attempts:
        by_question[a.question_id].append(a)

    return [
        qid
        for qid, qattempts in by_question.items()
        if any(not a.was_correct_first_try for a in qattempts[:n])
    ]
