from __future__ import annotations

import json
import random
from datetime import datetime

from flask import Blueprint, jsonify
from flask import session as flask_session
from flask import redirect, render_template, request, url_for
from sqlalchemy import select
from sqlalchemy.orm import selectinload

from practice.blanker import (
    apply_blank_map,
    blank_answer,
    check_fill,
    tokens_to_html,
    tokens_to_html_feedback,
)
from practice.db import get_session as db_session
from practice.definitions import DefinitionEntry, highlight_prompt
from practice.matcher import is_correct
from practice.missed import missed_last_n, missed_recent, missed_threshold
from practice.models import Definition, LearnSessionProgress, PracticeSession, Question, QuestionAttempt, SessionTopic

bp = Blueprint("practice", __name__, url_prefix="/practice")


@bp.route("/missed-count")
def missed_count():
    mode = request.args.get("mode", "recent")
    threshold = request.args.get("threshold", 0.3, type=float)
    n = request.args.get("n", 5, type=int)

    with db_session() as s:
        if mode == "threshold":
            ids = missed_threshold(s, threshold)
        elif mode == "last_n":
            ids = missed_last_n(s, n)
        else:
            ids = missed_recent(s)

    return jsonify(count=len(ids))


@bp.route("/start", methods=["POST"])
def start():
    topic_ids = request.form.getlist("topic_ids", type=int)
    include_missed = request.form.get("include_missed") == "1"
    missed_mode = request.form.get("missed_mode", "recent")
    missed_threshold_val = request.form.get("missed_threshold", 0.3, type=float)
    missed_n_val = request.form.get("missed_n", 5, type=int)
    practice_mode = request.form.get("practice_mode", "normal")  # normal | fill
    session_mode = request.form.get("session_mode", "review")    # review | learn
    fill_pct = request.form.get("fill_pct", 50, type=int)

    if not topic_ids and not include_missed:
        return redirect(url_for("import_.index"))

    with db_session() as s:
        regular_ids: list[int] = []
        if topic_ids:
            regular_ids = [
                row[0]
                for row in s.execute(
                    select(Question.id).where(Question.topic_id.in_(topic_ids))
                )
            ]

        missed_ids: list[int] = []
        if include_missed:
            if missed_mode == "threshold":
                missed_ids = missed_threshold(s, missed_threshold_val)
            elif missed_mode == "last_n":
                missed_ids = missed_last_n(s, missed_n_val)
            else:
                missed_ids = missed_recent(s)

        all_ids = list(set(regular_ids + missed_ids))
        if not all_ids:
            return redirect(url_for("import_.index"))

        # Flash mode: no DB session, no resume prompt — just shuffle and go
        if session_mode == "flash":
            random.shuffle(all_ids)
            flask_session["practice_session_id"] = None
            flask_session["question_queue"] = all_ids
            flask_session["queue_position"] = 0
            flask_session["practice_mode"] = practice_mode
            flask_session["session_mode"] = "flash"
            flask_session["fill_pct"] = fill_pct
            return redirect(url_for("practice.question"))

        mode = "missed_review" if include_missed else "normal"

        if not include_missed:
            resumable = _find_resumable(s, set(topic_ids), mode, practice_mode)
            if resumable:
                flask_session["pending_start"] = {
                    "topic_ids": topic_ids,
                    "include_missed": include_missed,
                    "missed_mode": missed_mode,
                    "missed_threshold_val": missed_threshold_val,
                    "missed_n_val": missed_n_val,
                    "practice_mode": practice_mode,
                    "session_mode": session_mode,
                    "fill_pct": fill_pct,
                    "resumable_id": resumable.id,
                }
                queue = json.loads(resumable.queue_json)
                pos = resumable.queue_pos or 0
                topic_names = [st.topic.name for st in resumable.topic_links]
                return render_template(
                    "practice_resume.html",
                    resumable_id=resumable.id,
                    answered=pos,
                    total=len(queue),
                    topic_names=topic_names,
                    clicked_mode=session_mode,
                )

        random.shuffle(all_ids)

        practice_session = PracticeSession(
            mode=mode,
            missed_mode=missed_mode if include_missed else None,
            queue_json=json.dumps(all_ids),
            queue_pos=0,
            practice_style=practice_mode,
            fill_pct=fill_pct if practice_mode == "fill" else None,
        )
        s.add(practice_session)
        s.flush()

        all_topic_ids: set[int] = set(topic_ids)
        if missed_ids:
            for row in s.execute(
                select(Question.topic_id).where(Question.id.in_(missed_ids)).distinct()
            ):
                all_topic_ids.add(row[0])
        for tid in all_topic_ids:
            s.add(SessionTopic(session_id=practice_session.id, topic_id=tid))

        s.commit()
        session_id = practice_session.id

    flask_session["practice_session_id"] = session_id
    flask_session["question_queue"] = all_ids
    flask_session["queue_position"] = 0
    flask_session["practice_mode"] = practice_mode
    flask_session["session_mode"] = session_mode
    flask_session["fill_pct"] = fill_pct
    flask_session["learn_attempts"] = {}

    return redirect(url_for("practice.question"))


