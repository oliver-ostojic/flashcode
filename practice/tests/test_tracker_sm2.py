"""Phase 2 test suite: SM-2 engine, dates, queue selectors, scheduler integration.

Pure-function tests need no fixtures.
Integration tests use an in-memory SQLite DB via create_app().
Grade computation is covered in test_grading.py; this file tests SM-2 math
and the end-to-end scheduler pipeline.
"""

from __future__ import annotations

import pytest

from practice.tracker.domain.dates import add_days, diff_days, is_on_or_before
from practice.tracker.domain.grading import GRADE_TO_QUALITY
from practice.tracker.domain.sm2 import sm2

# ── Fixtures ──────────────────────────────────────────────────────────────────

FRESH_SCHEDULE = {"n": 0, "ease": 2.5, "interval": 0, "next_review": None, "status": "new"}
MASTERY_DAYS = 180

# Attempt dict that produces "Good" via compute_grade:
#   hint=none (0), time=20/25=0.8 → +1, edges=all → +2, runtime+space → +2 = 5 → Good
_GOOD_ATTEMPT = {
    "hint_used": "none",
    "edge_cases_met": "all",
    "runtime_ideal": True,
    "space_ideal": True,
}

# Attempt dict that produces "Easy" via compute_grade:
#   hint=none (0), time=10/25=0.4 → +2, edges=all → +2, runtime+space → +2 = 6 → Easy
_EASY_ATTEMPT = {
    "hint_used": "none",
    "edge_cases_met": "all",
    "runtime_ideal": True,
    "space_ideal": True,
}

# Attempt dict that produces "Hard" via compute_grade:
#   hint=none (0), time=35/25=1.4 → +0, edges=most → +1, runtime → +1, no space → 0 = 2 → Hard
_HARD_ATTEMPT = {
    "hint_used": "none",
    "edge_cases_met": "most",
    "runtime_ideal": True,
    "space_ideal": False,
}


def _grade(schedule, grade_str, on_date="2026-01-01"):
    q = GRADE_TO_QUALITY[grade_str]
    return sm2(schedule, q, on_date, MASTERY_DAYS)


@pytest.fixture(scope="module")
def seeded_app():
    """In-memory Flask app with tables created and defaults seeded."""
    from practice.app import create_app
    return create_app("sqlite:///:memory:")


@pytest.fixture
def db(seeded_app):
    """Fresh session for each integration test."""
    from practice.db import get_session
    with get_session("sqlite:///:memory:") as s:
        yield s


# ── Date helpers ──────────────────────────────────────────────────────────────

def test_add_days_within_month():
    assert add_days("2026-01-10", 5) == "2026-01-15"


def test_add_days_crosses_month():
    assert add_days("2026-01-28", 7) == "2026-02-04"


def test_add_days_crosses_year():
    assert add_days("2026-12-30", 5) == "2027-01-04"


def test_is_on_or_before_equal():
    assert is_on_or_before("2026-06-01", "2026-06-01") is True


def test_is_on_or_before_before():
    assert is_on_or_before("2026-05-31", "2026-06-01") is True


def test_is_on_or_before_after():
    assert is_on_or_before("2026-06-02", "2026-06-01") is False


def test_diff_days():
    assert diff_days("2026-06-01", "2026-06-06") == 5


def test_diff_days_negative():
    assert diff_days("2026-06-06", "2026-06-01") == -5


# ── SM-2 math ─────────────────────────────────────────────────────────────────

def test_sm2_good_six_times_produces_correct_intervals():
    """The canonical worked example from the spec."""
    s = FRESH_SCHEDULE.copy()
    expected_intervals = [1, 6, 15, 38, 95, 238]
    for i, expected in enumerate(expected_intervals):
        s = _grade(s, "Good")
        assert s["interval"] == expected, f"rep {i+1}: expected {expected}, got {s['interval']}"


def test_sm2_mastered_after_six_good():
    s = FRESH_SCHEDULE.copy()
    for _ in range(6):
        s = _grade(s, "Good")
    assert s["status"] == "mastered"


def test_sm2_status_learning_after_first_good():
    s = _grade(FRESH_SCHEDULE, "Good")
    assert s["status"] == "learning"
    assert s["n"] == 1


def test_sm2_status_review_after_second_good():
    s = _grade(FRESH_SCHEDULE, "Good")
    s = _grade(s, "Good")
    assert s["status"] == "review"
    assert s["n"] == 2


def test_sm2_next_review_is_attempt_date_plus_interval():
    s = _grade(FRESH_SCHEDULE, "Good", on_date="2026-06-06")
    assert s["next_review"] == "2026-06-07"  # interval=1 → +1 day


