"""Pure derived reads for card scheduling — never modify state, always take a Session.

Today is always passed in as a string; these functions never read the clock.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date

from sqlalchemy import func, select
from sqlalchemy.orm import Session, selectinload

from practice.models import CardTag, Question, QuestionAttempt, QuestionCardTag, Topic


@dataclass
class TagWeakness:
    """Miss-rate summary for a single CardTag over a time window."""

    tag_id: int
    tag_name: str
    attempts: int
    misses: int
    miss_rate: float


def is_due(question: Question, today: str) -> bool:
    """Return True if the card has a review due on or before today.

    Mastered cards never appear in the review queue.
    Today is injected — never read from the clock inside this function.
    """
    if question.schedule_status == "mastered":
        return False
    if not question.schedule_next_review:
        return False
    return question.schedule_next_review <= today


def cards_due_on(s: Session, day: str) -> list[Question]:
    """Return non-mastered cards scheduled for exactly `day` (no accumulation).

    Used for previewing a future calendar date. Ordered by id for stability.
    """
    cards = s.execute(
        select(Question)
        .where(Question.schedule_status != "mastered")
        .where(Question.schedule_next_review == day)
        .options(selectinload(Question.card_tags))
    ).scalars().all()
    return sorted(cards, key=lambda q: q.id)


def review_queue(s: Session, today: str) -> list[Question]:
    """Queue A: all non-mastered cards with a review due on or before today.

    Ordered most-overdue first (next_review ascending, then id ascending).
    Uses selectinload to avoid N+1 on card_tags.

    Args:
        s: Active SQLAlchemy session.
        today: Current date as YYYY-MM-DD string. Never read from the clock here.
    """
    cards = s.execute(
        select(Question)
        .where(Question.schedule_status != "mastered")
        .where(Question.schedule_next_review.is_not(None))
        .where(Question.schedule_next_review <= today)
        .options(selectinload(Question.card_tags))
    ).scalars().all()

    return sorted(cards, key=lambda q: (q.schedule_next_review, q.id))


def tag_weakness(
    s: Session,
    window_start: str,
    today: str,
    min_attempts: int = 3,
) -> list[TagWeakness]:
    """Queue B ranking: tags sorted by miss rate over a rolling window.

    Only counts graded attempts (grade != ""). A miss is grade == "Again".
    Tags with fewer than min_attempts total graded attempts are excluded.

    Args:
        s: Active SQLAlchemy session.
        window_start: Earliest date (inclusive) to include, as YYYY-MM-DD.
        today: Latest date (inclusive) to include, as YYYY-MM-DD.
        min_attempts: Minimum graded attempts required to include a tag.

    Returns:
        List of TagWeakness sorted by miss_rate descending.
    """
    # Load all card tags with their associated question IDs
    tags = s.execute(select(CardTag)).scalars().all()
    if not tags:
        return []

    # Build question_id → [tag_id] mapping from the association table
    assoc_rows = s.execute(
        select(QuestionCardTag.question_id, QuestionCardTag.card_tag_id)
    ).all()
    question_to_tags: dict[int, list[int]] = {}
    for qid, tid in assoc_rows:
        question_to_tags.setdefault(qid, []).append(tid)

    # Fetch graded attempts within the window
    window_attempts = s.execute(
        select(QuestionAttempt)
        .where(QuestionAttempt.grade != "")
    ).scalars().all()

    # Filter to window by date (answered_at is a datetime; compare date portion)
    start = date.fromisoformat(window_start)
    end = date.fromisoformat(today)
    in_window = [
        a for a in window_attempts
        if start <= a.answered_at.date() <= end
    ]

    # Aggregate per tag
    tag_stats: dict[int, dict] = {t.id: {"name": t.name, "attempts": 0, "misses": 0} for t in tags}
    for attempt in in_window:
        for tid in question_to_tags.get(attempt.question_id, []):
            if tid in tag_stats:
                tag_stats[tid]["attempts"] += 1
                if attempt.grade != "Easy":
                    tag_stats[tid]["misses"] += 1

    results = []
    for tid, stats in tag_stats.items():
        if stats["attempts"] < min_attempts:
            continue
        if stats["misses"] == 0:
            continue
        miss_rate = stats["misses"] / stats["attempts"]
        results.append(TagWeakness(
            tag_id=tid,
            tag_name=stats["name"],
            attempts=stats["attempts"],
            misses=stats["misses"],
            miss_rate=miss_rate,
        ))

    return sorted(results, key=lambda tw: tw.miss_rate, reverse=True)


def weak_topic_queue(
    s: Session,
    tag_id: int,
    limit: int | None = None,
) -> list[Question]:
    """Queue B contents: cards carrying tag_id, most-missed first.

    New cards (schedule_status == "new") are excluded — they belong to the
    New queue (Queue C) and have no graded history to be "weak". Ordering is by
    all-time lapse count (grade == "Again") descending, then id ascending.

    Args:
        s: Active SQLAlchemy session.
        tag_id: The CardTag.id to filter by.
        limit: If given, return at most this many cards from the front.
    """
    cards = s.execute(
        select(Question)
        .join(QuestionCardTag, Question.id == QuestionCardTag.question_id)
        .where(QuestionCardTag.card_tag_id == tag_id)
        .where(Question.schedule_status != "new")
        .options(selectinload(Question.card_tags))
    ).scalars().all()

    again_counts = dict(
        s.execute(
            select(QuestionAttempt.question_id, func.count())
            .where(QuestionAttempt.grade == "Again")
            .group_by(QuestionAttempt.question_id)
        ).all()
    )

    ordered = sorted(cards, key=lambda q: (-again_counts.get(q.id, 0), q.id))
    return ordered[:limit] if limit is not None else ordered


# ── Dashboard reads (history charts, calendar, new-card queue) ─────────────────


def attempts_per_day(s: Session, start: str, end: str) -> dict[str, int]:
    """Return {YYYY-MM-DD: attempt_count} for each day in [start, end] with attempts.

    Groups QuestionAttempt rows by local date. answered_at is stored as UTC so we
    apply the 'localtime' modifier to avoid evening sessions crossing into the next
    UTC day and appearing as future dates in the chart.
    """
    local_date = func.date(QuestionAttempt.answered_at, "localtime")
    rows = s.execute(
        select(
            local_date.label("day"),
            func.count().label("cnt"),
        )
        .where(local_date >= start)
        .where(local_date <= end)
        .group_by(local_date)
    ).all()
    return {row.day: row.cnt for row in rows}


def review_dates_in_window(s: Session, start: str, end: str) -> set[str]:
    """Return the set of YYYY-MM-DD dates with at least one scheduled review.

    Only non-mastered cards with a next_review date in [start, end] count.
    """
    rows = s.execute(
        select(Question.schedule_next_review)
        .where(Question.schedule_status != "mastered")
        .where(Question.schedule_next_review.is_not(None))
        .where(Question.schedule_next_review >= start)
        .where(Question.schedule_next_review <= end)
    ).scalars()
    return set(rows)


def new_cards_by_deck(s: Session) -> list[dict]:
    """Return one row per deck holding never-reviewed cards, for the New queue.

    Each row: {topic_id, topic_name, new_count}. Sorted by deck name.
    """
    rows = s.execute(
        select(Topic.id, Topic.name, func.count(Question.id))
        .join(Question, Question.topic_id == Topic.id)
        .where(Question.schedule_status == "new")
        .group_by(Topic.id, Topic.name)
        .order_by(Topic.name)
    ).all()
    return [
        {"topic_id": r[0], "topic_name": r[1], "new_count": r[2]}
        for r in rows
    ]


def count_new_started_today(s: Session, today: str) -> int:
    """Return how many cards had their first-ever attempt on `today`.

    Used to enforce the daily new-card cap across decks.
    """
    first_day = (
        select(
            QuestionAttempt.question_id,
            func.min(func.date(QuestionAttempt.answered_at, "localtime")).label("first_day"),
        )
        .group_by(QuestionAttempt.question_id)
        .subquery()
    )
    result = s.execute(
        select(func.count())
        .select_from(first_day)
        .where(first_day.c.first_day == today)
    ).scalar()
    return result or 0


def new_card_queue(
    s: Session,
    topic_id: int,
    today: str,
    new_cap: int = 0,
) -> list[Question]:
    """Return a deck's never-reviewed cards to study, honoring the daily cap.

    Args:
        s: Active SQLAlchemy session.
        topic_id: The deck to pull new cards from.
        today: Current date as YYYY-MM-DD (for cap accounting).
        new_cap: Daily cap on new cards across all decks; 0 means unlimited.
    """
    cards = list(
        s.execute(
            select(Question)
            .where(Question.topic_id == topic_id)
            .where(Question.schedule_status == "new")
            .order_by(Question.id)
        ).scalars()
    )
    if new_cap and new_cap > 0:
        remaining = max(0, new_cap - count_new_started_today(s, today))
        cards = cards[:remaining]
    return cards
