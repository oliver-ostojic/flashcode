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
    from practice.study import models as study_models  # noqa: F401 — registers study models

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
        "ALTER TABLE tracker_config ADD COLUMN goal_easy INTEGER NOT NULL DEFAULT 60",
        "ALTER TABLE tracker_config ADD COLUMN goal_medium INTEGER NOT NULL DEFAULT 140",
        "ALTER TABLE tracker_config ADD COLUMN goal_hard INTEGER NOT NULL DEFAULT 50",
        "ALTER TABLE tracker_topic_tag ADD COLUMN color_category VARCHAR(16) NOT NULL DEFAULT 'coral'",
        "ALTER TABLE tracker_attempt ADD COLUMN syntax_hint_used BOOLEAN NOT NULL DEFAULT 0",
        "ALTER TABLE tracker_attempt ADD COLUMN solution_hint_used BOOLEAN NOT NULL DEFAULT 0",
        "ALTER TABLE tracker_attempt ADD COLUMN runtime_complexity VARCHAR(32)",
        "ALTER TABLE tracker_attempt ADD COLUMN space_complexity VARCHAR(32)",
        "ALTER TABLE tracker_solution ADD COLUMN kind VARCHAR(32)",
        # Settings: SM-2 algorithm parameters
        "ALTER TABLE tracker_config ADD COLUMN sm2_start_ease REAL NOT NULL DEFAULT 2.5",
        "ALTER TABLE tracker_config ADD COLUMN sm2_min_ease REAL NOT NULL DEFAULT 1.3",
        "ALTER TABLE tracker_config ADD COLUMN sm2_easy_bonus REAL NOT NULL DEFAULT 1.3",
        "ALTER TABLE tracker_config ADD COLUMN sm2_first_interval INTEGER NOT NULL DEFAULT 1",
        "ALTER TABLE tracker_config ADD COLUMN sm2_second_interval INTEGER NOT NULL DEFAULT 6",
        "ALTER TABLE tracker_config ADD COLUMN sm2_interval_mod REAL NOT NULL DEFAULT 1.0",
    ]
    with engine.connect() as conn:
        for sql in new_columns:
            try:
                conn.execute(text(sql))
                conn.commit()
            except Exception:
                pass  # column already exists
        # Migrate existing hint_used string values to the new boolean columns
        conn.execute(text(
            "UPDATE tracker_attempt SET syntax_hint_used = 1 "
            "WHERE hint_used = 'syntax' AND syntax_hint_used = 0"
        ))
        conn.execute(text(
            "UPDATE tracker_attempt SET solution_hint_used = 1 "
            "WHERE hint_used = 'solution' AND solution_hint_used = 0"
        ))
        conn.commit()


def get_session(db_url: str = "sqlite:///practice.db") -> Session:
    return Session(get_engine(db_url))
