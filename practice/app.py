from __future__ import annotations

from flask import Flask

from practice.db import init_db, run_migrations


def create_app(db_url: str = "sqlite:///practice.db") -> Flask:
    app = Flask(__name__)
    app.secret_key = "flashcode-dev"

    init_db(db_url)
    run_migrations(db_url)

    from practice.routes.definitions import bp as definitions_bp
    from practice.routes.import_ import bp as import_bp
    from practice.routes.practice import bp as practice_bp
    from practice.routes.stats import bp as stats_bp
    from practice.tracker.routes import bp as tracker_bp

    app.register_blueprint(import_bp)
    app.register_blueprint(practice_bp)
    app.register_blueprint(definitions_bp)
    app.register_blueprint(stats_bp)
    app.register_blueprint(tracker_bp)

    _seed_tracker(db_url)

    return app


def _seed_tracker(db_url: str) -> None:
    """Populate tracker defaults (topic/mistake tags, UMPIRE sections, config) on first run."""
    from practice.db import get_session
    from practice.tracker.domain.config import seed_defaults

    with get_session(db_url) as s:
        seed_defaults(s)
