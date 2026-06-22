from __future__ import annotations

import json
import random
from datetime import date, datetime

from flask import Blueprint, jsonify
from flask import session as flask_session
from flask import redirect, render_template, request, url_for
from sqlalchemy import select
from sqlalchemy.orm import selectinload

from practice.blanker import (
    apply_blank_map,
    blank_answer,
    blank_map_from_indices,
    check_fill,
    parse_cloze_blanks,
    tokens_to_html,
    tokens_to_html_feedback,
)
from practice.db import get_session as db_session
from practice.definitions import DefinitionEntry, highlight_prompt
from practice.matcher import is_correct
from practice.missed import missed_last_n, missed_recent, missed_threshold
from practice.models import Definition, LearnSessionProgress, PracticeSession, Question, QuestionAttempt, SessionTopic
from practice.scheduling import card_scheduler
from practice.scheduling.card_grading import (
    MAX_MISSES_BEFORE_REVEAL,
    NEW_CARDS_PER_DAY_DEFAULT,
    grade_from_attempts,
)
from practice.scheduling.card_selectors import (
    new_card_queue,
    review_queue,
    weak_topic_queue,
)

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


# ── SRS sessions (Review / New / Weak) ────────────────────────────────────────


def _launch_srs_session(s, queue_ids: list[int], mode: str, srs_role: str):
    """Create an SRS PracticeSession, prime the flask session, and start it.

    All SRS sessions are learn-style (retype until correct) so the retry count
    drives the auto-grade. The srs_role decides how grading affects the schedule.
    """
    ps = PracticeSession(
        mode=mode,
        queue_json=json.dumps(queue_ids),
        queue_pos=0,
        practice_style="normal",
    )
    s.add(ps)
    s.commit()

    flask_session["practice_session_id"] = ps.id
    flask_session["question_queue"] = queue_ids
    flask_session["queue_position"] = 0
    flask_session["practice_mode"] = "normal"
    flask_session["session_mode"] = "learn"
    flask_session["srs_role"] = srs_role
    flask_session["fill_pct"] = 50
    flask_session["learn_attempts"] = {}
    return redirect(url_for("practice.question"))


@bp.route("/start-review", methods=["POST"])
def start_review():
    """Queue A: study all SM-2 due cards (most overdue first)."""
    today = str(date.today())
    with db_session() as s:
        ids = [c.id for c in review_queue(s, today)]
        if not ids:
            return redirect(url_for("import_.index"))
        return _launch_srs_session(s, ids, "srs_review", "review")


@bp.route("/start-new", methods=["POST"])
def start_new():
    """Queue C: study a deck's never-reviewed cards (honoring the daily cap)."""
    topic_id = request.form.get("topic_id", type=int)
    if not topic_id:
        return redirect(url_for("import_.index"))
    today = str(date.today())
    with db_session() as s:
        ids = [c.id for c in new_card_queue(s, topic_id, today, NEW_CARDS_PER_DAY_DEFAULT)]
        if not ids:
            return redirect(url_for("import_.index"))
        return _launch_srs_session(s, ids, "srs_new", "new")


@bp.route("/start-freeplay", methods=["POST"])
def start_freeplay():
    """Freeplay: practice all cards in a deck without affecting the SM-2 schedule."""
    topic_id = request.form.get("topic_id", type=int)
    if not topic_id:
        return redirect(url_for("import_.index"))

    with db_session() as s:
        ids = [
            row[0]
            for row in s.execute(
                select(Question.id).where(Question.topic_id == topic_id)
            )
        ]
        if not ids:
            return redirect(url_for("import_.index"))
        random.shuffle(ids)
        return _launch_srs_session(s, ids, "srs_weak", "weak")


@bp.route("/start-weak", methods=["POST"])
def start_weak():
    """Queue B: drill a weak topic (rehearsal only — no schedule change)."""
    tag_id = request.form.get("tag_id", type=int)
    limit = request.form.get("limit", type=int)  # None = all
    if not tag_id:
        return redirect(url_for("import_.index"))

    with db_session() as s:
        existing = _find_resumable_weak(s)
        if existing:
            queue = json.loads(existing.queue_json)
            flask_session["pending_weak"] = {
                "tag_id": tag_id,
                "limit": limit,
                "resumable_id": existing.id,
            }
            return render_template(
                "practice_resume_weak.html",
                answered=existing.queue_pos or 0,
                total=len(queue),
            )

        ids = [c.id for c in weak_topic_queue(s, tag_id, limit=limit)]
        if not ids:
            return redirect(url_for("import_.index"))
        return _launch_srs_session(s, ids, "srs_weak", "weak")


@bp.route("/resume-weak", methods=["POST"])
def resume_weak():
    """Handle the 'finish previous or start new' choice for weak sessions."""
    action = request.form.get("action")
    pending = flask_session.pop("pending_weak", None)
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
            progress_rows = s.execute(
                select(LearnSessionProgress)
                .where(LearnSessionProgress.session_id == resumable_id)
            ).scalars().all()
            learn_attempts = {str(p.question_id): p.wrong_count for p in progress_rows}

        flask_session["practice_session_id"] = resumable_id
        flask_session["question_queue"] = queue
        flask_session["queue_position"] = position
        flask_session["practice_mode"] = "normal"
        flask_session["session_mode"] = "learn"
        flask_session["srs_role"] = "weak"
        flask_session["fill_pct"] = 50
        flask_session["learn_attempts"] = learn_attempts
        return redirect(url_for("practice.question"))

    # Start new: end the old weak session, build a fresh snapshot
    with db_session() as s:
        old = s.get(PracticeSession, pending["resumable_id"])
        if old and not old.ended_at:
            old.ended_at = datetime.utcnow()
            s.commit()
        ids = [c.id for c in weak_topic_queue(s, pending["tag_id"], limit=pending["limit"])]
        if not ids:
            return redirect(url_for("import_.index"))
        return _launch_srs_session(s, ids, "srs_weak", "weak")


