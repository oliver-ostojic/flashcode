"""Tests for practice/scheduling/card_selectors.py.

Uses in-memory SQLite via create_app(). Attempts are seeded with explicit
grades since Phase 1 has no UI to set them.
"""

from __future__ import annotations

from datetime import datetime

import pytest

from practice.scheduling.card_selectors import (
    TagWeakness,
    is_due,
    review_queue,
    tag_weakness,
    weak_topic_queue,
)


# ── Fixtures ──────────────────────────────────────────────────────────────────

@pytest.fixture(scope="module")
def app():
    from practice.app import create_app
    return create_app("sqlite:///:memory:")


@pytest.fixture
def db(app):
    from practice.db import get_session
    with get_session("sqlite:///:memory:") as s:
        yield s


def _make_topic(db, name: str = "Topic"):
    from practice.models import Topic
    t = Topic(name=name)
    db.add(t)
    db.flush()
    return t


def _make_question(db, topic_id: int, prompt: str = "Q?"):
    from practice.models import Question
    q = Question(topic_id=topic_id, prompt=prompt, answer="A")
    db.add(q)
    db.flush()
    return q


def _make_tag(db, name: str):
    from practice.models import CardTag
    tag = CardTag(name=name)
    db.add(tag)
    db.flush()
    return tag


def _tag_question(db, question, tag):
    from practice.models import QuestionCardTag
    assoc = QuestionCardTag(question_id=question.id, card_tag_id=tag.id)
    db.add(assoc)
    db.flush()


def _make_attempt(db, question, grade: str, answered_at: datetime):
    from practice.models import PracticeSession, QuestionAttempt
    session = PracticeSession(mode="test")
    db.add(session)
    db.flush()
    attempt = QuestionAttempt(
        session_id=session.id,
        question_id=question.id,
        was_correct_first_try=grade != "Again",
        num_attempts=1,
        time_seconds=30.0,
        answered_at=answered_at,
        grade=grade,
    )
    db.add(attempt)
    db.flush()
    return attempt


def _set_schedule(question, *, status: str, next_review: str | None = None):
    question.schedule_status = status
    question.schedule_next_review = next_review


# ── is_due() ──────────────────────────────────────────────────────────────────

def test_is_due_returns_true_when_review_on_today(db):
    t = _make_topic(db)
    q = _make_question(db, t.id)
    _set_schedule(q, status="learning", next_review="2026-06-09")
    assert is_due(q, "2026-06-09") is True


def test_is_due_returns_true_when_overdue(db):
    t = _make_topic(db)
    q = _make_question(db, t.id)
    _set_schedule(q, status="review", next_review="2026-05-01")
    assert is_due(q, "2026-06-09") is True


def test_is_due_returns_false_when_future(db):
    t = _make_topic(db)
    q = _make_question(db, t.id)
    _set_schedule(q, status="learning", next_review="2026-06-20")
    assert is_due(q, "2026-06-09") is False


def test_is_due_returns_false_for_mastered(db):
    t = _make_topic(db)
    q = _make_question(db, t.id)
    _set_schedule(q, status="mastered", next_review="2026-01-01")
    assert is_due(q, "2026-06-09") is False


def test_is_due_returns_false_with_no_next_review(db):
    t = _make_topic(db)
    q = _make_question(db, t.id)
    _set_schedule(q, status="new", next_review=None)
    assert is_due(q, "2026-06-09") is False


# ── review_queue() ────────────────────────────────────────────────────────────

def test_review_queue_includes_due_cards(db):
    t = _make_topic(db, "RQ Topic A")
    q = _make_question(db, t.id, "RQ Due Card")
    q.schedule_status = "learning"
    q.schedule_next_review = "2026-06-09"
    db.flush()

    queue = review_queue(db, "2026-06-09")
    assert any(c.prompt == "RQ Due Card" for c in queue)


def test_review_queue_excludes_future_cards(db):
    t = _make_topic(db, "RQ Topic B")
    q = _make_question(db, t.id, "RQ Future Card")
    q.schedule_status = "review"
    q.schedule_next_review = "2026-07-01"
    db.flush()

    queue = review_queue(db, "2026-06-09")
    assert not any(c.prompt == "RQ Future Card" for c in queue)


def test_review_queue_excludes_mastered(db):
    t = _make_topic(db, "RQ Topic C")
    q = _make_question(db, t.id, "RQ Mastered Card")
    q.schedule_status = "mastered"
    q.schedule_next_review = "2026-01-01"
    db.flush()

    queue = review_queue(db, "2026-06-09")
    assert not any(c.prompt == "RQ Mastered Card" for c in queue)


