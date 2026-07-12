"""Setup-page CRUD: add/remove books, tasks, projects, behavioral questions & answers."""

from __future__ import annotations

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from practice.study.domain.behavioral import CATEGORIES
from practice.study.models import (
    BehavioralAnswer,
    BehavioralQuestion,
    StudyBook,
    StudyProject,
    StudyTask,
)
from practice.tracker.domain.result import Result, err, ok


def _next_order(s: Session, model: type) -> int:
    max_order = s.execute(select(func.max(model.order))).scalar_one()
    return (max_order or 0) + 1


# ── Books ────────────────────────────────────────────────────────────────────


def add_book(s: Session, title: str, author: str, total_pages: str) -> Result:
    title = title.strip()
    if not title:
        return err("Book title is required.")
    try:
        total = int(total_pages)
    except (TypeError, ValueError):
        return err("Total pages must be a number.")
    if total <= 0:
        return err("Total pages must be greater than zero.")
    book = StudyBook(
        title=title, author=author.strip(), total_pages=total, current_page=0,
        order=_next_order(s, StudyBook),
    )
    s.add(book)
    s.commit()
    return ok(book)


def remove_book(s: Session, book_id: int) -> Result:
    book = s.get(StudyBook, book_id)
    if book is None:
        return err("Book not found.")
    s.delete(book)
    s.commit()
    return ok()


# ── Tasks ────────────────────────────────────────────────────────────────────


def add_task(s: Session, name: str) -> Result:
    name = name.strip()
    if not name:
        return err("Task name is required.")
    task = StudyTask(name=name, order=_next_order(s, StudyTask))
    s.add(task)
    s.commit()
    return ok(task)


def remove_task(s: Session, task_id: int) -> Result:
    task = s.get(StudyTask, task_id)
    if task is None:
        return err("Task not found.")
    s.delete(task)
    s.commit()
    return ok()


# ── Projects ─────────────────────────────────────────────────────────────────


def add_project(s: Session, name: str) -> Result:
    name = name.strip()
    if not name:
        return err("Project name is required.")
    project = StudyProject(name=name, order=_next_order(s, StudyProject))
    s.add(project)
    s.commit()
    return ok(project)


def remove_project(s: Session, project_id: int) -> Result:
    project = s.get(StudyProject, project_id)
    if project is None:
        return err("Project not found.")
    s.delete(project)
    s.commit()
    return ok()


# ── Behavioral questions & answers ──────────────────────────────────────────


def add_question(s: Session, question: str, category: str, first_answer: str = "") -> Result:
    question = question.strip()
    if not question:
        return err("Question text is required.")
    if category not in CATEGORIES:
        return err("Unknown category.")
    q = BehavioralQuestion(
        question=question, category=category, order=_next_order(s, BehavioralQuestion)
    )
    s.add(q)
    s.flush()
    first_answer = first_answer.strip()
    if first_answer:
        s.add(BehavioralAnswer(question_id=q.id, text=first_answer, order=0))
    s.commit()
    return ok(q)


def remove_question(s: Session, question_id: int) -> Result:
    q = s.get(BehavioralQuestion, question_id)
    if q is None:
        return err("Question not found.")
    s.delete(q)
    s.commit()
    return ok()


def add_answer(s: Session, question_id: int, text: str, note: str = "") -> Result:
    text = text.strip()
    if not text:
        return err("Answer text is required.")
    q = s.get(BehavioralQuestion, question_id)
    if q is None:
        return err("Question not found.")
    answer = BehavioralAnswer(
        question_id=question_id, text=text, note=note.strip(),
        order=_next_order(s, BehavioralAnswer),
    )
    s.add(answer)
    s.commit()
    return ok(answer)


def remove_answer(s: Session, answer_id: int) -> Result:
    answer = s.get(BehavioralAnswer, answer_id)
    if answer is None:
        return err("Answer not found.")
    s.delete(answer)
    s.commit()
    return ok()
