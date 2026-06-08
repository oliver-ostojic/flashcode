from __future__ import annotations

from sqlalchemy import create_engine, text
from sqlalchemy.orm import DeclarativeBase, Session
from sqlalchemy.pool import StaticPool

_engine = None


class Base(DeclarativeBase):
    pass


def get_engine(db_url: str = "sqlite:///practice.db"):
    global _engine
    if _engine is None:
        if ":memory:" in db_url:
            _engine = create_engine(
                db_url,
                connect_args={"check_same_thread": False},
                poolclass=StaticPool,
                echo=False,
            )
        else:
            _engine = create_engine(db_url, echo=False)
    return _engine


def init_db(db_url: str = "sqlite:///practice.db") -> None:
    from practice import models  # noqa: F401 — registers practice models with Base
    from practice.tracker import models as tracker_models  # noqa: F401 — registers tracker models

    engine = get_engine(db_url)
    Base.metadata.create_all(engine)


def run_migrations(db_url: str = "sqlite:///practice.db") -> None:
    """Add new columns to existing tables without dropping data."""
    engine = get_engine(db_url)
    new_columns = [
        "ALTER TABLE practice_session ADD COLUMN queue_json TEXT",
        "ALTER TABLE practice_session ADD COLUMN queue_pos INTEGER DEFAULT 0",
        "ALTER TABLE practice_session ADD COLUMN practice_style VARCHAR(16)",
        "ALTER TABLE practice_session ADD COLUMN fill_pct INTEGER",
        "ALTER TABLE tracker_problem ADD COLUMN schedule_overridden BOOLEAN NOT NULL DEFAULT 0",
    ]
    with engine.connect() as conn:
        for sql in new_columns:
            try:
                conn.execute(text(sql))
                conn.commit()
            except Exception:
                pass  # column already exists


def get_session(db_url: str = "sqlite:///practice.db") -> Session:
    return Session(get_engine(db_url))