def test_review_queue_ordered_most_overdue_first(db):
    t = _make_topic(db, "RQ Ordering Topic")
    q_old = _make_question(db, t.id, "RQ Old Due")
    q_new = _make_question(db, t.id, "RQ New Due")
    q_old.schedule_status = "review"
    q_old.schedule_next_review = "2026-05-01"
    q_new.schedule_status = "review"
    q_new.schedule_next_review = "2026-06-08"
    db.flush()

    queue = review_queue(db, "2026-06-09")
    prompts = [c.prompt for c in queue]
    old_idx = prompts.index("RQ Old Due")
    new_idx = prompts.index("RQ New Due")
    assert old_idx < new_idx


# ── tag_weakness() ────────────────────────────────────────────────────────────

def test_tag_weakness_computes_miss_rate(db):
    t = _make_topic(db, "TW Topic A")
    q = _make_question(db, t.id, "TW Q1")
    tag = _make_tag(db, "TW Tag A")
    _tag_question(db, q, tag)

    # 2 Again + 1 Good = 66.7% miss rate
    _make_attempt(db, q, "Again", datetime(2026, 6, 5))
    _make_attempt(db, q, "Again", datetime(2026, 6, 6))
    _make_attempt(db, q, "Good",  datetime(2026, 6, 7))

    results = tag_weakness(db, "2026-06-01", "2026-06-09", min_attempts=3)
    match = next((tw for tw in results if tw.tag_name == "TW Tag A"), None)
    assert match is not None
    assert match.attempts == 3
    assert match.misses == 2
    assert abs(match.miss_rate - 2 / 3) < 0.001


def test_tag_weakness_excludes_ungraded_attempts(db):
    t = _make_topic(db, "TW Topic B")
    q = _make_question(db, t.id, "TW Q2")
    tag = _make_tag(db, "TW Tag B")
    _tag_question(db, q, tag)

    _make_attempt(db, q, "",      datetime(2026, 6, 5))  # ungraded
    _make_attempt(db, q, "Again", datetime(2026, 6, 6))
    _make_attempt(db, q, "Good",  datetime(2026, 6, 7))
    _make_attempt(db, q, "Good",  datetime(2026, 6, 8))

    results = tag_weakness(db, "2026-06-01", "2026-06-09", min_attempts=3)
    match = next((tw for tw in results if tw.tag_name == "TW Tag B"), None)
    assert match is not None
    assert match.attempts == 3   # ungraded excluded


def test_tag_weakness_min_attempts_floor(db):
    t = _make_topic(db, "TW Topic C")
    q = _make_question(db, t.id, "TW Q3")
    tag = _make_tag(db, "TW Tag C")
    _tag_question(db, q, tag)

    _make_attempt(db, q, "Again", datetime(2026, 6, 5))
    _make_attempt(db, q, "Again", datetime(2026, 6, 6))

    results = tag_weakness(db, "2026-06-01", "2026-06-09", min_attempts=3)
    match = next((tw for tw in results if tw.tag_name == "TW Tag C"), None)
    assert match is None  # below floor


def test_tag_weakness_window_filtering(db):
    t = _make_topic(db, "TW Topic D")
    q = _make_question(db, t.id, "TW Q4")
    tag = _make_tag(db, "TW Tag D")
    _tag_question(db, q, tag)

    # attempts outside window should be ignored
    _make_attempt(db, q, "Again", datetime(2026, 5, 1))   # before window
    _make_attempt(db, q, "Good",  datetime(2026, 6, 5))   # inside
    _make_attempt(db, q, "Good",  datetime(2026, 6, 6))   # inside
    _make_attempt(db, q, "Good",  datetime(2026, 6, 7))   # inside

    results = tag_weakness(db, "2026-06-01", "2026-06-09", min_attempts=3)
    match = next((tw for tw in results if tw.tag_name == "TW Tag D"), None)
    assert match is not None
    assert match.attempts == 3   # outside-window attempt not counted


