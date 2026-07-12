from __future__ import annotations

import re

from flask import Flask
from markupsafe import Markup, escape

from practice.db import init_db, run_migrations


def _render_inline(text: str) -> Markup:
    """Convert `backtick` spans to purple monospace markup; escapes all other HTML."""
    escaped = str(escape(text))
    highlighted = re.sub(
        r"`([^`]+)`",
        r'<span class="text-purple-400 font-mono">\1</span>',
        escaped,
    )
    return Markup(highlighted)


def create_app(db_url: str = "sqlite:///practice.db") -> Flask:
    app = Flask(__name__)
    app.secret_key = "flashcode-dev"

    app.jinja_env.filters["render_inline"] = _render_inline

    from practice.tracker.domain.markdown import render_markdown
    app.jinja_env.filters["markdown"] = render_markdown

    init_db(db_url)
    run_migrations(db_url)

    from practice.routes.definitions import bp as definitions_bp
    from practice.routes.import_ import bp as import_bp
    from practice.routes.practice import bp as practice_bp
    from practice.routes.stats import bp as stats_bp
    from practice.tracker.routes import bp as tracker_bp
    from practice.tracker.patterns_routes import bp as patterns_bp
    from practice.study.routes import bp as study_bp

    app.register_blueprint(import_bp)
    app.register_blueprint(practice_bp)
    app.register_blueprint(definitions_bp)
    app.register_blueprint(stats_bp)
    app.register_blueprint(tracker_bp)
    app.register_blueprint(patterns_bp)
    app.register_blueprint(study_bp)

    _register_nav_counts(app, db_url)

    _seed_tracker(db_url)
    _seed_patterns(db_url)
    _seed_study(db_url)

    return app


def _register_nav_counts(app: Flask, db_url: str) -> None:
    """Inject the sidebar's live due-counts into every template render."""
    from datetime import date as date_type

    from practice.db import get_session
    from practice.nav import nav_due_counts

    @app.context_processor
    def inject_nav_counts() -> dict[str, int]:
        today = str(date_type.today())
        with get_session(db_url) as s:
            return nav_due_counts(s, today)


def _seed_tracker(db_url: str) -> None:
    """Populate tracker defaults (topic/mistake tags, UMPIRE sections, config) on first run."""
    from practice.db import get_session
    from practice.tracker.domain.config import seed_defaults

    with get_session(db_url) as s:
        seed_defaults(s)


def _seed_patterns(db_url: str) -> None:
    """Populate the first Backtracking pattern cheatsheet on first run (idempotent)."""
    from practice.db import get_session
    from practice.tracker.domain.patterns_seed import seed_patterns

    with get_session(db_url) as s:
        seed_patterns(s)
        s.commit()


def _seed_study(db_url: str) -> None:
    """Populate example books/tasks/projects/behavioral questions on first run."""
    from practice.db import get_session
    from practice.study.domain.seed import seed_study

    with get_session(db_url) as s:
        seed_study(s)
        s.commit()
