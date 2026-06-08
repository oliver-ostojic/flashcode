from __future__ import annotations

from flask import Blueprint, flash, redirect, render_template, request, url_for
from sqlalchemy import select

from practice.db import get_session
from practice.definitions import parse_definitions
from practice.models import Definition, Question, Topic
from practice.parser import parse
from practice.tracker.domain import config as tracker_config
from practice.tracker.models import MistakeTag, TopicTag, UmpireSection

bp = Blueprint("import_", __name__)


def _unescape(s: str) -> str:
    return s.replace("\\n", "\n").replace("\\t", "\t")


@bp.route("/")
def index():
    with get_session() as session:
        topics = session.execute(select(Topic)).scalars().all()
        topic_data = [
            {"id": t.id, "name": t.name, "count": len(t.questions)}
            for t in topics
        ]
    return render_template("index.html", topics=topic_data)


# ── Import chooser ────────────────────────────────────────────────────────────


@bp.route("/import")
def import_chooser():
    return render_template("import_chooser.html")


# ── Topics import flow ────────────────────────────────────────────────────────


@bp.route("/import/topics", methods=["GET"])
def topics_form():
    with get_session() as session:
        topic_names = session.execute(select(Topic.name)).scalars().all()
    return render_template("import_form.html", topic_names=topic_names)


@bp.route("/import/topics/preview", methods=["POST"])
def topics_preview():
    topic_name = request.form.get("topic_name", "").strip()
    card_sep = _unescape(request.form.get("card_sep", "\\n\\n"))
    qa_sep = _unescape(request.form.get("qa_sep", "\\t"))
    raw = request.form.get("paste", "")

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

    return render_template(
        "import_preview.html",
        topic_name=topic_name,
        result=result,
    )


@bp.route("/import/topics/commit", methods=["POST"])
def topics_commit():
    topic_name = request.form.get("topic_name", "").strip()
    card_count = int(request.form.get("card_count", "0"))

    if not topic_name:
        flash("Topic name is required.", "error")
        return redirect(url_for("import_.topics_form"))

    cards: list[tuple[str, str]] = []
    for i in range(card_count):
        if request.form.get(f"card_{i}_removed") == "1":
            continue
        question = request.form.get(f"card_{i}_question", "").strip()
        answer = request.form.get(f"card_{i}_answer", "").strip()
        if question and answer:
            cards.append((question, answer))

    with get_session() as session:
        topic = session.execute(
            select(Topic).where(Topic.name == topic_name)
        ).scalar_one_or_none()
        if topic is None:
            topic = Topic(name=topic_name)
            session.add(topic)
            session.flush()

        for prompt, answer in cards:
            session.add(Question(topic_id=topic.id, prompt=prompt, answer=answer))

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
            session.commit()
            flash(f"Saved changes to \"{topic.name}\"")
            return redirect(url_for("import_.edit_topic", topic_id=topic_id))

        questions = session.execute(
            select(Question)
            .where(Question.topic_id == topic_id)
            .order_by(Question.id)
        ).scalars().all()

    return render_template("topic_edit.html", topic=topic, questions=questions)