@bp.route("/")
def question():
    queue = flask_session.get("question_queue", [])
    position = flask_session.get("queue_position", 0)
    session_id = flask_session.get("practice_session_id")
    session_mode = flask_session.get("session_mode", "review")

    if not queue or position >= len(queue):
        if session_mode == "flash":
            _clear_flash_session()
            return redirect(url_for("import_.index"))
        return redirect(url_for("practice.done"))

    if not session_id and session_mode != "flash":
        return redirect(url_for("import_.index"))

    question_id = queue[position]
    practice_mode = flask_session.get("practice_mode", "normal")
    fill_pct = flask_session.get("fill_pct", 50)

    with db_session() as s:
        q = s.get(Question, question_id)
        raw_defs = s.execute(select(Definition)).scalars().all()
        def_entries = [DefinitionEntry(term=d.term, body=d.body) for d in raw_defs]

    prompt_html = highlight_prompt(q.prompt, def_entries)

    if session_mode == "flash":
        return render_template(
            "practice_flash.html",
            question=q,
            prompt_html=prompt_html,
            position=position + 1,
            total=len(queue),
        )

    fill_html = None
    blank_map = {}
    if practice_mode == "fill":
        blank_map, tokens = blank_answer(q.answer, fill_pct, seed=q.id)
        flask_session["blank_map"] = blank_map
        fill_html = tokens_to_html(tokens, blank_map)

    return render_template(
        "practice.html",
        question=q,
        prompt_html=prompt_html,
        session_id=session_id,
        position=position + 1,
        total=len(queue),
        practice_mode=practice_mode,
        fill_html=fill_html,
        blank_map=blank_map,
    )


@bp.route("/submit", methods=["POST"])
def submit():
    question_id = request.form.get("question_id", type=int)
    time_seconds = request.form.get("time_seconds", 0.0, type=float)
    is_retype = request.form.get("is_retype") == "1"
    original_time = request.form.get("original_time_seconds", time_seconds, type=float)
    practice_mode = flask_session.get("practice_mode", "normal")  # fill | normal
    session_mode = flask_session.get("session_mode", "review")    # learn | review
    session_id = flask_session.get("practice_session_id")

    with db_session() as s:
        q = s.get(Question, question_id)

        # ── Determine correctness ────────────────────────────────────────────
        if practice_mode == "fill":
            blank_map = flask_session.get("blank_map", {})
            check = check_fill(dict(request.form), blank_map)
            correct = all(check.values()) if check else True
        else:
            user_answer = request.form.get("user_answer", "")
            correct = is_correct(user_answer, q.answer)

        # ── Wrong answer ─────────────────────────────────────────────────────
        if not correct:
            if session_mode == "learn" and not is_retype:
                learn_attempts = flask_session.get("learn_attempts", {})
                qid_str = str(question_id)
                learn_attempts[qid_str] = learn_attempts.get(qid_str, 0) + 1
                flask_session["learn_attempts"] = learn_attempts

                if session_id:
                    progress = s.execute(
                        select(LearnSessionProgress)
                        .where(LearnSessionProgress.session_id == session_id)
                        .where(LearnSessionProgress.question_id == question_id)
                    ).scalar_one_or_none()
                    if progress:
                        progress.wrong_count += 1
                    else:
                        s.add(LearnSessionProgress(
                            session_id=session_id,
                            question_id=question_id,
                            wrong_count=1,
                        ))
                    s.commit()

            if practice_mode == "fill":
                tokens = apply_blank_map(q.answer, blank_map)
                return render_template(
                    "_practice_fill_wrong.html",
                    question_id=question_id,
                    feedback_html=tokens_to_html_feedback(tokens, blank_map, check),
                    retype_html=tokens_to_html(tokens, blank_map),
                    original_time_seconds=original_time if is_retype else time_seconds,
                )

            return render_template(
                "_practice_wrong.html",
                question_id=question_id,
                user_answer=user_answer,
                correct_answer=q.answer,
                original_time_seconds=original_time if is_retype else time_seconds,
            )

        # ── Correct answer ────────────────────────────────────────────────────
        if session_mode == "learn":
            return _handle_learn_correct(
                s, question_id, session_id, is_retype, time_seconds, original_time
            )

        # Review: save attempt
        flask_session.pop("blank_map", None)
        s.add(QuestionAttempt(
            session_id=session_id,
            question_id=question_id,
            was_correct_first_try=not is_retype,
            num_attempts=2 if is_retype else 1,
            time_seconds=original_time if is_retype else time_seconds,
        ))
        s.commit()
        return render_template("_practice_correct.html")


