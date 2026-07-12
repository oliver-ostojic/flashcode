from __future__ import annotations

from flask import Blueprint, redirect, url_for

bp = Blueprint("stats", __name__, url_prefix="/stats")


@bp.route("/")
def stats():
    """Redirect to the Problems page's Progress tab. Old stats logic removed; will be rebuilt later."""
    return redirect(url_for("tracker.index", tab="progress"), code=301)
