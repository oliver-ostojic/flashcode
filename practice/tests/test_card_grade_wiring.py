"""Tests for the SRS grade-wiring helper in routes/practice.py.

_apply_srs_grade is a pure-ish ORM helper (no flask_session): it sets the grade
on an attempt and advances the schedule depending on the SRS role.
"""

from __future__ import annotations

from datetime import datetime

import pytest

from practice.routes.practice import _apply_srs_grade


@pytest.fixture(scope="module")
def app():
    from practice.app import create_app
    return create_app("sqlite:///:memory:")


@pytest.fixture
def db(app):
    from practice.db import get_session
    with get_session("sqlite:///:memory:") as s:
        yield s


def _question(db, status="new"):
    from practice.models import Question, Topic
    t = Topic(name=f"T{datetime.utcnow().timestamp()}")
    db.add(t)
    db.flush()
    q = Question(topic_id=t.id, prompt="Q", answer="A")
    q.schedule_status = status
    db.add(q)
    db.flush()
    return q


def _attempt(db, question, num_attempts):
    from practice.models import PracticeSession, QuestionAttempt
    ps = PracticeSession(mode="srs_review")
    db.add(ps)
    db.flush()
    a = QuestionAttempt(
        session_id=ps.id,
        question_id=question.id,
        was_correct_first_try=(num_attempts == 1),
        num_attempts=num_attempts,
        time_seconds=10.0,
        answered_at=datetime(2026, 6, 9, 10, 0),
    )
    db.add(a)
    db.flush()
    return a


def test_review_role_grades_and_advances(db):
    q = _question(db, status="review")
    q.schedule_n = 1
    q.schedule_interval = 6
    q.schedule_next_review = "2026-06-09"
    a = _attempt(db, q, num_attempts=1)  # → Easy

    _apply_srs_grade(db, q.id, a, "review")

    assert a.grade == "Easy"
    assert q.schedule_n == 2                       # advanced
    assert q.schedule_next_review > "2026-06-09"   # pushed into the future


def test_new_role_initializes_schedule(db):
    q = _question(db, status="new")
    a = _attempt(db, q, num_attempts=1)  # → Easy

    _apply_srs_grade(db, q.id, a, "new")

    assert a.grade == "Easy"
    assert q.schedule_status != "new"              # initialized
    assert q.schedule_next_review is not None


def test_weak_role_grades_but_does_not_advance(db):
    q = _question(db, status="review")
    q.schedule_n = 3
    q.schedule_interval = 15
    q.schedule_next_review = "2026-07-01"
    a = _attempt(db, q, num_attempts=3)  # → Hard

    _apply_srs_grade(db, q.id, a, "weak")

    assert a.grade == "Hard"
    assert q.schedule_n == 3                        # untouched
    assert q.schedule_next_review == "2026-07-01"   # untouched


def test_none_role_leaves_attempt_ungraded(db):
    q = _question(db, status="review")
    a = _attempt(db, q, num_attempts=2)

    _apply_srs_grade(db, q.id, a, None)

    assert a.grade == ""


def test_explicit_grade_override(db):
    q = _question(db, status="review")
    q.schedule_next_review = "2026-06-09"
    a = _attempt(db, q, num_attempts=2)  # would map to Good

    _apply_srs_grade(db, q.id, a, "review", grade="Again")

    assert a.grade == "Again"            # override wins
    assert q.schedule_interval == 1      # lapse resets interval
