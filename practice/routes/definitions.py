from __future__ import annotations

from flask import Blueprint, flash, redirect, request, url_for
from sqlalchemy import select

from practice.db import get_session
from practice.models import Definition

bp = Blueprint("definitions", __name__, url_prefix="/definitions")


@bp.route("/", methods=["POST"])
def create():
    term = request.form.get("term", "").strip()
    body = request.form.get("body", "").strip()

    if not term or not body:
        flash("Both term and definition are required.", "error")
        return redirect(url_for("import_.settings"))

    with get_session() as session:
        existing = session.execute(
            select(Definition).where(Definition.term.ilike(term))
        ).scalar_one_or_none()

        if existing:
            flash(f'"{term}" is already defined.', "error")
            return redirect(url_for("import_.settings"))

        session.add(Definition(term=term, body=body))
        session.commit()

    flash(f'Added definition for "{term}".', "success")
    return redirect(url_for("import_.settings"))


@bp.route("/<int:definition_id>/delete", methods=["POST"])
def delete(definition_id: int):
    with get_session() as session:
        definition = session.get(Definition, definition_id)
        if definition:
            term = definition.term
            session.delete(definition)
            session.commit()
            flash(f'Removed definition for "{term}".', "success")

    return redirect(url_for("import_.settings"))
