"""End-to-end HTTP test of an SRS session: start-new → answer → grade + schedule.

Drives the real Flask routes via the test client to confirm the Phase B/C wiring
holds together (queue build, learn-loop submit, auto-grade, schedule init).
"""

from __future__ import annotations

import pytest


@pytest.fixture(scope="module")
def app():
    from practice.app import create_app
    return create_app("sqlite:///:memory:")


@pytest.fixture
def client(app):
    return app.test_client()


def _seed_card(answer: str = "hello") -> tuple[int, int]:
    from practice.db import get_session
    from practice.models import Question, Topic
    with get_session("sqlite:///:memory:") as s:
        topic = Topic(name="SRS Flow Deck")
        s.add(topic)
        s.flush()
        q = Question(topic_id=topic.id, prompt="say hi", answer=answer)
        q.schedule_status = "new"
        s.add(q)
        s.commit()
        return topic.id, q.id


def test_start_new_then_correct_initializes_schedule(client):
    topic_id, question_id = _seed_card("hello")

    # Start a New-cards session for the deck.
    r = client.post("/practice/start-new", data={"topic_id": topic_id})
    assert r.status_code == 302
    assert r.headers["Location"].endswith("/practice/")

    # Load the question, then submit the correct answer.
    client.get("/practice/")
    r = client.post("/practice/submit", data={
        "question_id": question_id,
        "time_seconds": "5",
        "user_answer": "hello",
    })
    assert r.status_code == 200
    assert b"Correct" in r.data

    # The card should have left "new" and received an initialized schedule + grade.
    from practice.db import get_session
    from practice.models import Question, QuestionAttempt
    from sqlalchemy import select
    with get_session("sqlite:///:memory:") as s:
        q = s.get(Question, question_id)
        assert q.schedule_status != "new"
        assert q.schedule_next_review is not None

        attempt = s.execute(
            select(QuestionAttempt).where(QuestionAttempt.question_id == question_id)
        ).scalar_one()
        assert attempt.grade == "Easy"   # correct on first try


def test_start_review_empty_redirects_home(client):
    # No due cards seeded for this fresh path → redirect back to the index.
    r = client.post("/practice/start-review")
    assert r.status_code == 302
    assert r.headers["Location"].endswith("/")
