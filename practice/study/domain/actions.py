"""State-mutating actions for the Today board: checkins, paging, the clock, and answers.

Each function takes an open Session, mutates, and commits — same convention as
practice/tracker/domain/attempts.py.
"""

from __future__ import annotations

from datetime import datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from practice.study.domain import clock as clock_domain
from practice.study.domain import history
from practice.study.models import (
    BehavioralQuestion,
    StudyBook,
    StudyClock,
    StudyProject,
    StudyProjectCheckin,
    StudyTask,
    StudyTaskCheckin,
)
from practice.tracker.domain.result import Result, err, ok


def get_clock(s: Session) -> StudyClock:
    clock = s.get(StudyClock, 1)
    if clock is None:
        clock = StudyClock(id=1, running=False, start_at=None)
        s.add(clock)
        s.commit()
    return clock


def toggle_task(s: Session, task_id: int, today: str) -> Result:
    task = s.get(StudyTask, task_id)
    if task is None:
        return err("Task not found.")
    existing = s.execute(
        select(StudyTaskCheckin).where(
            StudyTaskCheckin.task_id == task_id, StudyTaskCheckin.date == today
        )
    ).scalar_one_or_none()
    if existing is None:
        s.add(StudyTaskCheckin(task_id=task_id, date=today))
    else:
        s.delete(existing)
    s.commit()
    return ok()


def toggle_project(s: Session, project_id: int, today: str) -> Result:
    project = s.get(StudyProject, project_id)
    if project is None:
        return err("Project not found.")
    existing = s.execute(
        select(StudyProjectCheckin).where(
            StudyProjectCheckin.project_id == project_id, StudyProjectCheckin.date == today
        )
    ).scalar_one_or_none()
    if existing is None:
        s.add(StudyProjectCheckin(project_id=project_id, date=today))
    else:
        s.delete(existing)
    s.commit()
    return ok()


def set_book_page(s: Session, book_id: int, page: int) -> Result:
    book = s.get(StudyBook, book_id)
    if book is None:
        return err("Book not found.")
    book.current_page = max(0, min(book.total_pages, page))
    s.commit()
    return ok(book)


def punch_clock(s: Session, today: str) -> Result:
    """Toggle punch in/out; punching out folds the elapsed session into today's log."""
    clock = get_clock(s)
    if clock.running:
        elapsed_seconds = clock_domain.live_elapsed_seconds(clock.start_at, datetime.utcnow())
        history.add_minutes(s, today, elapsed_seconds / 60)
        clock.running = False
        clock.start_at = None
    else:
        clock.running = True
        clock.start_at = datetime.utcnow()
    s.commit()
    return ok(clock)


def adjust_clock(s: Session, today: str, delta_minutes: float) -> Result:
    history.add_minutes(s, today, delta_minutes)
    return ok()


def answer_question(s: Session, question_id: int, today: str, text: str) -> Result:
    text = text.strip()
    if not text:
        return err("An answer is required.")
    question = s.get(BehavioralQuestion, question_id)
    if question is None:
        return err("Question not found.")
    question.mine = text
    question.last_answered_date = today
    s.commit()
    return ok(question)


def reanswer_question(s: Session, question_id: int) -> Result:
    """Return the question to the write state, pre-filled with the previous answer as a draft.

    Only clears `last_answered_date` — `mine` stays as the starting draft text to edit,
    matching the design's onReanswer (Today.dc.html:988), which never blanks `mine`.
    """
    question = s.get(BehavioralQuestion, question_id)
    if question is None:
        return err("Question not found.")
    question.last_answered_date = None
    s.commit()
    return ok(question)
