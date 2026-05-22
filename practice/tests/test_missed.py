from datetime import datetime, timedelta

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from practice.db import Base
from practice.missed import missed_last_n, missed_recent, missed_threshold
from practice.models import PracticeSession, Question, QuestionAttempt, SessionTopic, Topic


@pytest.fixture()
def s():
    engine = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(engine)
    with Session(engine) as session:
        yield session


def _topic(s: Session, name: str = "T") -> Topic:
    t = Topic(name=name)
    s.add(t)
    s.flush()
    return t


def _question(s: Session, topic: Topic, prompt: str = "Q", answer: str = "A") -> Question:
    q = Question(topic_id=topic.id, prompt=prompt, answer=answer)
    s.add(q)
    s.flush()
    return q


def _session(s: Session) -> PracticeSession:
    ps = PracticeSession(mode="normal")
    s.add(ps)
    s.flush()
    return ps


def _attempt(
    s: Session,
    session: PracticeSession,
    question: Question,
    correct: bool,
    minutes_ago: int = 0,
) -> QuestionAttempt:
    at = QuestionAttempt(
        session_id=session.id,
        question_id=question.id,
        was_correct_first_try=correct,
        num_attempts=1,
        time_seconds=1.0,
        answered_at=datetime.utcnow() - timedelta(minutes=minutes_ago),
    )
    s.add(at)
    s.flush()
    return at


# ── missed_recent ────────────────────────────────────────────────────────────

class TestMissedRecent:
    def test_question_with_most_recent_wrong_included(self, s):
        t = _topic(s)
        q = _question(s, t)
        ps = _session(s)
        _attempt(s, ps, q, correct=True,  minutes_ago=10)
        _attempt(s, ps, q, correct=False, minutes_ago=1)
        assert q.id in missed_recent(s)

    def test_question_with_most_recent_correct_excluded(self, s):
        t = _topic(s)
        q = _question(s, t)
        ps = _session(s)
        _attempt(s, ps, q, correct=False, minutes_ago=10)
        _attempt(s, ps, q, correct=True,  minutes_ago=1)
        assert q.id not in missed_recent(s)

    def test_question_with_no_attempts_excluded(self, s):
        t = _topic(s)
        q = _question(s, t)
        assert q.id not in missed_recent(s)

    def test_only_ever_wrong_included(self, s):
        t = _topic(s)
        q = _question(s, t)
        ps = _session(s)
        _attempt(s, ps, q, correct=False, minutes_ago=5)
        assert q.id in missed_recent(s)

    def test_only_ever_correct_excluded(self, s):
        t = _topic(s)
        q = _question(s, t)
        ps = _session(s)
        _attempt(s, ps, q, correct=True, minutes_ago=5)
        assert q.id not in missed_recent(s)

    def test_multiple_questions_independent(self, s):
        t = _topic(s)
        q1 = _question(s, t, "Q1")
        q2 = _question(s, t, "Q2")
        ps = _session(s)
        _attempt(s, ps, q1, correct=False, minutes_ago=1)
        _attempt(s, ps, q2, correct=True,  minutes_ago=1)
        result = missed_recent(s)
        assert q1.id in result
        assert q2.id not in result


# ── missed_threshold ─────────────────────────────────────────────────────────

class TestMissedThreshold:
    def test_above_threshold_with_enough_attempts_included(self, s):
        t = _topic(s)
        q = _question(s, t)
        ps = _session(s)
        for _ in range(2):
            _attempt(s, ps, q, correct=False)
        _attempt(s, ps, q, correct=True)
        # miss rate = 2/3 ≈ 0.67 > 0.3, total = 3 >= 3
        assert q.id in missed_threshold(s, threshold=0.3, min_attempts=3)

    def test_below_threshold_excluded(self, s):
        t = _topic(s)
        q = _question(s, t)
        ps = _session(s)
        _attempt(s, ps, q, correct=False)
        for _ in range(9):
            _attempt(s, ps, q, correct=True)
        # miss rate = 0.1 < 0.3
        assert q.id not in missed_threshold(s, threshold=0.3, min_attempts=3)

    def test_above_threshold_but_too_few_attempts_excluded(self, s):
        t = _topic(s)
        q = _question(s, t)
        ps = _session(s)
        _attempt(s, ps, q, correct=False)
        _attempt(s, ps, q, correct=False)
        # miss rate = 1.0 > 0.3, BUT total = 2 < min_attempts=3
        assert q.id not in missed_threshold(s, threshold=0.3, min_attempts=3)

    def test_exact_threshold_excluded(self, s):
        t = _topic(s)
        q = _question(s, t)
        ps = _session(s)
        _attempt(s, ps, q, correct=False)
        _attempt(s, ps, q, correct=True)
        _attempt(s, ps, q, correct=True)
        _attempt(s, ps, q, correct=True)
        # miss rate = 0.25 < 0.3 (not strictly greater)
        assert q.id not in missed_threshold(s, threshold=0.3, min_attempts=3)

    def test_never_attempted_excluded(self, s):
        t = _topic(s)
        q = _question(s, t)
        assert q.id not in missed_threshold(s)


# ── missed_last_n ────────────────────────────────────────────────────────────

class TestMissedLastN:
    def test_wrong_in_last_n_included(self, s):
        t = _topic(s)
        q = _question(s, t)
        ps = _session(s)
        for i in range(10, 0, -1):
            _attempt(s, ps, q, correct=True, minutes_ago=i)
        _attempt(s, ps, q, correct=False, minutes_ago=0)  # most recent
        assert q.id in missed_last_n(s, n=3)

    def test_all_correct_in_last_n_excluded(self, s):
        t = _topic(s)
        q = _question(s, t)
        ps = _session(s)
        _attempt(s, ps, q, correct=False, minutes_ago=10)  # old wrong, outside window
        for i in range(3, 0, -1):
            _attempt(s, ps, q, correct=True, minutes_ago=i)
        assert q.id not in missed_last_n(s, n=3)

    def test_n_equals_one_only_most_recent_checked(self, s):
        t = _topic(s)
        q = _question(s, t)
        ps = _session(s)
        _attempt(s, ps, q, correct=False, minutes_ago=5)
        _attempt(s, ps, q, correct=True,  minutes_ago=0)  # most recent correct
        assert q.id not in missed_last_n(s, n=1)

    def test_never_attempted_excluded(self, s):
        t = _topic(s)
        q = _question(s, t)
        assert q.id not in missed_last_n(s, n=5)

    def test_all_wrong_included(self, s):
        t = _topic(s)
        q = _question(s, t)
        ps = _session(s)
        for i in range(5):
            _attempt(s, ps, q, correct=False, minutes_ago=i)
        assert q.id in missed_last_n(s, n=5)

    def test_wrong_outside_window_not_counted(self, s):
        t = _topic(s)
        q = _question(s, t)
        ps = _session(s)
        _attempt(s, ps, q, correct=False, minutes_ago=20)
        _attempt(s, ps, q, correct=False, minutes_ago=15)
        # Last 2 are both correct
        _attempt(s, ps, q, correct=True, minutes_ago=2)
        _attempt(s, ps, q, correct=True, minutes_ago=1)
        assert q.id not in missed_last_n(s, n=2)