def test_sm2_failed_resets_n_and_interval():
    s = FRESH_SCHEDULE.copy()
    for _ in range(3):
        s = _grade(s, "Good")
    assert s["n"] == 3

    s = _grade(s, "Failed")
    assert s["n"] == 0
    assert s["interval"] == 1
    assert s["status"] == "learning"


def test_sm2_failed_drops_ease():
    s = FRESH_SCHEDULE.copy()
    ease_before = s["ease"]
    s = _grade(s, "Failed")
    # Failed (q=2): delta = 0.1 - (5-2)*(0.08 + (5-2)*0.02) = 0.1 - 3*(0.08+0.06) = 0.1 - 0.42 = -0.32
    assert abs(s["ease"] - (ease_before - 0.32)) < 0.0001


def test_sm2_hard_advances_but_drops_ease():
    s = FRESH_SCHEDULE.copy()
    ease_before = s["ease"]
    s = _grade(s, "Hard")
    # Hard (q=3): delta = 0.1 - (5-3)*(0.08 + (5-3)*0.02) = 0.1 - 2*(0.08+0.04) = 0.1 - 0.24 = -0.14
    assert s["n"] == 1
    assert s["interval"] == 1
    assert abs(s["ease"] - (ease_before - 0.14)) < 0.0001


def test_sm2_hard_is_not_a_reset():
    """Hard advances the schedule; only Failed resets n to 0."""
    s = FRESH_SCHEDULE.copy()
    for _ in range(3):
        s = _grade(s, "Good")
    s = _grade(s, "Hard")
    assert s["n"] == 4


def test_sm2_easy_raises_ease():
    s = FRESH_SCHEDULE.copy()
    ease_before = s["ease"]
    s = _grade(s, "Easy")
    # Easy (q=5): delta = 0.1 - (5-5)*(0.08 + 0) = 0.1
    assert abs(s["ease"] - (ease_before + 0.10)) < 0.0001


def test_sm2_ease_never_drops_below_1_3():
    s = FRESH_SCHEDULE.copy()
    for _ in range(20):
        s = _grade(s, "Failed")
    assert s["ease"] >= 1.3


def test_sm2_mastery_threshold_respected():
    s = {"n": 10, "ease": 2.5, "interval": 73, "next_review": "2026-01-01", "status": "review"}
    # round(73 * 2.5) = round(182.5) = 182 > 180
    s = _grade(s, "Good")
    assert s["interval"] > MASTERY_DAYS
    assert s["status"] == "mastered"


# ── Scheduler integration ─────────────────────────────────────────────────────

def test_scheduler_first_solve_sets_interval_1(db):
    from sqlalchemy import select
    from practice.tracker.domain import scheduler
    from practice.tracker.domain.problems import create_problem
    from practice.tracker.models import TopicTag

    tag = db.execute(select(TopicTag)).scalar()
    result = create_problem(
        db,
        {"title": "Two Sum", "official_difficulty": "Easy", "topic_tag_ids": [tag.id]},
        # Easy problem, 20min: 20/10=2.0 → slow (+0), all edges (+2), both ideal (+2) = 4 → Good
        {"date": "2026-06-06", "time_taken_minutes": 20, **_GOOD_ATTEMPT},
        scheduler.run,
    )
    assert result.ok
    p = result.value
    assert p.schedule_interval == 1
    assert p.schedule_status == "learning"
    assert p.schedule_next_review == "2026-06-07"


def test_scheduler_computes_grade_from_inputs(db):
    from sqlalchemy import select
    from practice.tracker.domain import scheduler
    from practice.tracker.domain.problems import create_problem
    from practice.tracker.models import Attempt, Problem

    r = create_problem(
        db,
        {"title": "Grade Computed", "official_difficulty": "Easy", "topic_tag_ids": []},
        # 4 min / 10 min Easy baseline = 0.4 ≤ 0.5 → +2, all edges +2, both ideal +2 = 6 → Easy
        {"date": "2026-06-06", "time_taken_minutes": 4, **_EASY_ATTEMPT},
        scheduler.run,
    )
    assert r.ok
    attempt = db.execute(
        select(Attempt).where(Attempt.problem_id == r.value.id)
    ).scalar_one()
    assert attempt.grade == "Easy"


