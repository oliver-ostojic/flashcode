from __future__ import annotations

import json
from datetime import date as date_type
from datetime import timedelta

from flask import Blueprint, flash, redirect, render_template, request, url_for
from sqlalchemy import select
from sqlalchemy.orm import selectinload

from practice.blanker import blank_answer, blank_map_from_indices, parse_cloze_blanks, tokenize, tokens_to_bubble_html
from practice.decks.tags import parse_tag_string, set_card_tags
from practice.dashboard import (
    build_calendar_data,
    build_console_rows,
    build_deck_rows,
    build_new_rows,
    build_review_view,
    build_weak_rows,
    build_weekly_bars,
    build_weekly_history,
)
from practice.db import get_session
from practice.definitions import parse_definitions
from practice.models import CardTag, Definition, Question, Topic
from practice.parser import parse
from practice.scheduling.card_selectors import is_due
from practice.tracker.domain import config as tracker_config
from practice.tracker.models import MistakeTag, TopicTag, UmpireSection

_WEAK_WINDOW_DAYS = 30

_CAT_ORDER = ["blue", "coral", "violet", "green", "amber", "neutral"]


def _tag_to_cat(name: str) -> str:
    if not name:
        return "neutral"
    return _CAT_ORDER[sum(ord(c) for c in name.lower()) % len(_CAT_ORDER)]


def _fmt_review_short(date_str: str | None) -> str:
    if not date_str:
        return "—"
    try:
        return date_type.fromisoformat(date_str).strftime("%m-%d")
    except ValueError:
        return "—"


bp = Blueprint("import_", __name__)


def _unescape(s: str) -> str:
    return s.replace("\\n", "\n").replace("\\t", "\t")


@bp.route("/")
def index():
    today = str(date_type.today())
    window_start = (date_type.fromisoformat(today) - timedelta(days=_WEAK_WINDOW_DAYS)).isoformat()

    with get_session() as s:
        review = build_review_view(s, today, today)
        new_rows = build_new_rows(s, today)
        weak_rows = build_weak_rows(s, window_start, today)
        deck_rows = build_deck_rows(s, today)
        console_rows = build_console_rows(s, today)
        calendar_months = build_calendar_data(s, today, today)
        weekly_bars = build_weekly_bars(s, today)
        weekly_history = build_weekly_history(s, today, num_weeks=16)

    today_label = date_type.fromisoformat(today).strftime("%A, %B %-d, %Y")
    weekly_total = sum(b["count"] for b in weekly_bars)

    return render_template(
        "index.html",
        today=today,
        today_label=today_label,
        review=review,
        new_rows=new_rows,
        weak_rows=weak_rows,
        deck_rows=deck_rows,
        console_rows=console_rows,
        calendar_months=calendar_months,
        weekly_bars=weekly_bars,
        weekly_history=weekly_history,
        weekly_total=weekly_total,
    )


@bp.route("/flashcards/reviews-for-date")
def reviews_for_date():
    date_str = request.args.get("date", "")
    today = str(date_type.today())
    try:
        date_type.fromisoformat(date_str)
    except ValueError:
        return "", 400

    with get_session() as s:
        review = build_review_view(s, date_str, today)
    return render_template("partials/_fc_review_queue.html", review=review)


