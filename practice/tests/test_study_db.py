"""DB-backed tests for the Study dashboard: today's progress math and history logging.

Uses in-memory SQLite via create_app(), same pattern as practice/tests/test_card_selectors.py.
"""

from __future__ import annotations

import pytest

from practice.study.domain import actions
from practice.study.domain.history import month_view, sealed_minutes, seal_pct, week_cells
from practice.study.domain.progress import BEHAV_GOAL, compute_today_progress
from practice.study.models import BehavioralQuestion, StudyProject, StudyTask


@pytest.fixture(scope="module")
def app():
    from practice.app import create_app
    return create_app("sqlite:///:memory:")


@pytest.fixture
def db(app):
    from practice.db import get_session
    with get_session("sqlite:///:memory:") as s:
        yield s


TODAY = "2026-07-08"


def test_compute_today_progress_all_zero_when_nothing_done(db):
    task = StudyTask(name="unique-task-a", order=999)
    db.add(task)
    db.commit()

    progress = compute_today_progress(db, TODAY)
    assert progress.behav_goal == BEHAV_GOAL
    assert progress.tasks_done == 0
    assert progress.pct >= 0
    assert progress.all_done is False


def test_task_toggle_moves_the_progress_needle(db):
    task = StudyTask(name="unique-task-b", order=1000)
    db.add(task)
    db.commit()

    before = compute_today_progress(db, TODAY)
    actions.toggle_task(db, task.id, TODAY)
    after = compute_today_progress(db, TODAY)

    assert after.tasks_done == before.tasks_done + 1
    assert after.done_units == before.done_units + 1

    # toggling again undoes it
    actions.toggle_task(db, task.id, TODAY)
    reverted = compute_today_progress(db, TODAY)
    assert reverted.tasks_done == before.tasks_done


def test_project_toggle_is_idempotent_per_day(db):
    project = StudyProject(name="unique-project-a", order=1000)
    db.add(project)
    db.commit()

    actions.toggle_project(db, project.id, TODAY)
    once = compute_today_progress(db, TODAY)
    actions.toggle_project(db, project.id, TODAY)
    twice = compute_today_progress(db, TODAY)

    assert once.projects_done == twice.projects_done + 1


def test_behavioral_answer_and_reanswer_move_the_needle(db):
    q = BehavioralQuestion(question="unique behavioral Q", category="Teamwork", order=1000)
    db.add(q)
    db.commit()

    before = compute_today_progress(db, TODAY)
    actions.answer_question(db, q.id, TODAY, "my answer text")
    after_answer = compute_today_progress(db, TODAY)
    assert after_answer.behav_done == min(before.behav_done + 1, BEHAV_GOAL)

    actions.reanswer_question(db, q.id)
    after_reanswer = compute_today_progress(db, TODAY)
    assert after_reanswer.behav_done <= after_answer.behav_done
    db.refresh(q)
    assert q.last_answered_date is None
    assert q.mine == "my answer text"  # re-answer clears the date, not the draft


def test_seal_pct_and_week_cells_reflect_persisted_history(db):
    seal_pct(db, "2020-01-06", 40)  # a Monday, arbitrary past date isolated from other tests
    seal_pct(db, "2020-01-07", 80)  # a Tuesday — the "today" used below
    assert sealed_minutes(db, "2020-01-06") == 0.0

    cells = week_cells(db, "2020-01-07", today_pct=80, today_minutes=12.5)
    # The real Mon..Sun week containing 2020-01-07 (a Tuesday) — 7 real days,
    # today's cell highlighted in place, not appended as an extra 8th slot.
    assert len(cells) == 7
    assert [c["label"] for c in cells] == ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]
    assert cells[0]["label"] == "Mon"
    assert cells[0]["big"] == "40"
    # Tuesday (index 1) is "today" — highlighted, using the live pct/minutes.
    assert cells[1]["label"] == "Tue"
    assert cells[1]["big"] == "80"
    assert cells[1]["cell_bg"] == "var(--coral-tint)"
    assert cells[1]["time_label"] == "12m"
    # Every other cell stays unhighlighted.
    assert all(c["cell_bg"] == "transparent" for i, c in enumerate(cells) if i != 1)


def test_month_view_marks_future_days_as_upcoming(db):
    result = month_view(db, "2020-02-10")
    upcoming = [c for c in result["cells"] if c.kind == "upcoming"]
    assert len(upcoming) > 0
    assert all(c.title == "Upcoming" for c in upcoming)
    assert len(result["stats"]) == 4