def _handle_learn_correct(s, question_id, session_id, is_retype, time_seconds, original_time):
    """Learn-mode correct answer: re-queue on retype, master on direct correct."""
    learn_attempts = flask_session.get("learn_attempts", {})
    qid_str = str(question_id)

    if is_retype:
        queue = list(flask_session.get("question_queue", []))
        position = flask_session.get("queue_position", 0)
        queue.insert(min(position + 2, len(queue)), question_id)
        flask_session["question_queue"] = queue

        ps = s.get(PracticeSession, session_id)
        if ps:
            ps.queue_json = json.dumps(queue)
            s.commit()

        return render_template("_practice_requeued.html")

    # Direct correct → mastered
    wrong_count = learn_attempts.pop(qid_str, 0)
    flask_session["learn_attempts"] = learn_attempts
    flask_session.pop("blank_map", None)

    progress = s.execute(
        select(LearnSessionProgress)
        .where(LearnSessionProgress.session_id == session_id)
        .where(LearnSessionProgress.question_id == question_id)
    ).scalar_one_or_none()
    if progress:
        s.delete(progress)

    s.add(QuestionAttempt(
        session_id=session_id,
        question_id=question_id,
        was_correct_first_try=(wrong_count == 0),
        num_attempts=wrong_count + 1,
        time_seconds=time_seconds,
    ))
    s.commit()
    return render_template("_practice_correct.html")


@bp.route("/mark-correct", methods=["POST"])
def mark_correct():
    """User override: treat the previous wrong answer as correct."""
    question_id = request.form.get("question_id", type=int)
    time_seconds = request.form.get("time_seconds", 0.0, type=float)
    session_id = flask_session.get("practice_session_id")
    session_mode = flask_session.get("session_mode", "review")

    with db_session() as s:
        if session_mode == "learn":
            learn_attempts = flask_session.get("learn_attempts", {})
            learn_attempts.pop(str(question_id), None)
            flask_session["learn_attempts"] = learn_attempts

        flask_session.pop("blank_map", None)

        s.add(QuestionAttempt(
            session_id=session_id,
            question_id=question_id,
            was_correct_first_try=True,
            num_attempts=1,
            time_seconds=time_seconds,
        ))
        s.commit()

    return render_template("_practice_correct.html")


@bp.route("/next")
def next_question():
    flask_session["queue_position"] = flask_session.get("queue_position", 0) + 1
    position = flask_session["queue_position"]
    queue = flask_session.get("question_queue", [])
    session_id = flask_session.get("practice_session_id")
    session_mode = flask_session.get("session_mode", "review")

    if session_id:
        with db_session() as s:
            ps = s.get(PracticeSession, session_id)
            if ps:
                ps.queue_pos = position
                s.commit()

    if not queue or position >= len(queue):
        if session_mode == "flash":
            _clear_flash_session()
            return redirect(url_for("import_.index"))
        return redirect(url_for("practice.done"))
    return redirect(url_for("practice.question"))


@bp.route("/prev")
def prev_question():
    """Go back one card (flash mode only, but harmless elsewhere)."""
    position = flask_session.get("queue_position", 0)
    session_id = flask_session.get("practice_session_id")
    new_pos = max(0, position - 1)
    flask_session["queue_position"] = new_pos

    if session_id:
        with db_session() as s:
            ps = s.get(PracticeSession, session_id)
            if ps:
                ps.queue_pos = new_pos
                s.commit()

    return redirect(url_for("practice.question"))


