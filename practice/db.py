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
        # Epic 2: authored cloze card type
        "ALTER TABLE question ADD COLUMN card_type VARCHAR(16) NOT NULL DEFAULT 'standard'",
        "ALTER TABLE question ADD COLUMN cloze_blanks TEXT",
        # Epic 1: card-level SM-2 schedule fields
        "ALTER TABLE question ADD COLUMN schedule_n INTEGER NOT NULL DEFAULT 0",
        "ALTER TABLE question ADD COLUMN schedule_ease REAL NOT NULL DEFAULT 2.5",
        "ALTER TABLE question ADD COLUMN schedule_interval INTEGER NOT NULL DEFAULT 0",
        "ALTER TABLE question ADD COLUMN schedule_next_review VARCHAR(10)",
        "ALTER TABLE question ADD COLUMN schedule_status VARCHAR(16) NOT NULL DEFAULT 'new'",
        "ALTER TABLE question ADD COLUMN schedule_overridden BOOLEAN NOT NULL DEFAULT 0",
        "ALTER TABLE question_attempt ADD COLUMN grade VARCHAR(16) NOT NULL DEFAULT ''",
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