@bp.route("/decks/<int:topic_id>")
def view_deck(topic_id: int):
    today = str(date_type.today())
    with get_session() as s:
        topic = s.get(Topic, topic_id)
        if not topic:
            return redirect(url_for("import_.index"))

        cards = s.execute(
            select(Question)
            .where(Question.topic_id == topic_id)
            .options(selectinload(Question.card_tags), selectinload(Question.attempts))
            .order_by(Question.id)
        ).scalars().all()

        tag_options = s.execute(
            select(CardTag.name).order_by(CardTag.name)
        ).scalars().all()

        status_counts: dict[str, int] = {"new": 0, "learning": 0, "review": 0, "mastered": 0}
        card_rows: list[dict] = []
        last_practiced: str | None = None

        for i, q in enumerate(cards, 1):
            status_counts[q.schedule_status] = status_counts.get(q.schedule_status, 0) + 1
            for a in q.attempts:
                day = a.answered_at.date().isoformat()
                if last_practiced is None or day > last_practiced:
                    last_practiced = day
            first_tag = q.card_tags[0].name if q.card_tags else ""
            card_rows.append({
                "id": q.id,
                "display_id": f"CARD-{i:02d}",
                "front": q.prompt,
                "back": q.answer,
                "status": q.schedule_status,
                "tag": first_tag,
                "cat": _tag_to_cat(first_tag),
                "next_review": q.schedule_next_review,
                "next_review_short": _fmt_review_short(q.schedule_next_review),
                "interval": q.schedule_interval,
                "interval_unit": "day" if q.schedule_interval == 1 else "days",
                "ease": round(q.schedule_ease, 2),
                "reps": q.schedule_n,
                "due": is_due(q, today),
            })

        due = sum(1 for q in cards if is_due(q, today))
        total = len(card_rows)
        mastered = status_counts.get("mastered", 0)
        mastered_pct = round(mastered / total * 100) if total > 0 else 0

        segments = [
            {"label": "New",      "count": status_counts.get("new", 0),      "cat": "blue"},
            {"label": "Learning", "count": status_counts.get("learning", 0),  "cat": "coral"},
            {"label": "Review",   "count": status_counts.get("review", 0),    "cat": "violet"},
            {"label": "Mastered", "count": status_counts.get("mastered", 0),  "cat": "green"},
        ]
        stat_tiles = [
            {"label": "New",      "value": status_counts.get("new", 0),      "sub": "unseen",      "cat": "blue"},
            {"label": "Learning", "value": status_counts.get("learning", 0),  "sub": "in progress", "cat": "coral"},
            {"label": "Review",   "value": status_counts.get("review", 0),    "sub": "scheduled",   "cat": "violet"},
            {"label": "Mastered", "value": status_counts.get("mastered", 0),  "sub": "retained",    "cat": "green"},
            {"label": "Due",      "value": due,                                "sub": "today",       "cat": "amber"},
        ]

    return render_template(
        "deck.html",
        topic=topic,
        card_rows=card_rows,
        tag_options=list(tag_options),
        segments=segments,
        stat_tiles=stat_tiles,
        due=due,
        total=total,
        mastered_pct=mastered_pct,
        last_practiced=last_practiced,
    )


# ── Deck card mutations (called via fetch from deck.html) ─────────────────────


@bp.route("/decks/<int:topic_id>/cards/add", methods=["POST"])
def add_card(topic_id: int):
    with get_session() as s:
        if not s.get(Topic, topic_id):
            return {"error": "not found"}, 404
        q = Question(topic_id=topic_id, prompt="", answer="")
        s.add(q)
        s.commit()
        return {"id": q.id}


@bp.route("/decks/<int:topic_id>/cards/<int:card_id>/save", methods=["POST"])
def save_card(topic_id: int, card_id: int):
    data = request.get_json(force=True) or {}
    front = (data.get("front") or "").strip()
    back = (data.get("back") or "").strip()
    tag = (data.get("tag") or "").strip()

    with get_session() as s:
        q = s.get(Question, card_id)
        if not q or q.topic_id != topic_id:
            return {"error": "not found"}, 404
        q.prompt = front
        q.answer = back
        set_card_tags(s, q, [tag] if tag else [])
        s.commit()
    return {"ok": True}


@bp.route("/decks/<int:topic_id>/cards/<int:card_id>/delete", methods=["POST"])
def delete_card(topic_id: int, card_id: int):
    with get_session() as s:
        q = s.get(Question, card_id)
        if not q or q.topic_id != topic_id:
            return {"error": "not found"}, 404
        s.delete(q)
        s.commit()
    return {"ok": True}


# ── Edit blanks (cloze) on an existing deck ──────────────────────────────────


@bp.route("/decks/<int:topic_id>/edit-blanks", methods=["GET"])
def edit_blanks(topic_id: int):
    with get_session() as s:
        topic = s.get(Topic, topic_id)
        if not topic:
            return redirect(url_for("import_.index"))

        cards = s.execute(
            select(Question)
            .where(Question.topic_id == topic_id)
            .order_by(Question.id)
        ).scalars().all()

        card_rows: list[dict] = []
        bubble_data: dict[int, dict] = {}

        for i, q in enumerate(cards):
            existing = parse_cloze_blanks(q.cloze_blanks or "[]")
            tokens = tokenize(q.answer)
            selected = {idx for idx in existing if idx < len(tokens)}
            card_rows.append({
                "i": i,
                "id": q.id,
                "front": q.prompt,
                "answer": q.answer,
            })
            bubble_data[i] = {
                "html": tokens_to_bubble_html(tokens, selected),
                "selected": sorted(selected),
            }

    return render_template(
        "deck_edit_blanks.html",
        topic=topic,
        card_rows=card_rows,
        bubble_data=bubble_data,
        total_cards=len(card_rows),
    )