def test_scheduler_review_advances_schedule(db):
    from sqlalchemy import select
    from practice.tracker.domain import scheduler
    from practice.tracker.domain.attempts import log_attempt
    from practice.tracker.domain.problems import create_problem
    from practice.tracker.models import Problem, TopicTag

    tag = db.execute(select(TopicTag)).scalar()
    r = create_problem(
        db,
        {"title": "Climbing Stairs", "official_difficulty": "Easy", "topic_tag_ids": [tag.id]},
        {"date": "2026-06-01", "time_taken_minutes": 10, **_GOOD_ATTEMPT},
        scheduler.run,
    )
    prob_id = r.value.id
    assert r.value.schedule_n == 1

    r2 = log_attempt(
        db, prob_id,
        {"date": "2026-06-02", "time_taken_minutes": 8, **_GOOD_ATTEMPT},
        scheduler.run,
    )
    assert r2.ok
    p = db.get(Problem, prob_id)
    assert p.schedule_n == 2
    assert p.schedule_interval == 6
    assert p.schedule_status == "review"


def test_one_per_day_still_enforced(db):
    from sqlalchemy import select
    from practice.tracker.domain import scheduler
    from practice.tracker.domain.attempts import log_attempt
    from practice.tracker.domain.problems import create_problem
    from practice.tracker.models import TopicTag

    tag = db.execute(select(TopicTag)).scalar()
    r = create_problem(
        db,
        {"title": "Max Profit", "official_difficulty": "Medium", "topic_tag_ids": []},
        {"date": "2026-06-05", "time_taken_minutes": 35, **_HARD_ATTEMPT},
        scheduler.run,
    )
    r2 = log_attempt(
        db, r.value.id,
        {"date": "2026-06-05", "time_taken_minutes": 15, **_GOOD_ATTEMPT},
        scheduler.run,
    )
    assert not r2.ok
    assert "already exists" in r2.errors[0]


# ── Queue selectors ───────────────────────────────────────────────────────────

def test_due_queue_includes_past_due(db):
    from sqlalchemy import select
    from practice.tracker.domain import scheduler
    from practice.tracker.domain.problems import create_problem
    from practice.tracker.domain.selectors import due_queue

    create_problem(
        db,
        {"title": "Merge Intervals", "official_difficulty": "Medium", "topic_tag_ids": []},
        {"date": "2026-05-01", "time_taken_minutes": 20, **_GOOD_ATTEMPT},
        scheduler.run,
    )

    queue = due_queue(db, "2026-06-06")
    titles = [p.title for p in queue]
    assert "Merge Intervals" in titles


def test_due_queue_excludes_future(db):
    from sqlalchemy import select
    from practice.tracker.domain import scheduler
    from practice.tracker.domain.problems import create_problem

    from practice.tracker.domain.selectors import due_queue

    tag = db.execute(select(db.__class__)).scalar() if False else None
    create_problem(
        db,
        {"title": "Future Problem", "official_difficulty": "Easy", "topic_tag_ids": []},
        {"date": "2026-06-06", "time_taken_minutes": 5, **_GOOD_ATTEMPT},
        scheduler.run,
    )

    queue = due_queue(db, "2026-06-06")
    titles = [p.title for p in queue]
    assert "Future Problem" not in titles


def test_due_queue_excludes_mastered(db):
    from practice.tracker.domain.selectors import due_queue, is_due
    from practice.tracker.models import Problem

    p = Problem(
        title="Ancient Mastered",
        official_difficulty="Easy",
        schedule_n=10,
        schedule_ease=2.5,
        schedule_interval=200,
        schedule_next_review="2026-01-01",
        schedule_status="mastered",
    )
    db.add(p)
    db.commit()

    assert is_due(p, "2026-06-06") is False
    queue = due_queue(db, "2026-06-06")
    titles = [pr.title for pr in queue]
    assert "Ancient Mastered" not in titles


# ── Manual override ───────────────────────────────────────────────────────────

def test_set_next_review_changes_only_next_review(db):
    from practice.tracker.domain import scheduler
    from practice.tracker.domain.problems import create_problem, set_next_review
    from practice.tracker.models import Problem

    r = create_problem(
        db,
        {"title": "Override Test", "official_difficulty": "Hard", "topic_tag_ids": []},
        {"date": "2026-06-01", "time_taken_minutes": 35, **_HARD_ATTEMPT},
        scheduler.run,
    )
    p_id = r.value.id
    p = db.get(Problem, p_id)
    n_before = p.schedule_n
    ease_before = p.schedule_ease
    interval_before = p.schedule_interval

    set_next_review(db, p_id, "2026-08-01")
    db.expire(p)
    p = db.get(Problem, p_id)

    assert p.schedule_next_review == "2026-08-01"
    assert p.schedule_overridden is True
    assert p.schedule_n == n_before
    assert abs(p.schedule_ease - ease_before) < 0.0001
    assert p.schedule_interval == interval_before