def _find_resumable_weak(s) -> PracticeSession | None:
    """Return an unfinished srs_weak session, or None."""
    candidates = s.execute(
        select(PracticeSession)
        .where(PracticeSession.ended_at.is_(None))
        .where(PracticeSession.mode == "srs_weak")
        .where(PracticeSession.queue_json.is_not(None))
        .order_by(PracticeSession.started_at.desc())
    ).scalars().all()
    for ps in candidates:
        queue = json.loads(ps.queue_json)
        if (ps.queue_pos or 0) < len(queue):
            return ps
    return None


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

    is_cloze_card = getattr(q, "card_type", "standard") == "cloze"
    is_fill = is_cloze_card or practice_mode == "fill"
    show_word_bank = is_fill and not is_cloze_card  # word bank only for random-fill mode

    fill_html = None
    blank_map = {}
    if is_fill:
        if is_cloze_card and q.cloze_blanks:
            indices = parse_cloze_blanks(q.cloze_blanks)
            blank_map, tokens = blank_map_from_indices(q.answer, indices)
        else:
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
        is_fill=is_fill,
        show_word_bank=show_word_bank,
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
        is_cloze = getattr(q, "card_type", "standard") == "cloze"
        is_fill_mode = practice_mode == "fill" or is_cloze

        # ── Determine correctness ────────────────────────────────────────────
        if is_fill_mode:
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

                # 4th-miss escape hatch (SRS sessions only): stop looping, reveal
                # the answer, record a lapse, and advance the schedule.
                srs_role = flask_session.get("srs_role")
                wrong_count = learn_attempts[qid_str]
                if srs_role and wrong_count >= MAX_MISSES_BEFORE_REVEAL:
                    return _handle_srs_reveal(
                        s, question_id, session_id, wrong_count,
                        original_time if is_retype else time_seconds, srs_role,
                    )

            if is_fill_mode:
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

    attempt = QuestionAttempt(
        session_id=session_id,
        question_id=question_id,
        was_correct_first_try=(wrong_count == 0),
        num_attempts=wrong_count + 1,
        time_seconds=time_seconds,
        answered_at=datetime.utcnow(),
    )
    s.add(attempt)
    _apply_srs_grade(s, question_id, attempt, flask_session.get("srs_role"))
    s.commit()
    return render_template("_practice_correct.html")


def _apply_srs_grade(s, question_id, attempt, srs_role, grade=None):
    """Set the SM-2 grade on an attempt and advance the schedule per SRS role.

    review/new advance (and initialize) the card's schedule; weak rehearses
    without touching it; None leaves the attempt ungraded (legacy practice).
    """
    if not srs_role:
        return
    if attempt.answered_at is None:
        attempt.answered_at = datetime.utcnow()
    attempt.grade = grade or grade_from_attempts(attempt.num_attempts)
    if srs_role in ("review", "new"):
        question = s.get(Question, question_id)
        card_scheduler.run(question, attempt)


def _handle_srs_reveal(s, question_id, session_id, wrong_count, time_seconds, srs_role):
    """4th-miss escape hatch: reveal the answer, record a lapse, advance schedule."""
    learn_attempts = flask_session.get("learn_attempts", {})
    learn_attempts.pop(str(question_id), None)
    flask_session["learn_attempts"] = learn_attempts
    flask_session.pop("blank_map", None)

    if session_id:
        progress = s.execute(
            select(LearnSessionProgress)
            .where(LearnSessionProgress.session_id == session_id)
            .where(LearnSessionProgress.question_id == question_id)
        ).scalar_one_or_none()
        if progress:
            s.delete(progress)

    q = s.get(Question, question_id)
    attempt = QuestionAttempt(
        session_id=session_id,
        question_id=question_id,
        was_correct_first_try=False,
        num_attempts=wrong_count,
        time_seconds=time_seconds,
        answered_at=datetime.utcnow(),
    )
    s.add(attempt)
    _apply_srs_grade(s, question_id, attempt, srs_role, grade="Again")
    s.commit()
    return render_template("_practice_revealed.html", correct_answer=q.answer)


@bp.route("/mark-correct", methods=["POST"])
def mark_correct():
    """User override: treat the previous wrong answer as correct."""
    question_id = request.form.get("question_id", type=int)
    time_seconds = request.form.get("time_seconds", 0.0, type=float)
    session_id = flask_session.get("practice_session_id")
    session_mode = flask_session.get("session_mode", "review")

    srs_role = flask_session.get("srs_role")

    with db_session() as s:
        prior_wrong = 0
        if session_mode == "learn":
            learn_attempts = flask_session.get("learn_attempts", {})
            prior_wrong = learn_attempts.pop(str(question_id), 0)
            flask_session["learn_attempts"] = learn_attempts

            progress = s.execute(
                select(LearnSessionProgress)
                .where(LearnSessionProgress.session_id == session_id)
                .where(LearnSessionProgress.question_id == question_id)
            ).scalar_one_or_none()
            if progress:
                s.delete(progress)

        flask_session.pop("blank_map", None)

        attempt = QuestionAttempt(
            session_id=session_id,
            question_id=question_id,
            was_correct_first_try=(prior_wrong == 0),
            num_attempts=prior_wrong + 1,
            time_seconds=time_seconds,
            answered_at=datetime.utcnow(),
        )
        s.add(attempt)
        _apply_srs_grade(s, question_id, attempt, srs_role)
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
                "session_mode", "fill_pct", "practice_session_id", "srs_role"):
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
