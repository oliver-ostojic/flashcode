from __future__ import annotations

from flask import Blueprint, redirect, url_for

bp = Blueprint("stats", __name__, url_prefix="/stats")


@bp.route("/")
def stats():
    """Redirect to the tracker progress page. Old stats logic removed; will be rebuilt later."""
    return redirect(url_for("tracker.progress"), code=301)