@bp.route("/resume", methods=["POST"])
def resume():
    action = request.form.get("action")
    pending = flask_session.pop("pending_start", None)
    if not pending:
        return redirect(url_for("import_.index"))

    if action == "continue":
        resumable_id = pending["resumable_id"]
        with db_session() as s:
            ps = s.get(PracticeSession, resumable_id)
            if not ps or not ps.queue_json:
                return redirect(url_for("import_.index"))
            queue = json.loads(ps.queue_json)
            position = ps.queue_pos or 0
            fill_pct = ps.fill_pct or 50

            progress_rows = s.execute(
                select(LearnSessionProgress)
                .where(LearnSessionProgress.session_id == resumable_id)
            ).scalars().all()
            learn_attempts = {str(p.question_id): p.wrong_count for p in progress_rows}

        # Use the modes the user clicked, not what was stored — allows switching
        practice_mode = pending["practice_mode"]
        session_mode = pending.get("session_mode", "review")

        flask_session["practice_session_id"] = resumable_id
        flask_session["question_queue"] = queue
        flask_session["queue_position"] = position
        flask_session["practice_mode"] = practice_mode
        flask_session["session_mode"] = session_mode
        flask_session["fill_pct"] = fill_pct
        flask_session["learn_attempts"] = learn_attempts
        return redirect(url_for("practice.question"))

    # Start over: end old session, create fresh one
    resumable_id = pending["resumable_id"]
    with db_session() as s:
        ps = s.get(PracticeSession, resumable_id)
        if ps and not ps.ended_at:
            ps.ended_at = datetime.utcnow()
            s.commit()

    topic_ids = pending["topic_ids"]
    practice_mode = pending["practice_mode"]
    session_mode = pending.get("session_mode", "review")
    fill_pct = pending["fill_pct"]

    with db_session() as s:
        regular_ids = [
            row[0]
            for row in s.execute(
                select(Question.id).where(Question.topic_id.in_(topic_ids))
            )
        ]

        all_ids = list(set(regular_ids))
        if not all_ids:
            return redirect(url_for("import_.index"))

        random.shuffle(all_ids)

        new_session = PracticeSession(
            mode="normal",
            queue_json=json.dumps(all_ids),
            queue_pos=0,
            practice_style=practice_mode,
            fill_pct=fill_pct if practice_mode == "fill" else None,
        )
        s.add(new_session)
        s.flush()
        for tid in topic_ids:
            s.add(SessionTopic(session_id=new_session.id, topic_id=tid))
        s.commit()
        session_id = new_session.id

    flask_session["practice_session_id"] = session_id
    flask_session["question_queue"] = all_ids
    flask_session["queue_position"] = 0
    flask_session["practice_mode"] = practice_mode
    flask_session["session_mode"] = session_mode
    flask_session["fill_pct"] = fill_pct
    flask_session["learn_attempts"] = {}
    return redirect(url_for("practice.question"))


def _find_resumable(
    s, topic_ids_set: set[int], mode: str, practice_style: str
) -> PracticeSession | None:
    """Return an incomplete session whose topic set exactly matches, or None.

    Sessions are interchangeable across all mode combinations (learn/review,
    fill/normal), so we only match on topic set and mode (normal vs missed).
    """
    candidates = s.execute(
        select(PracticeSession)
        .where(PracticeSession.ended_at.is_(None))
        .where(PracticeSession.mode == mode)
        .where(PracticeSession.queue_json.is_not(None))
        .options(selectinload(PracticeSession.topic_links).selectinload(SessionTopic.topic))
        .order_by(PracticeSession.started_at.desc())
    ).scalars().all()

    for ps in candidates:
        queue = json.loads(ps.queue_json)
        pos = ps.queue_pos or 0
        if pos >= len(queue):
            continue
        if {st.topic_id for st in ps.topic_links} == topic_ids_set:
            return ps

    return None


def _clear_flash_session() -> None:
    for key in ("question_queue", "queue_position", "practice_mode",
                "session_mode", "fill_pct", "practice_session_id"):
        flask_session.pop(key, None)


@bp.route("/done")
def done():
    session_id = flask_session.get("practice_session_id")
    if not session_id:
        return redirect(url_for("import_.index"))

    with db_session() as s:
        practice_session = s.get(PracticeSession, session_id)
        if practice_session and not practice_session.ended_at:
            now = datetime.utcnow()
            practice_session.ended_at = now
            practice_session.total_seconds = int(
                (now - practice_session.started_at).total_seconds()
            )
            s.commit()

        attempts = s.execute(
            select(QuestionAttempt).where(QuestionAttempt.session_id == session_id)
        ).scalars().all()

        total = len(attempts)
        correct = sum(1 for a in attempts if a.was_correct_first_try)
        total_time = sum(a.time_seconds for a in attempts)
        avg_time = total_time / total if total else 0
        accuracy = round(correct / total * 100) if total else 0

        missed = []
        for a in attempts:
            if not a.was_correct_first_try:
                q = s.get(Question, a.question_id)
                missed.append({"prompt": q.prompt, "answer": q.answer})

    flask_session.pop("practice_session_id", None)
    flask_session.pop("question_queue", None)
    flask_session.pop("queue_position", None)
    flask_session.pop("practice_mode", None)
    flask_session.pop("session_mode", None)
    flask_session.pop("fill_pct", None)
    flask_session.pop("blank_map", None)
    flask_session.pop("learn_attempts", None)

    def fmt(secs: float) -> str:
        m, s = divmod(int(secs), 60)
        return f"{m:02d}:{s:02d}"

    return render_template(
        "session_summary.html",
        total=total,
        correct=correct,
        accuracy=accuracy,
        total_time_fmt=fmt(total_time),
        avg_time_fmt=f"{avg_time:.1f}",
        missed=missed,
    )
