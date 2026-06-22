"""Tests for practice/decks/tags.py."""

from __future__ import annotations

import pytest

from practice.decks.tags import get_or_create_tag, parse_tag_string, set_card_tags


# ── parse_tag_string (pure) ───────────────────────────────────────────────────

def test_parse_splits_and_trims():
    assert parse_tag_string("recursion, arrays ,  dp") == ["recursion", "arrays", "dp"]


def test_parse_drops_blanks():
    assert parse_tag_string("a,,  , b") == ["a", "b"]


def test_parse_dedupes_case_insensitively():
    assert parse_tag_string("Recursion, recursion, RECURSION") == ["Recursion"]


def test_parse_empty():
    assert parse_tag_string("") == []


# ── DB-backed helpers ─────────────────────────────────────────────────────────

@pytest.fixture(scope="module")
def app():
    from practice.app import create_app
    return create_app("sqlite:///:memory:")


@pytest.fixture
def db(app):
    from practice.db import get_session
    with get_session("sqlite:///:memory:") as s:
        yield s


def _question(db):
    from practice.models import Question, Topic
    t = Topic(name=f"TagDeck{id(object())}")
    db.add(t)
    db.flush()
    q = Question(topic_id=t.id, prompt="Q", answer="A")
    db.add(q)
    db.flush()
    return q


def test_get_or_create_reuses_existing_case_insensitive(db):
    a = get_or_create_tag(db, "Graphs")
    b = get_or_create_tag(db, "graphs")
    assert a.id == b.id


def test_set_card_tags_assigns(db):
    q = _question(db)
    set_card_tags(db, q, ["arrays", "two-pointer"])
    db.flush()
    names = {t.name for t in q.card_tags}
    assert names == {"arrays", "two-pointer"}


def test_set_card_tags_replaces(db):
    q = _question(db)
    set_card_tags(db, q, ["old"])
    db.flush()
    set_card_tags(db, q, ["new1", "new2"])
    db.flush()
    names = {t.name for t in q.card_tags}
    assert names == {"new1", "new2"}


def test_set_card_tags_empty_clears(db):
    q = _question(db)
    set_card_tags(db, q, ["x"])
    db.flush()
    set_card_tags(db, q, [])
    db.flush()
    assert q.card_tags == []
