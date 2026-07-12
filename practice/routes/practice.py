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
    tokens_to_html_correct,
    tokens_to_html_review,
    tokens_to_retype_html,
)
from practice.db import get_session as db_session
from practice.definitions import DefinitionEntry, highlight_prompt
from practice.matcher import is_correct
from practice.missed import missed_last_n, missed_recent, missed_threshold
from practice.models import Definition, LearnSessionProgress, PracticeSession, Question, QuestionAttempt, SessionTopic, Topic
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

_TOPIC_COLORS = ["blue", "violet", "green", "coral", "amber", "neutral"]


def _fmt_secs(secs: float) -> str:
    s = int(secs)
    return f"{s // 60}:{s % 60:02d}"


def _topic_color(name: str) -> str:
    return _TOPIC_COLORS[hash(name) % len(_TOPIC_COLORS)]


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
                old_mode = resumable.practice_style or "normal"
                old_fill_pct = resumable.fill_pct or 50
                q = s.get(Question, queue[pos])
                ctx = _build_question_ctx(s, q, resumable.id, pos, len(queue), old_mode, old_fill_pct)
                return render_template(
                    "practice.html",
                    **ctx,
                    resume_modal={
                        "title": "Resume session?",
                        "description": f"You have an unfinished session for {', '.join(topic_names)}.",
                        "answered": pos,
                        "total": len(queue),
                        "action_url": url_for("practice.resume"),
                        "continue_label": "Resume",
                        "new_label": "Start over",
                        "new_value": "restart",
                    },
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
    """Queue A: study all SM-2 due cards, in randomized order."""
    today = str(date.today())
    with db_session() as s:
        ids = [c.id for c in review_queue(s, today)]
        if not ids:
            return redirect(url_for("import_.index"))
        random.shuffle(ids)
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
            pos = existing.queue_pos or 0
            flask_session["pending_weak"] = {
                "tag_id": tag_id,
                "limit": limit,
                "resumable_id": existing.id,
            }
            q = s.get(Question, queue[pos])
            ctx = _build_question_ctx(s, q, existing.id, pos, len(queue), "normal", 50)
            return render_template(
                "practice.html",
                **ctx,
                resume_modal={
                    "title": "Finish your current drill?",
                    "description": "You have an unfinished weak-topic drill in progress.",
                    "answered": pos,
                    "total": len(queue),
                    "action_url": url_for("practice.resume_weak"),
                    "continue_label": "Finish previous drill",
                    "new_label": "Start new drill",
                    "new_value": "new",
                },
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


def _build_question_ctx(
    s,
    q: Question,
    session_id: int | None,
    position: int,
    total: int,
    practice_mode: str,
    fill_pct: int,
) -> dict:
    """Build practice.html template context. Does not mutate flask_session."""
    topic = s.get(Topic, q.topic_id)
    topic_name = topic.name if topic else "Practice"
    raw_defs = s.execute(select(Definition)).scalars().all()
    def_entries = [DefinitionEntry(term=d.term, body=d.body) for d in raw_defs]
    prompt_html = highlight_prompt(q.prompt, def_entries)

    is_cloze_card = getattr(q, "card_type", "standard") == "cloze"
    is_fill = is_cloze_card or practice_mode == "fill"
    show_word_bank = is_fill and not is_cloze_card

    fill_html = None
    blank_map: dict = {}
    if is_fill:
        if is_cloze_card and getattr(q, "cloze_blanks", None):
            indices = parse_cloze_blanks(q.cloze_blanks)
            blank_map, tokens = blank_map_from_indices(q.answer, indices)
        else:
            blank_map, tokens = blank_answer(q.answer, fill_pct, seed=q.id)
        flask_session["blank_map"] = blank_map
        fill_html = tokens_to_html(tokens, blank_map)

    return dict(
        question=q,
        prompt_html=prompt_html,
        session_id=session_id,
        position=position + 1,
        total=total,
        practice_mode=practice_mode,
        is_fill=is_fill,
        show_word_bank=show_word_bank,
        fill_html=fill_html,
        blank_map=blank_map,
        topic_name=topic_name,
        topic_color=_topic_color(topic_name),
        card_id=f"Q-{q.id:04d}",
        blank_count=len(blank_map),
    )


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
        topic = s.get(Topic, q.topic_id)
        topic_name = topic.name if topic else "Practice"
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
    show_word_bank = is_fill and not is_cloze_card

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
        topic_name=topic_name,
        topic_color=_topic_color(topic_name),
        card_id=f"Q-{q.id:04d}",
        blank_count=len(blank_map),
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
                user_values = {idx: request.form.get(f"blank_{idx}", "") for idx in blank_map}
                tokens = apply_blank_map(q.answer, blank_map)
                misses = [
                    {"your": user_values.get(idx, "").strip() or "—", "answer": word}
                    for idx, word in blank_map.items()
                    if not check.get(idx)
                ]
                correct_count = sum(1 for v in check.values() if v)
                return render_template(
                    "_practice_fill_wrong.html",
                    question_id=question_id,
                    review_html=tokens_to_html_review(tokens, blank_map, check, user_values),
                    retype_html=tokens_to_retype_html(tokens, blank_map, check),
                    misses=misses,
                    correct_count=correct_count,
                    total_blanks=len(blank_map),
                    original_time_seconds=original_time if is_retype else time_seconds,
                    start_in_retype=is_retype,
                    retype_err=is_retype,
                )

            return render_template(
                "_practice_wrong.html",
                question_id=question_id,
                user_answer=user_answer,
                correct_answer=q.answer,
                original_time_seconds=original_time if is_retype else time_seconds,
                start_in_retype=is_retype,
                retype_err=is_retype,
            )

        # ── Correct answer ────────────────────────────────────────────────────
        if session_mode == "learn":
            return _handle_learn_correct(
                s, question_id, session_id, is_retype, time_seconds, original_time,
                is_fill_mode, blank_map if is_fill_mode else {},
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

        correct_fill_html = None
        blank_count_val = 0
        if is_fill_mode and blank_map:
            tokens = apply_blank_map(q.answer, blank_map)
            correct_fill_html = tokens_to_html_correct(tokens, blank_map)
            blank_count_val = len(blank_map)

        position = flask_session.get("queue_position", 0)
        queue_now = flask_session.get("question_queue", [])
        return render_template(
            "_practice_correct.html",
            correct_kind="review" if is_retype else "first",
            solve_time_label=_fmt_secs(original_time if is_retype else time_seconds),
            is_last=(position + 1) >= len(queue_now),
            is_fill=is_fill_mode,
            correct_fill_html=correct_fill_html,
            blank_count=blank_count_val,
        )


def _handle_learn_correct(
    s, question_id, session_id, is_retype, time_seconds, original_time,
    is_fill_mode: bool = False, blank_map: dict | None = None,
):
    """Learn-mode correct answer: re-queue on retype, master on direct correct."""
    blank_map = blank_map or {}
    learn_attempts = flask_session.get("learn_attempts", {})
    qid_str = str(question_id)

    def _build_correct_fill(q):
        if not (is_fill_mode and blank_map):
            return None, 0
        tokens = apply_blank_map(q.answer, blank_map)
        return tokens_to_html_correct(tokens, blank_map), len(blank_map)

    if is_retype:
        queue = list(flask_session.get("question_queue", []))
        position = flask_session.get("queue_position", 0)
        queue.insert(min(position + 2, len(queue)), question_id)
        flask_session["question_queue"] = queue

        ps = s.get(PracticeSession, session_id)
        if ps:
            ps.queue_json = json.dumps(queue)
            s.commit()

        q = s.get(Question, question_id)
        correct_fill_html, blank_count_val = _build_correct_fill(q)
        flask_session.pop("blank_map", None)

        return render_template(
            "_practice_requeued.html",
            correct_kind="review",
            solve_time_label=_fmt_secs(original_time),
            is_last=(position + 1) >= len(queue),
            is_fill=is_fill_mode,
            correct_fill_html=correct_fill_html,
            blank_count=blank_count_val,
        )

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

    q = s.get(Question, question_id)
    correct_fill_html, blank_count_val = _build_correct_fill(q)
    position = flask_session.get("queue_position", 0)
    queue_now = flask_session.get("question_queue", [])
    correct_kind = "first" if wrong_count == 0 else "review"

    return render_template(
        "_practice_correct.html",
        correct_kind=correct_kind,
        solve_time_label=_fmt_secs(time_seconds),
        is_last=(position + 1) >= len(queue_now),
        is_fill=is_fill_mode,
        correct_fill_html=correct_fill_html,
        blank_count=blank_count_val,
    )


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
        card_scheduler.run(question, attempt, today=str(date.today()))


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
    practice_mode = flask_session.get("practice_mode", "normal")
    srs_role = flask_session.get("srs_role")

    # Track this question as an override for the summary breakdown
    override_ids = flask_session.get("override_ids", [])
    if question_id not in override_ids:
        override_ids.append(question_id)
    flask_session["override_ids"] = override_ids

    saved_blank_map = flask_session.get("blank_map", {})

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

        q = s.get(Question, question_id)
        is_cloze = getattr(q, "card_type", "standard") == "cloze"
        is_fill_mode = practice_mode == "fill" or is_cloze

        correct_fill_html = None
        blank_count_val = 0
        if is_fill_mode and saved_blank_map:
            tokens = apply_blank_map(q.answer, saved_blank_map)
            correct_fill_html = tokens_to_html_correct(tokens, saved_blank_map)
            blank_count_val = len(saved_blank_map)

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

    position = flask_session.get("queue_position", 0)
    queue_now = flask_session.get("question_queue", [])
    return render_template(
        "_practice_correct.html",
        correct_kind="override",
        solve_time_label=_fmt_secs(time_seconds),
        is_last=(position + 1) >= len(queue_now),
        is_fill=is_fill_mode,
        correct_fill_html=correct_fill_html,
        blank_count=blank_count_val,
    )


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

    override_ids = set(flask_session.pop("override_ids", []))

    with db_session() as s:
        practice_session = s.get(PracticeSession, session_id)
        if practice_session and not practice_session.ended_at:
            now = datetime.utcnow()
            practice_session.ended_at = now
            practice_session.total_seconds = int(
                (now - practice_session.started_at).total_seconds()
            )
            s.commit()

        queue_total = (
            len(json.loads(practice_session.queue_json))
            if practice_session and practice_session.queue_json
            else 0
        )

        attempts = s.execute(
            select(QuestionAttempt)
            .where(QuestionAttempt.session_id == session_id)
            .options(
                selectinload(QuestionAttempt.question).selectinload(Question.topic)
            )
        ).scalars().all()

        topic_name = "Session"
        if attempts and attempts[0].question and attempts[0].question.topic:
            topic_name = attempts[0].question.topic.name

        first_count = override_count = review_count = 0
        total_time = 0.0
        card_rows = []
        for a in attempts:
            q = a.question
            total_time += a.time_seconds
            if a.question_id in override_ids:
                status = "override"
                override_count += 1
            elif a.was_correct_first_try:
                status = "first"
                first_count += 1
            else:
                status = "review"
                review_count += 1
            card_rows.append({
                "card_id": f"Q-{q.id:04d}",
                "prompt_short": (q.prompt[:60] + "…") if len(q.prompt) > 60 else q.prompt,
                "status": status,
                "time_fmt": _fmt_secs(a.time_seconds),
            })

    total = len(attempts)
    correct = first_count + override_count
    accuracy_pct = round(correct / total * 100) if total else 0
    avg_time = total_time / total if total else 0
    solved_total = queue_total or total

    if accuracy_pct >= 80:
        summary_title = "Strong session"
    elif accuracy_pct >= 50:
        summary_title = "Solid progress"
    else:
        summary_title = "Keep at it"

    flask_session.pop("practice_session_id", None)
    flask_session.pop("question_queue", None)
    flask_session.pop("queue_position", None)
    flask_session.pop("practice_mode", None)
    flask_session.pop("session_mode", None)
    flask_session.pop("fill_pct", None)
    flask_session.pop("blank_map", None)
    flask_session.pop("learn_attempts", None)

    return render_template(
        "session_summary.html",
        topic_name=topic_name,
        summary_title=summary_title,
        accuracy_pct=accuracy_pct,
        accuracy_sub=f"{correct} of {total} correct",
        total_time_fmt=_fmt_secs(total_time),
        avg_time_fmt=_fmt_secs(avg_time),
        first_count=first_count,
        override_count=override_count,
        review_count=review_count,
        total=total,
        solved_total=solved_total,
        card_rows=card_rows,
    )