def test_tag_weakness_sorted_by_miss_rate_desc(db):
    t = _make_topic(db, "TW Topic E")
    q1 = _make_question(db, t.id, "TW Q5a")
    q2 = _make_question(db, t.id, "TW Q5b")
    tag_high = _make_tag(db, "TW High Miss")
    tag_low  = _make_tag(db, "TW Low Miss")
    _tag_question(db, q1, tag_high)
    _tag_question(db, q2, tag_low)

    # High miss tag: 3/3 misses
    for d in [1, 2, 3]:
        _make_attempt(db, q1, "Again", datetime(2026, 6, d))

    # Low miss tag: 0/3 misses
    for d in [4, 5, 6]:
        _make_attempt(db, q2, "Good", datetime(2026, 6, d))

    results = tag_weakness(db, "2026-06-01", "2026-06-09", min_attempts=3)
    names = [tw.tag_name for tw in results]
    high_idx = names.index("TW High Miss")
    low_idx  = names.index("TW Low Miss")
    assert high_idx < low_idx


# ── weak_topic_queue() ────────────────────────────────────────────────────────

def test_weak_topic_queue_returns_reviewed_tagged_cards(db):
    t = _make_topic(db, "WTQ Topic A")
    q1 = _make_question(db, t.id, "WTQ Card 1")
    q2 = _make_question(db, t.id, "WTQ Card 2")
    q1.schedule_status = "review"
    q2.schedule_status = "learning"
    tag = _make_tag(db, "WTQ Tag A")
    _tag_question(db, q1, tag)
    _tag_question(db, q2, tag)
    db.flush()

    queue = weak_topic_queue(db, tag.id)
    ids = {c.id for c in queue}
    assert q1.id in ids
    assert q2.id in ids


def test_weak_topic_queue_includes_regardless_of_due_status(db):
    t = _make_topic(db, "WTQ Topic B")
    q_mastered = _make_question(db, t.id, "WTQ Mastered")
    q_review   = _make_question(db, t.id, "WTQ Review")
    tag = _make_tag(db, "WTQ Tag B")
    _tag_question(db, q_mastered, tag)
    _tag_question(db, q_review, tag)

    q_mastered.schedule_status = "mastered"
    q_review.schedule_status = "review"
    db.flush()

    queue = weak_topic_queue(db, tag.id)
    ids = {c.id for c in queue}
    assert q_mastered.id in ids
    assert q_review.id in ids


def test_weak_topic_queue_excludes_new_cards(db):
    t = _make_topic(db, "WTQ Topic New")
    q_reviewed = _make_question(db, t.id, "WTQ Reviewed")
    q_new      = _make_question(db, t.id, "WTQ Still New")
    q_reviewed.schedule_status = "review"
    # q_new keeps the default "new" status
    tag = _make_tag(db, "WTQ Tag New")
    _tag_question(db, q_reviewed, tag)
    _tag_question(db, q_new, tag)
    db.flush()

    queue = weak_topic_queue(db, tag.id)
    ids = {c.id for c in queue}
    assert q_reviewed.id in ids
    assert q_new.id not in ids


def test_weak_topic_queue_orders_most_missed_first(db):
    t = _make_topic(db, "WTQ Topic Order")
    q_low  = _make_question(db, t.id, "WTQ Low Miss")
    q_high = _make_question(db, t.id, "WTQ High Miss")
    q_low.schedule_status = "review"
    q_high.schedule_status = "review"
    tag = _make_tag(db, "WTQ Tag Order")
    _tag_question(db, q_low, tag)
    _tag_question(db, q_high, tag)
    db.flush()

    _make_attempt(db, q_low, "Again", datetime(2026, 6, 1))
    for d in [2, 3, 4]:
        _make_attempt(db, q_high, "Again", datetime(2026, 6, d))

    queue = weak_topic_queue(db, tag.id)
    ids = [c.id for c in queue]
    assert ids.index(q_high.id) < ids.index(q_low.id)


def test_weak_topic_queue_respects_limit(db):
    t = _make_topic(db, "WTQ Topic Limit")
    tag = _make_tag(db, "WTQ Tag Limit")
    for i in range(5):
        q = _make_question(db, t.id, f"WTQ Limit {i}")
        q.schedule_status = "review"
        _tag_question(db, q, tag)
    db.flush()

    queue = weak_topic_queue(db, tag.id, limit=2)
    assert len(queue) == 2


def test_weak_topic_queue_excludes_untagged_cards(db):
    t = _make_topic(db, "WTQ Topic C")
    q_tagged   = _make_question(db, t.id, "WTQ Tagged")
    q_untagged = _make_question(db, t.id, "WTQ Untagged")
    q_tagged.schedule_status = "review"
    q_untagged.schedule_status = "review"
    tag = _make_tag(db, "WTQ Tag C")
    _tag_question(db, q_tagged, tag)
    db.flush()

    queue = weak_topic_queue(db, tag.id)
    ids = {c.id for c in queue}
    assert q_tagged.id in ids
    assert q_untagged.id not in ids
