from __future__ import annotations

import json
from datetime import datetime

from flask import Blueprint, render_template
from sqlalchemy import select
from sqlalchemy.orm import selectinload

from practice.db import get_session
from practice.models import PracticeSession, Question, QuestionAttempt, SessionTopic, Topic

bp = Blueprint("stats", __name__, url_prefix="/stats")

MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun",
          "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]


def _fmt_duration(seconds: int) -> str:
    m, s = divmod(seconds, 60)
    return f"{m:02d}:{s:02d}"


def _fmt_date(dt: datetime) -> str:
    return f"{MONTHS[dt.month - 1]} {dt.day}, {dt.strftime('%I:%M %p').lstrip('0')}"


def _fmt_date_short(dt: datetime) -> str:
    return f"{MONTHS[dt.month - 1]} {dt.day}"


def _build_row(ps: PracticeSession, attempts: list[QuestionAttempt]) -> dict:
    topic_names = sorted({st.topic.name for st in ps.topic_links if st.topic})

    if ps.practice_style == "learn":
        mode_label = "Learn"
    elif ps.practice_style == "fill" and ps.fill_pct:
        mode_label = f"Fill {ps.fill_pct}%"
    else:
        mode_label = "Review"
    if ps.mode == "missed_review":
        mode_label += " · Missed"

    total_in_queue = 0
    if ps.queue_json:
        try:
            total_in_queue = len(json.loads(ps.queue_json))
        except (ValueError, TypeError):
            pass

    answered = len(attempts)
    correct = sum(1 for a in attempts if a.was_correct_first_try)
    accuracy = round(correct / answered * 100) if answered else 0
    in_progress = ps.ended_at is None

    return {
        "id": ps.id,
        "date": _fmt_date(ps.started_at),
        "topics": topic_names,
        "mode": mode_label,
        "in_progress": in_progress,
        "answered": answered,
        "total_in_queue": total_in_queue,
        "correct": correct,
        "accuracy": accuracy,
        "duration": _fmt_duration(ps.total_seconds) if ps.total_seconds else None,
    }


def _build_topic_graphs(s, sessions: list[PracticeSession]) -> list[dict]:
    """Per-topic accuracy-over-time from completed sessions that have attempts."""
    completed = [ps for ps in sessions if ps.ended_at is not None and ps.attempts]
    if not completed:
        return []

    all_q_ids = {a.question_id for ps in completed for a in ps.attempts}

    q_to_topic: dict[int, int] = {
        row[0]: row[1]
        for row in s.execute(
            select(Question.id, Question.topic_id).where(Question.id.in_(all_q_ids))
        )
    }

    topic_ids = set(q_to_topic.values())
    topic_name_map: dict[int, str] = {
        row[0]: row[1]
        for row in s.execute(
            select(Topic.id, Topic.name).where(Topic.id.in_(topic_ids))
        )
    }

    topic_points: dict[int, list[dict]] = {}
    for ps in sorted(completed, key=lambda p: p.started_at):
        by_topic: dict[int, list[QuestionAttempt]] = {}
        for a in ps.attempts:
            tid = q_to_topic.get(a.question_id)
            if tid is not None:
                by_topic.setdefault(tid, []).append(a)

        for tid, attempts in by_topic.items():
            correct = sum(1 for a in attempts if a.was_correct_first_try)
            total = len(attempts)
            topic_points.setdefault(tid, []).append({
                "date": _fmt_date_short(ps.started_at),
                "accuracy": round(correct / total * 100),
                "correct": correct,
                "total": total,
            })

    graphs = [
        {"topic_name": topic_name_map.get(tid, f"Topic {tid}"), "points": points}
        for tid, points in topic_points.items()
        if points
    ]
    graphs.sort(key=lambda g: g["topic_name"])
    return graphs


@bp.route("/")
def stats():
    with get_session() as s:
        sessions = s.execute(
            select(PracticeSession)
            .options(
                selectinload(PracticeSession.topic_links).selectinload(SessionTopic.topic),
                selectinload(PracticeSession.attempts),
            )
            .order_by(PracticeSession.started_at.desc())
        ).scalars().all()

        rows = [_build_row(ps, ps.attempts) for ps in sessions]
        topic_graphs = _build_topic_graphs(s, list(sessions))

    in_progress = [r for r in rows if r["in_progress"]]
    completed = [r for r in rows if not r["in_progress"]]

    return render_template(
        "stats.html",
        in_progress=in_progress,
        completed=completed,
        topic_graphs=topic_graphs,
    )
