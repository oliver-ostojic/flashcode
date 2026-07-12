"""Routes for the Study dashboard: the Today board and the Setup admin page."""

from __future__ import annotations

from datetime import date as date_type
from datetime import datetime, timezone

from flask import Blueprint, render_template, request
from sqlalchemy import select

from practice.db import get_session as db_session
from practice.study.domain import actions
from practice.study.domain import behavioral as behavioral_domain
from practice.study.domain import clock as clock_domain
from practice.study.domain import history as history_domain
from practice.study.domain import leetcode as leetcode_domain
from practice.study.domain import progress as progress_domain
from practice.study.domain import rings as rings_domain
from practice.study.domain import setup as setup_domain
from practice.study.domain.behavioral import CATEGORIES
from practice.study.models import (
    BehavioralAnswer,
    BehavioralQuestion,
    StudyBook,
    StudyProject,
    StudyProjectCheckin,
    StudyTask,
    StudyTaskCheckin,
)

bp = Blueprint("study", __name__, url_prefix="/study")


# ── Shared view-model builders ──────────────────────────────────────────────


def _today() -> str:
    return str(date_type.today())


def _nav_counts(progress, books_count: int, projects_done: int, projects_total: int, behav) -> dict:
    leet_remaining = progress.leet_total - progress.leet_done
    return {
        "leet": "✓" if progress.leet_total > 0 and leet_remaining == 0 else str(leet_remaining),
        "behav": "✓" if behav.remaining_goal == 0 else str(behav.remaining_goal),
        "reading": str(books_count),
        "projects": f"{projects_done}/{projects_total}",
    }


def _tasks_view(s, today: str) -> list[dict]:
    tasks = s.execute(select(StudyTask).order_by(StudyTask.order)).scalars().all()
    done_ids = set(
        s.execute(
            select(StudyTaskCheckin.task_id).where(StudyTaskCheckin.date == today)
        ).scalars().all()
    )
    return [{"id": t.id, "name": t.name, "done": t.id in done_ids} for t in tasks]


def _projects_view(s, today: str) -> list[dict]:
    projects = s.execute(select(StudyProject).order_by(StudyProject.order)).scalars().all()
    done_ids = set(
        s.execute(
            select(StudyProjectCheckin.project_id).where(StudyProjectCheckin.date == today)
        ).scalars().all()
    )
    return [{"id": p.id, "name": p.name, "done": p.id in done_ids} for p in projects]


def _books_view(s) -> list[dict]:
    books = s.execute(select(StudyBook).order_by(StudyBook.order)).scalars().all()
    out = []
    for b in books:
        pct = round(b.current_page / b.total_pages * 100) if b.total_pages else 0
        out.append({
            "id": b.id, "title": b.title, "author": b.author,
            "total_pages": b.total_pages, "current_page": b.current_page, "pct": pct,
        })
    return out


def _behavioral_view(s, today: str):
    questions = s.execute(select(BehavioralQuestion).order_by(BehavioralQuestion.order)).scalars().all()
    board = behavioral_domain.build_board(questions, today, progress_domain.BEHAV_GOAL)

    def _card(q: BehavioralQuestion) -> dict:
        return {
            "id": q.id, "question": q.question, "category": q.category,
            "tone": behavioral_domain.tone_for(q.category),
            "answered_today": behavioral_domain.is_answered_today(q, today),
            "ago": behavioral_domain.ago_label(q.last_answered_date, today),
        }

    return {
        "active": [_card(q) for q in board.active],
        "in_queue": [_card(q) for q in board.in_queue],
        "queue_total": board.queue_total,
        "solved_today": [_card(q) for q in board.solved_today],
        "solved_today_count": board.solved_today_count,
        "goal": board.goal,
        "remaining_goal": board.remaining_goal,
    }, board