@bp.route("/decks/<int:topic_id>/edit-blanks", methods=["POST"])
def save_blanks(topic_id: int):
    card_count = int(request.form.get("card_count", "0"))

    with get_session() as s:
        topic = s.get(Topic, topic_id)
        if not topic:
            return redirect(url_for("import_.index"))

        topic_name = topic.name

        for i in range(card_count):
            card_id = request.form.get(f"card_{i}_id", type=int)
            if not card_id:
                continue
            q = s.get(Question, card_id)
            if not q or q.topic_id != topic_id:
                continue

            raw_blanks = request.form.get(f"card_{i}_blanks", "")
            indices = parse_cloze_blanks(raw_blanks)

            if indices:
                _, tokens = blank_map_from_indices(q.answer, indices)
                valid = [idx for idx in indices if idx < len(tokens)]
                q.cloze_blanks = json.dumps(valid) if valid else None
                q.card_type = "cloze" if valid else "standard"
            else:
                q.cloze_blanks = None
                q.card_type = "standard"

        s.commit()

    flash(f'Blanks saved for "{topic_name}".', "success")
    return redirect(url_for("import_.view_deck", topic_id=topic_id))


# ── Import chooser ────────────────────────────────────────────────────────────


@bp.route("/import")
def import_chooser():
    return render_template("import_chooser.html")


# ── Topics import flow ────────────────────────────────────────────────────────


@bp.route("/import/topics", methods=["GET"])
def topics_form():
    with get_session() as session:
        topic_tags = session.execute(select(TopicTag).order_by(TopicTag.name)).scalars().all()
    return render_template("import_form.html", topic_tags=topic_tags)


@bp.route("/import/topics/preview", methods=["POST"])
def topics_preview():
    topic_name = request.form.get("topic_name", "").strip()
    card_sep = _unescape(request.form.get("card_sep", "\\n\\n"))
    qa_sep = _unescape(request.form.get("qa_sep", "\\t"))
    raw = request.form.get("paste", "")
    cloze = request.form.get("cloze") == "1"
    cloze_pct = request.form.get("cloze_pct", 50, type=int)
    selected_tags = request.form.getlist("tags")

    with get_session() as session:
        topic = session.execute(
            select(Topic).where(Topic.name == topic_name)
        ).scalar_one_or_none()
        existing_questions = [q.prompt for q in topic.questions] if topic else []

    result = parse(
        raw,
        card_sep=card_sep,
        qa_sep=qa_sep,
        existing_questions=existing_questions,
    )

    bubble_data = {}
    if cloze:
        for card in result.cards:
            blank_map, tokens = blank_answer(card.answer, cloze_pct, seed=card.index)
            selected = {int(k) for k in blank_map}
            bubble_data[card.index] = {
                "html": tokens_to_bubble_html(tokens, selected),
                "selected": sorted(selected),
            }

    with get_session() as session:
        tag_options = session.execute(
            select(TopicTag.name).order_by(TopicTag.name)
        ).scalars().all()

    # Tags chosen on the initial form pre-select on every card by default.
    valid = {n.lower() for n in tag_options}
    preselected = {n.lower() for n in selected_tags if n.lower() in valid}

    return render_template(
        "import_preview.html",
        topic_name=topic_name,
        result=result,
        cloze=cloze,
        cloze_pct=cloze_pct,
        bubble_data=bubble_data,
        tag_options=tag_options,
        preselected=preselected,
    )


@bp.route("/import/topics/commit", methods=["POST"])
def topics_commit():
    topic_name = request.form.get("topic_name", "").strip()
    card_count = int(request.form.get("card_count", "0"))

    if not topic_name:
        flash("Topic name is required.", "error")
        return redirect(url_for("import_.topics_form"))

    cloze_mode = request.form.get("cloze") == "1"

    cards: list[tuple] = []  # (prompt, answer, card_type, cloze_blanks, tag_names)
    for i in range(card_count):
        if request.form.get(f"card_{i}_removed") == "1":
            continue
        question = request.form.get(f"card_{i}_question", "").strip()
        answer = request.form.get(f"card_{i}_answer", "").strip()
        if not question or not answer:
            continue

        raw_blanks = request.form.get(f"card_{i}_blanks", "")
        indices = parse_cloze_blanks(raw_blanks) if cloze_mode else []
        tag_names = request.form.getlist(f"card_{i}_tag")

        if cloze_mode and indices:
            cards.append((question, answer, "cloze", json.dumps(indices), tag_names))
        else:
            cards.append((question, answer, "standard", None, tag_names))

    with get_session() as session:
        topic = session.execute(
            select(Topic).where(Topic.name == topic_name)
        ).scalar_one_or_none()
        if topic is None:
            topic = Topic(name=topic_name)
            session.add(topic)
            session.flush()

        for prompt, answer, card_type, cloze_blanks, tag_names in cards:
            question = Question(
                topic_id=topic.id,
                prompt=prompt,
                answer=answer,
                card_type=card_type,
                cloze_blanks=cloze_blanks,
            )
            session.add(question)
            if tag_names:
                set_card_tags(session, question, tag_names)

        session.commit()

    noun = "card" if len(cards) == 1 else "cards"
    flash(f"Imported {len(cards)} {noun} into '{topic_name}'.", "success")
    return redirect(url_for("import_.index"))


