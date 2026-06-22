"""Tests for the dashboard selector reads in card_selectors.py.

In-memory SQLite via create_app(), mirroring test_card_selectors.py.
"""

from __future__ import annotations

from datetime import datetime

import pytest

from practice.scheduling.card_selectors import (
    attempts_per_day,
    count_new_started_today,
    new_card_queue,
    new_cards_by_deck,
    review_dates_in_window,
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


def _make_topic(db, name: str):
    from practice.models import Topic
    t = Topic(name=name)
    db.add(t)
    db.flush()
    return t


def _make_question(db, topic_id: int, prompt: str = "Q?", status: str = "new"):
    from practice.models import Question
    q = Question(topic_id=topic_id, prompt=prompt, answer="A")
    q.schedule_status = status
    db.add(q)
    db.flush()
    return q


def _make_attempt(db, question, answered_at: datetime, grade: str = "Good"):
    from practice.models import PracticeSession, QuestionAttempt
    session = PracticeSession(mode="test")
    db.add(session)
    db.flush()
    a = QuestionAttempt(
        session_id=session.id,
        question_id=question.id,
        was_correct_first_try=True,
        num_attempts=1,
        time_seconds=10.0,
        answered_at=answered_at,
        grade=grade,
    )
    db.add(a)
    db.flush()
    return a


def _set_review(question, next_review: str, status: str = "review"):
    question.schedule_status = status
    question.schedule_next_review = next_review


# ── attempts_per_day() ────────────────────────────────────────────────────────

def test_attempts_per_day_counts_by_date(db):
    t = _make_topic(db, "APD Topic")
    q = _make_question(db, t.id, "APD Q", status="review")
    _make_attempt(db, q, datetime(2026, 6, 5, 9, 0))
    _make_attempt(db, q, datetime(2026, 6, 5, 18, 0))
    _make_attempt(db, q, datetime(2026, 6, 6, 12, 0))

    counts = attempts_per_day(db, "2026-06-01", "2026-06-30")
    assert counts.get("2026-06-05") == 2
    assert counts.get("2026-06-06") == 1


def test_attempts_per_day_excludes_outside_window(db):
    t = _make_topic(db, "APD Window")
    q = _make_question(db, t.id, "APD W Q", status="review")
    _make_attempt(db, q, datetime(2026, 5, 1, 9, 0))   # before window
    _make_attempt(db, q, datetime(2026, 6, 10, 9, 0))  # inside

    counts = attempts_per_day(db, "2026-06-01", "2026-06-30")
    assert "2026-05-01" not in counts
    assert counts.get("2026-06-10") == 1


# ── review_dates_in_window() ──────────────────────────────────────────────────

def test_review_dates_in_window_collects_next_reviews(db):
    t = _make_topic(db, "RDW Topic")
    q1 = _make_question(db, t.id, "RDW 1")
    q2 = _make_question(db, t.id, "RDW 2")
    _set_review(q1, "2026-06-15")
    _set_review(q2, "2026-06-20")
    db.flush()

    dates = review_dates_in_window(db, "2026-06-01", "2026-06-30")
    assert "2026-06-15" in dates
    assert "2026-06-20" in dates


def test_review_dates_in_window_excludes_mastered_and_outside(db):
    t = _make_topic(db, "RDW Excl")
    q_master = _make_question(db, t.id, "RDW Mastered")
    q_far    = _make_question(db, t.id, "RDW Far")
    _set_review(q_master, "2026-06-15", status="mastered")
    _set_review(q_far, "2026-09-01")
    db.flush()

    dates = review_dates_in_window(db, "2026-06-01", "2026-06-30")
    assert "2026-06-15" not in dates   # mastered excluded
    assert "2026-09-01" not in dates   # outside window


# ── new_cards_by_deck() ───────────────────────────────────────────────────────

def test_new_cards_by_deck_counts_new_only(db):
    t = _make_topic(db, "NCB Deck")
    _make_question(db, t.id, "NCB new 1", status="new")
    _make_question(db, t.id, "NCB new 2", status="new")
    _make_question(db, t.id, "NCB reviewed", status="review")

    rows = new_cards_by_deck(db)
    match = next((r for r in rows if r["topic_name"] == "NCB Deck"), None)
    assert match is not None
    assert match["new_count"] == 2


def test_new_cards_by_deck_omits_decks_without_new(db):
    t = _make_topic(db, "NCB AllReviewed")
    _make_question(db, t.id, "NCB r", status="review")

    rows = new_cards_by_deck(db)
    assert not any(r["topic_name"] == "NCB AllReviewed" for r in rows)


# ── new_card_queue() + daily cap ──────────────────────────────────────────────

def test_new_card_queue_unlimited_returns_all_new(db):
    t = _make_topic(db, "NCQ Unlimited")
    for i in range(4):
        _make_question(db, t.id, f"NCQ u {i}", status="new")

    queue = new_card_queue(db, t.id, "2026-06-09", new_cap=0)
    assert len(queue) == 4


def test_new_card_queue_respects_cap(db):
    t = _make_topic(db, "NCQ Cap")
    for i in range(10):
        _make_question(db, t.id, f"NCQ c {i}", status="new")

    queue = new_card_queue(db, t.id, "2026-06-09", new_cap=3)
    assert len(queue) == 3


def test_new_card_queue_cap_accounts_for_already_started_today(db):
    t = _make_topic(db, "NCQ Started")
    started = _make_question(db, t.id, "NCQ already", status="learning")
    # Its first-ever attempt is today → counts against the cap.
    _make_attempt(db, started, datetime(2026, 6, 9, 8, 0))
    for i in range(10):
        _make_question(db, t.id, f"NCQ fresh {i}", status="new")

    assert count_new_started_today(db, "2026-06-09") == 1
    queue = new_card_queue(db, t.id, "2026-06-09", new_cap=3)
    assert len(queue) == 2   # cap 3 minus 1 already started today


def test_new_card_queue_cap_exhausted_returns_empty(db):
    t = _make_topic(db, "NCQ Exhausted")
    for i in range(2):
        q = _make_question(db, t.id, f"NCQ done {i}", status="learning")
        _make_attempt(db, q, datetime(2026, 6, 9, 8, 0))
    _make_question(db, t.id, "NCQ leftover", status="new")

    queue = new_card_queue(db, t.id, "2026-06-09", new_cap=2)
    assert queue == []