def _clock_view(s, today: str) -> dict:
    clock = actions.get_clock(s)
    sealed = history_domain.sealed_minutes(s, today)
    now = datetime.utcnow()
    seconds = clock_domain.today_seconds(sealed, clock.running, clock.start_at, now)
    minutes = seconds / 60
    pct = clock_domain.goal_pct(minutes)
    return {
        "running": clock.running,
        # clock.start_at is a naive datetime holding UTC field values (from
        # datetime.utcnow()) — attach tzinfo=utc explicitly before calling
        # .timestamp(), otherwise Python treats naive datetimes as *local*
        # time and produces an epoch ms offset by the server's UTC offset,
        # which made the client-side ticker stall (elapsed came out negative).
        "start_at_ms": (
            int(clock.start_at.replace(tzinfo=timezone.utc).timestamp() * 1000)
            if clock.start_at else None
        ),
        "base_seconds": sealed * 60,
        "seconds": seconds,
        "minutes": minutes,
        "display": clock_domain.fmt_clock(seconds),
        "today_label": f"Today: {clock_domain.fmt_duration(minutes)}",
        "subtitle": "Punched in — tracking job prep" if clock.running else "Not clocked in",
        "goal_pct": pct,
        "dash": rings_domain.ring_dash(pct),
        "punch_label": "Punch out" if clock.running else "Punch in ▶",
    }


def _build_today_context() -> dict:
    today = _today()
    with db_session() as s:
        progress = progress_domain.compute_today_progress(s, today)
        history_domain.seal_pct(s, today, progress.pct)

        leet = leetcode_domain.leet_rows(s, today)
        tasks = _tasks_view(s, today)
        projects = _projects_view(s, today)
        books = _books_view(s)
        behavioral, board = _behavioral_view(s, today)
        clock = _clock_view(s, today)

        today_minutes = clock["minutes"]
        week = history_domain.week_cells(s, today, progress.pct, today_minutes)
        week_time_chart = history_domain.week_time_chart(week)
        month = history_domain.month_view(s, today)
        year = history_domain.year_view(s, today, month["month_avg"], month["month_minutes_total"])

        nav = _nav_counts(progress, len(books), progress.projects_done, progress.projects_total, board)

    today_dt = date_type.today()
    return {
        "today": today,
        "today_label": today_dt.strftime("%A, %B %-d"),
        "progress": progress,
        "leet": leet,
        "tasks": tasks,
        "projects": projects,
        "books": books,
        "behavioral": behavioral,
        "clock": clock,
        "week": week,
        "week_time_chart": week_time_chart,
        "month": month,
        "year": year,
        "nav": nav,
    }


def _summary_context(s, today: str) -> dict:
    """The subset of the board that any pct-affecting mutation needs to re-render."""
    progress = progress_domain.compute_today_progress(s, today)
    history_domain.seal_pct(s, today, progress.pct)
    behavioral, board = _behavioral_view(s, today)
    books_count = s.execute(select(StudyBook)).scalars().all()
    nav = _nav_counts(progress, len(books_count), progress.projects_done, progress.projects_total, board)
    return {"progress": progress, "nav": nav}


# ── Today board ──────────────────────────────────────────────────────────────


@bp.route("/")
def index():
    return render_template("study/index.html", **_build_today_context())


@bp.route("/tasks/<int:task_id>/toggle", methods=["POST"])
def toggle_task(task_id: int):
    today = _today()
    with db_session() as s:
        actions.toggle_task(s, task_id, today)
        tasks = _tasks_view(s, today)
        summary = _summary_context(s, today)
    return render_template(
        "study/partials/_tasks_card.html", tasks=tasks, progress=summary["progress"]
    ) + render_template("study/partials/_summary_oob.html", **summary)


@bp.route("/projects/<int:project_id>/toggle", methods=["POST"])
def toggle_project(project_id: int):
    today = _today()
    with db_session() as s:
        actions.toggle_project(s, project_id, today)
        projects = _projects_view(s, today)
        summary = _summary_context(s, today)
    return render_template(
        "study/partials/_projects_card.html", projects=projects, progress=summary["progress"]
    ) + render_template("study/partials/_summary_oob.html", **summary)