# ── Definitions import flow ───────────────────────────────────────────────────


@bp.route("/import/definitions", methods=["GET"])
def definitions_form():
    with get_session() as session:
        existing = session.execute(
            select(Definition).order_by(Definition.term)
        ).scalars().all()
    return render_template("import_definitions_form.html", existing=existing)


@bp.route("/import/definitions/preview", methods=["POST"])
def definitions_preview():
    raw = request.form.get("paste", "")
    result = parse_definitions(raw)

    with get_session() as session:
        existing_terms = {
            d.term.lower()
            for d in session.execute(select(Definition)).scalars().all()
        }

    duplicate_against_db = [
        i for i, e in enumerate(result.entries) if e.term.lower() in existing_terms
    ]

    return render_template(
        "import_definitions_preview.html",
        result=result,
        duplicate_against_db=duplicate_against_db,
    )


@bp.route("/import/definitions/commit", methods=["POST"])
def definitions_commit():
    entry_count = int(request.form.get("entry_count", "0"))

    entries: list[tuple[str, str]] = []
    for i in range(entry_count):
        if request.form.get(f"entry_{i}_removed") == "1":
            continue
        term = request.form.get(f"entry_{i}_term", "").strip()
        body = request.form.get(f"entry_{i}_body", "").strip()
        if term and body:
            entries.append((term, body))

    added = 0
    skipped = 0
    with get_session() as session:
        for term, body in entries:
            existing = session.execute(
                select(Definition).where(Definition.term.ilike(term))
            ).scalar_one_or_none()
            if existing:
                skipped += 1
            else:
                session.add(Definition(term=term, body=body))
                added += 1
        session.commit()

    parts = []
    if added:
        parts.append(f"Added {added} definition{'s' if added != 1 else ''}.")
    if skipped:
        parts.append(f"Skipped {skipped} already-defined term{'s' if skipped != 1 else ''}.")
    flash(" ".join(parts) or "Nothing imported.", "success" if added else "error")
    return redirect(url_for("import_.definitions_form"))


# ── Topic CRUD ────────────────────────────────────────────────────────────────


@bp.route("/topics/delete", methods=["POST"])
def delete_topics():
    raw = request.form.get("delete_ids", "")
    ids = [int(x) for x in raw.split(",") if x.strip()]

    with get_session() as session:
        for tid in ids:
            topic = session.get(Topic, tid)
            if topic:
                session.delete(topic)
        session.commit()

    return redirect(url_for("import_.index"))


# ── Settings ──────────────────────────────────────────────────────────────────


@bp.route("/settings")
def settings():
    with get_session() as s:
        topic_tags = s.execute(select(TopicTag).order_by(TopicTag.name)).scalars().all()
        mistake_tags = s.execute(select(MistakeTag).order_by(MistakeTag.name)).scalars().all()
        sections = s.execute(select(UmpireSection).order_by(UmpireSection.order)).scalars().all()
        cfg = tracker_config.get_config(s)

    return render_template(
        "settings.html",
        topic_tags=topic_tags,
        mistake_tags=mistake_tags,
        sections=sections,
        tracker_config=cfg,
    )


# ── Topic editor ──────────────────────────────────────────────────────────────


@bp.route("/topics/<int:topic_id>/edit", methods=["GET", "POST"])
def edit_topic(topic_id: int):
    with get_session() as session:
        topic = session.get(Topic, topic_id)
        if not topic:
            return redirect(url_for("import_.index"))

        if request.method == "POST":
            question_ids = request.form.getlist("question_ids", type=int)
            for qid in question_ids:
                q = session.get(Question, qid)
                if q and q.topic_id == topic_id:
                    prompt = request.form.get(f"prompt_{qid}", "").strip()
                    answer = request.form.get(f"answer_{qid}", "").strip()
                    if prompt and answer:
                        q.prompt = prompt
                        q.answer = answer
                    tag_names = parse_tag_string(request.form.get(f"tags_{qid}", ""))
                    set_card_tags(session, q, tag_names)
            session.commit()
            flash(f"Saved changes to \"{topic.name}\"")
            return redirect(url_for("import_.edit_topic", topic_id=topic_id))

        questions = session.execute(
            select(Question)
            .where(Question.topic_id == topic_id)
            .options(selectinload(Question.card_tags))
            .order_by(Question.id)
        ).scalars().all()

        card_views = [
            {
                "id": q.id,
                "prompt": q.prompt,
                "answer": q.answer,
                "tags": ", ".join(t.name for t in q.card_tags),
            }
            for q in questions
        ]

    return render_template("topic_edit.html", topic=topic, questions=card_views)