def test_set_next_review_cleared_by_next_attempt(db):
    from practice.tracker.domain import scheduler
    from practice.tracker.domain.attempts import log_attempt
    from practice.tracker.domain.problems import create_problem, set_next_review
    from practice.tracker.models import Problem

    r = create_problem(
        db,
        {"title": "Override Cleared", "official_difficulty": "Easy", "topic_tag_ids": []},
        {"date": "2026-06-01", "time_taken_minutes": 8, **_GOOD_ATTEMPT},
        scheduler.run,
    )
    p_id = r.value.id
    set_next_review(db, p_id, "2026-12-01")

    log_attempt(
        db, p_id,
        {"date": "2026-06-02", "time_taken_minutes": 8, **_GOOD_ATTEMPT},
        scheduler.run,
    )
    p = db.get(Problem, p_id)
    assert p.schedule_overridden is False
    assert p.schedule_next_review != "2026-12-01"


# ── No-attempt creation (new queue) ──────────────────────────────────────────

def test_create_problem_without_attempt_is_new(db):
    from practice.tracker.domain.problems import create_problem
    from practice.tracker.domain.selectors import attempt_count

    r = create_problem(db, {"title": "Backlog Problem", "official_difficulty": "Medium"})
    assert r.ok
    p = r.value
    assert p.schedule_status == "new"
    assert p.schedule_next_review is None
    assert attempt_count(db, p.id) == 0


def test_create_problem_without_attempt_not_in_due_queue(db):
    from practice.tracker.domain.problems import create_problem
    from practice.tracker.domain.selectors import due_queue

    r = create_problem(db, {"title": "No Attempt Due Test", "official_difficulty": "Easy"})
    queue = due_queue(db, "2026-06-06")
    titles = [p.title for p in queue]
    assert "No Attempt Due Test" not in titles


def test_new_problems_returns_never_solved(db):
    from practice.tracker.domain.problems import create_problem
    from practice.tracker.domain.selectors import new_problems

    r = create_problem(db, {"title": "New Problem Alpha", "official_difficulty": "Easy"})
    assert r.ok
    queue = new_problems(db)
    titles = [p.title for p in queue]
    assert "New Problem Alpha" in titles


def test_new_problems_excludes_attempted(db):
    from practice.tracker.domain import scheduler
    from practice.tracker.domain.problems import create_problem
    from practice.tracker.domain.selectors import new_problems

    r = create_problem(
        db,
        {"title": "Already Solved", "official_difficulty": "Easy"},
        {"date": "2026-06-01", "time_taken_minutes": 5, **_GOOD_ATTEMPT},
        scheduler.run,
    )
    queue = new_problems(db)
    titles = [p.title for p in queue]
    assert "Already Solved" not in titles


def test_new_problems_ordered_easy_medium_hard(db):
    from practice.tracker.domain.problems import create_problem
    from practice.tracker.domain.selectors import new_problems

    for title, diff in [
        ("Hard One", "Hard"),
        ("Easy One", "Easy"),
        ("Medium One", "Medium"),
    ]:
        create_problem(db, {"title": title, "official_difficulty": diff})

    queue = new_problems(db)
    relevant = [p for p in queue if p.title in {"Hard One", "Easy One", "Medium One"}]
    order = [p.official_difficulty for p in relevant]
    assert order == ["Easy", "Medium", "Hard"]


def test_new_problems_limit(db):
    from practice.tracker.domain.problems import create_problem
    from practice.tracker.domain.selectors import new_problems

    for i in range(3):
        create_problem(db, {"title": f"Limit Test {i}", "official_difficulty": "Medium"})

    limited = new_problems(db, limit=1)
    assert len(limited) <= 1


def test_first_attempt_moves_problem_out_of_new(db):
    from practice.tracker.domain import scheduler
    from practice.tracker.domain.attempts import log_attempt
    from practice.tracker.domain.problems import create_problem
    from practice.tracker.domain.selectors import new_problems
    from practice.tracker.models import Problem

    r = create_problem(db, {"title": "Transitions Out", "official_difficulty": "Hard"})
    p_id = r.value.id
    assert any(p.id == p_id for p in new_problems(db))

    log_attempt(
        db, p_id,
        {"date": "2026-06-06", "time_taken_minutes": 35, **_HARD_ATTEMPT},
        scheduler.run,
    )

    remaining = new_problems(db)
    assert not any(p.id == p_id for p in remaining)

    p = db.get(Problem, p_id)
    assert p.schedule_status == "learning"