@bp.route("/books/<int:book_id>/page", methods=["POST"])
def set_book_page(book_id: int):
    page = request.form.get("page", type=int, default=0)
    with db_session() as s:
        actions.set_book_page(s, book_id, page)
        books = _books_view(s)
    return render_template("study/partials/_reading_card.html", books=books)


@bp.route("/clock/punch", methods=["POST"])
def punch_clock():
    today = _today()
    with db_session() as s:
        actions.punch_clock(s, today)
        clock = _clock_view(s, today)
    return render_template("study/partials/_clock_card.html", clock=clock)


@bp.route("/clock/adjust", methods=["POST"])
def adjust_clock():
    today = _today()
    delta = request.form.get("delta", type=float, default=0.0)
    with db_session() as s:
        actions.adjust_clock(s, today, delta)
        clock = _clock_view(s, today)
    return render_template("study/partials/_clock_card.html", clock=clock)


# ── Behavioral modal ─────────────────────────────────────────────────────────


def _modal_context(s, question_id: int, today: str, draft: str | None = None) -> dict | None:
    q = s.get(BehavioralQuestion, question_id)
    if q is None:
        return None
    show_write = q.last_answered_date != today
    samples = s.execute(
        select(BehavioralAnswer)
        .where(BehavioralAnswer.question_id == question_id)
        .order_by(BehavioralAnswer.order)
    ).scalars().all()
    return {
        "id": q.id,
        "question": q.question,
        "category": q.category,
        "tone": behavioral_domain.tone_for(q.category),
        "show_write": show_write,
        "draft": draft if draft is not None else (q.mine or ""),
        "mine": q.mine or "",
        "samples": [{"note": a.note, "text": a.text} for a in samples],
    }


@bp.route("/behavioral/<int:question_id>/modal")
def behavioral_modal(question_id: int):
    today = _today()
    with db_session() as s:
        ctx = _modal_context(s, question_id, today)
    return render_template("study/partials/_behavioral_modal.html", modal=ctx)


@bp.route("/behavioral/<int:question_id>/answer", methods=["POST"])
def answer_behavioral(question_id: int):
    today = _today()
    text = request.form.get("text", "")
    with db_session() as s:
        actions.answer_question(s, question_id, today, text)
        modal = _modal_context(s, question_id, today)
        summary = _summary_context(s, today)
    return render_template(
        "study/partials/_behavioral_modal.html", modal=modal
    ) + render_template("study/partials/_summary_oob.html", **summary)


@bp.route("/behavioral/<int:question_id>/reanswer", methods=["POST"])
def reanswer_behavioral(question_id: int):
    today = _today()
    with db_session() as s:
        actions.reanswer_question(s, question_id)
        modal = _modal_context(s, question_id, today)
        summary = _summary_context(s, today)
    return render_template(
        "study/partials/_behavioral_modal.html", modal=modal
    ) + render_template("study/partials/_summary_oob.html", **summary)


# ── Setup ────────────────────────────────────────────────────────────────────


@bp.route("/setup")
def setup():
    with db_session() as s:
        books = _books_view(s)
        tasks = s.execute(select(StudyTask).order_by(StudyTask.order)).scalars().all()
        tasks = [{"id": t.id, "name": t.name} for t in tasks]
        projects = s.execute(select(StudyProject).order_by(StudyProject.order)).scalars().all()
        projects = [{"id": p.id, "name": p.name} for p in projects]
        questions = _setup_behavioral_view(s)
    return render_template(
        "study/setup.html",
        books=books, tasks=tasks, projects=projects, questions=questions, categories=CATEGORIES,
    )


def _setup_behavioral_view(s) -> list[dict]:
    questions = s.execute(select(BehavioralQuestion).order_by(BehavioralQuestion.order)).scalars().all()
    out = []
    for q in questions:
        answers = s.execute(
            select(BehavioralAnswer)
            .where(BehavioralAnswer.question_id == q.id)
            .order_by(BehavioralAnswer.order)
        ).scalars().all()
        out.append({
            "id": q.id, "question": q.question, "category": q.category,
            "tone": behavioral_domain.tone_for(q.category),
            "answers": [{"id": a.id, "note": a.note, "text": a.text} for a in answers],
        })
    return out


