"""Routes for the Patterns section — index and cheatsheet detail."""

from __future__ import annotations

from flask import Blueprint, abort, render_template

from practice.db import get_session as db_session
from practice.tracker.domain.patterns import get_pattern_by_slug, list_patterns, problem_difficulty_color

bp = Blueprint("patterns", __name__, url_prefix="/patterns")


@bp.route("/")
def index():
    with db_session() as s:
        cards = list_patterns(s)
    return render_template("tracker/patterns/index.html", cards=cards)


@bp.route("/<slug>")
def detail(slug: str):
    with db_session() as s:
        pattern = get_pattern_by_slug(s, slug)
        if pattern is None:
            abort(404)
        # Detach from session by accessing all needed attributes while session is open
        subpatterns = [
            {
                "id": sp.id,
                "name": sp.name,
                "tell": sp.tell,
                "template": sp.template,
                "record_rule": sp.record_rule,
                "order": sp.order,
                "problems": [
                    {
                        "id": prob.id,
                        "title": prob.title,
                        "official_difficulty": prob.official_difficulty,
                        "difficulty_color": problem_difficulty_color(prob.official_difficulty),
                    }
                    for prob in sorted(sp.problems, key=lambda p: p.id)
                ],
            }
            for sp in sorted(pattern.subpatterns, key=lambda sp: sp.order)
        ]
        confusable = [
            {
                "name": link.confused_with.name,
                "slug": link.confused_with.slug,
                "discriminator": link.discriminator,
            }
            for link in pattern.confusable_links
        ]
        ctx = {
            "pattern": pattern,
            "subpatterns": subpatterns,
            "confusable": confusable,
        }
    return render_template("tracker/patterns/detail.html", **ctx)
