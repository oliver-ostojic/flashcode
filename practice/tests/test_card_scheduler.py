"""Tests for practice/scheduling/card_scheduler.py.

Uses an in-memory SQLite DB via create_app() following the same pattern as
test_tracker_sm2.py. Graded attempts are seeded directly (no UI needed).
"""

from __future__ import annotations

from datetime import datetime

import pytest

from practice.scheduling.card_scheduler import (
    GRADE_TO_QUALITY,
    DEFAULT_MASTERY_THRESHOLD_DAYS,
    recompute_schedule,
    run,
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


def _make_question(db):
    from practice.models import Question, Topic
    topic = Topic(name="Test Topic")
    db.add(topic)
    db.flush()
    q = Question(topic_id=topic.id, prompt="Q?", answer="A")
    db.add(q)
    db.flush()
    return q


def _make_attempt(db, question, grade: str, answered_at: datetime | None = None):
    from practice.models import PracticeSession, QuestionAttempt
    session = PracticeSession(mode="test")
    db.add(session)
    db.flush()
    attempt = QuestionAttempt(
        session_id=session.id,
        question_id=question.id,
        was_correct_first_try=True,
        num_attempts=1,
        time_seconds=30.0,
        answered_at=answered_at or datetime(2026, 6, 1),
        grade=grade,
    )
    db.add(attempt)
    db.flush()
    return attempt


# ── Grade → quality mapping ───────────────────────────────────────────────────

def test_grade_to_quality_again():
    assert GRADE_TO_QUALITY["Again"] == 2


def test_grade_to_quality_hard():
    assert GRADE_TO_QUALITY["Hard"] == 3


def test_grade_to_quality_good():
    assert GRADE_TO_QUALITY["Good"] == 4


def test_grade_to_quality_easy():
    assert GRADE_TO_QUALITY["Easy"] == 5


# ── run() — first solve ───────────────────────────────────────────────────────

def test_run_good_first_solve_sets_interval_1(db):
    q = _make_question(db)
    a = _make_attempt(db, q, "Good", datetime(2026, 6, 1))
    run(q, a)
    assert q.schedule_interval == 1
    assert q.schedule_status == "learning"
    assert q.schedule_next_review == "2026-06-02"
    assert q.schedule_n == 1


def test_run_easy_first_solve_sets_interval_1(db):
    q = _make_question(db)
    a = _make_attempt(db, q, "Easy", datetime(2026, 6, 1))
    run(q, a)
    assert q.schedule_interval == 1
    assert q.schedule_status == "learning"


def test_run_again_first_solve_resets_to_interval_1(db):
    q = _make_question(db)
    a = _make_attempt(db, q, "Again", datetime(2026, 6, 1))
    run(q, a)
    assert q.schedule_n == 0
    assert q.schedule_interval == 1
    assert q.schedule_status == "learning"


def test_run_clears_schedule_overridden(db):
    q = _make_question(db)
    q.schedule_overridden = True
    a = _make_attempt(db, q, "Good", datetime(2026, 6, 1))
    run(q, a)
    assert q.schedule_overridden is False


# ── run() — second review advances schedule ───────────────────────────────────

def test_run_good_second_review_advances_n_and_interval(db):
    q = _make_question(db)
    a1 = _make_attempt(db, q, "Good", datetime(2026, 6, 1))
    run(q, a1)
    a2 = _make_attempt(db, q, "Good", datetime(2026, 6, 2))
    run(q, a2)
    assert q.schedule_n == 2
    assert q.schedule_interval == 6
    assert q.schedule_status == "review"


# ── run() — lapse (Again) resets n ───────────────────────────────────────────

def test_run_again_after_progress_resets_n_to_0(db):
    q = _make_question(db)
    for d, grade in [(1, "Good"), (2, "Good"), (3, "Good")]:
        a = _make_attempt(db, q, grade, datetime(2026, 6, d))
        run(q, a)
    assert q.schedule_n == 3

    a_lapse = _make_attempt(db, q, "Again", datetime(2026, 6, 10))
    run(q, a_lapse)
    assert q.schedule_n == 0
    assert q.schedule_interval == 1
    assert q.schedule_status == "learning"


# ── run() — unknown grade raises ValueError ───────────────────────────────────

def test_run_unknown_grade_raises_value_error(db):
    q = _make_question(db)
    a = _make_attempt(db, q, "Perfect", datetime(2026, 6, 1))
    with pytest.raises(ValueError, match="Unknown grade"):
        run(q, a)


def test_run_empty_grade_raises_value_error(db):
    q = _make_question(db)
    a = _make_attempt(db, q, "", datetime(2026, 6, 1))
    with pytest.raises(ValueError, match="Unknown grade"):
        run(q, a)


# ── recompute_schedule() ──────────────────────────────────────────────────────

def test_recompute_schedule_replays_attempts_in_order(db):
    q = _make_question(db)
    attempts = [
        _make_attempt(db, q, "Good", datetime(2026, 6, 1)),
        _make_attempt(db, q, "Good", datetime(2026, 6, 2)),
    ]
    recompute_schedule(q, attempts)
    assert q.schedule_n == 2
    assert q.schedule_interval == 6
    assert q.schedule_status == "review"


def test_recompute_schedule_skips_ungraded_attempts(db):
    q = _make_question(db)
    attempts = [
        _make_attempt(db, q, "", datetime(2026, 6, 1)),   # ungraded
        _make_attempt(db, q, "Good", datetime(2026, 6, 2)),
    ]
    recompute_schedule(q, attempts)
    assert q.schedule_n == 1   # only one graded attempt replayed


def test_recompute_schedule_resets_before_replay(db):
    q = _make_question(db)
    a = _make_attempt(db, q, "Good", datetime(2026, 6, 1))
    run(q, a)
    assert q.schedule_n == 1

    # recompute with no attempts → back to defaults
    recompute_schedule(q, [])
    assert q.schedule_n == 0
    assert q.schedule_status == "new"
    assert q.schedule_next_review is None