@bp.route("/setup/books/add", methods=["POST"])
def add_book():
    with db_session() as s:
        setup_domain.add_book(
            s, request.form.get("title", ""), request.form.get("author", ""),
            request.form.get("total_pages", ""),
        )
        books = _books_view(s)
    return render_template("study/partials/setup/_books_section.html", books=books)


@bp.route("/setup/books/<int:book_id>/remove", methods=["POST"])
def remove_book(book_id: int):
    with db_session() as s:
        setup_domain.remove_book(s, book_id)
        books = _books_view(s)
    return render_template("study/partials/setup/_books_section.html", books=books)


@bp.route("/setup/tasks/add", methods=["POST"])
def add_task():
    with db_session() as s:
        setup_domain.add_task(s, request.form.get("name", ""))
        tasks = [{"id": t.id, "name": t.name} for t in s.execute(
            select(StudyTask).order_by(StudyTask.order)
        ).scalars().all()]
    return render_template("study/partials/setup/_tasks_section.html", tasks=tasks)


@bp.route("/setup/tasks/<int:task_id>/remove", methods=["POST"])
def remove_task(task_id: int):
    with db_session() as s:
        setup_domain.remove_task(s, task_id)
        tasks = [{"id": t.id, "name": t.name} for t in s.execute(
            select(StudyTask).order_by(StudyTask.order)
        ).scalars().all()]
    return render_template("study/partials/setup/_tasks_section.html", tasks=tasks)


@bp.route("/setup/projects/add", methods=["POST"])
def add_project():
    with db_session() as s:
        setup_domain.add_project(s, request.form.get("name", ""))
        projects = [{"id": p.id, "name": p.name} for p in s.execute(
            select(StudyProject).order_by(StudyProject.order)
        ).scalars().all()]
    return render_template("study/partials/setup/_projects_section.html", projects=projects)


@bp.route("/setup/projects/<int:project_id>/remove", methods=["POST"])
def remove_project(project_id: int):
    with db_session() as s:
        setup_domain.remove_project(s, project_id)
        projects = [{"id": p.id, "name": p.name} for p in s.execute(
            select(StudyProject).order_by(StudyProject.order)
        ).scalars().all()]
    return render_template("study/partials/setup/_projects_section.html", projects=projects)


@bp.route("/setup/behavioral/add", methods=["POST"])
def add_behavioral_question():
    with db_session() as s:
        setup_domain.add_question(
            s, request.form.get("question", ""), request.form.get("category", ""),
            request.form.get("first_answer", ""),
        )
        questions = _setup_behavioral_view(s)
    return render_template(
        "study/partials/setup/_behavioral_section.html", questions=questions, categories=CATEGORIES
    )


@bp.route("/setup/behavioral/<int:question_id>/remove", methods=["POST"])
def remove_behavioral_question(question_id: int):
    with db_session() as s:
        setup_domain.remove_question(s, question_id)
        questions = _setup_behavioral_view(s)
    return render_template(
        "study/partials/setup/_behavioral_section.html", questions=questions, categories=CATEGORIES
    )


@bp.route("/setup/behavioral/<int:question_id>/answers/add", methods=["POST"])
def add_behavioral_answer(question_id: int):
    with db_session() as s:
        setup_domain.add_answer(
            s, question_id, request.form.get("text", ""), request.form.get("note", "")
        )
        questions = _setup_behavioral_view(s)
    return render_template(
        "study/partials/setup/_behavioral_section.html", questions=questions, categories=CATEGORIES
    )


@bp.route("/setup/behavioral/answers/<int:answer_id>/remove", methods=["POST"])
def remove_behavioral_answer(answer_id: int):
    with db_session() as s:
        setup_domain.remove_answer(s, answer_id)
        questions = _setup_behavioral_view(s)
    return render_template(
        "study/partials/setup/_behavioral_section.html", questions=questions, categories=CATEGORIES
    )
