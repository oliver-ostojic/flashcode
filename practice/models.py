from __future__ import annotations

from datetime import datetime
from typing import List, Optional

from sqlalchemy import (
    Boolean,
    DateTime,
    Float,
    ForeignKey,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from practice.db import Base


class Topic(Base):
    __tablename__ = "topic"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    name: Mapped[str] = mapped_column(String(255), unique=True, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime, nullable=False, default=datetime.utcnow
    )

    questions: Mapped[List["Question"]] = relationship(
        "Question", back_populates="topic", cascade="all, delete-orphan"
    )
    session_links: Mapped[List["SessionTopic"]] = relationship(
        "SessionTopic", back_populates="topic", cascade="all, delete-orphan"
    )


class Question(Base):
    __tablename__ = "question"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    topic_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("topic.id"), nullable=False
    )
    prompt: Mapped[str] = mapped_column(Text, nullable=False)
    answer: Mapped[str] = mapped_column(Text, nullable=False)
    # "standard" = normal free-text; "cloze" = authored fill-blanks
    card_type: Mapped[str] = mapped_column(String(16), nullable=False, default="standard")
    # JSON list of blankable token indices, e.g. "[3,7,11]". Only set when card_type="cloze".
    cloze_blanks: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime, nullable=False, default=datetime.utcnow
    )

    # SM-2 schedule fields — defaults represent "never scheduled" state
    schedule_n: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    schedule_ease: Mapped[float] = mapped_column(Float, nullable=False, default=2.5)
    schedule_interval: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    schedule_next_review: Mapped[Optional[str]] = mapped_column(String(10), nullable=True)
    schedule_status: Mapped[str] = mapped_column(String(16), nullable=False, default="new")
    schedule_overridden: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)

    topic: Mapped["Topic"] = relationship("Topic", back_populates="questions")
    attempts: Mapped[List["QuestionAttempt"]] = relationship(
        "QuestionAttempt", back_populates="question", cascade="all, delete-orphan"
    )
    card_tags: Mapped[List["CardTag"]] = relationship(
        "CardTag", secondary="question_card_tag", back_populates="questions"
    )


class PracticeSession(Base):
    __tablename__ = "practice_session"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    started_at: Mapped[datetime] = mapped_column(
        DateTime, nullable=False, default=datetime.utcnow
    )
    ended_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
    total_seconds: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    mode: Mapped[str] = mapped_column(String(32), nullable=False)
    missed_mode: Mapped[Optional[str]] = mapped_column(String(32), nullable=True)
    # Queue persistence for session resume
    queue_json: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    queue_pos: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    practice_style: Mapped[Optional[str]] = mapped_column(String(16), nullable=True)
    fill_pct: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)

    topic_links: Mapped[List["SessionTopic"]] = relationship(
        "SessionTopic", back_populates="session", cascade="all, delete-orphan"
    )
    attempts: Mapped[List["QuestionAttempt"]] = relationship(
        "QuestionAttempt", back_populates="session", cascade="all, delete-orphan"
    )


class SessionTopic(Base):
    __tablename__ = "session_topic"
    __table_args__ = (UniqueConstraint("session_id", "topic_id"),)

    session_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("practice_session.id"), primary_key=True
    )
    topic_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("topic.id"), primary_key=True
    )

    session: Mapped["PracticeSession"] = relationship(
        "PracticeSession", back_populates="topic_links"
    )
    topic: Mapped["Topic"] = relationship("Topic", back_populates="session_links")


class Definition(Base):
    __tablename__ = "definition"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    term: Mapped[str] = mapped_column(String(255), unique=True, nullable=False)
    body: Mapped[str] = mapped_column(Text, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime, nullable=False, default=datetime.utcnow
    )


class LearnSessionProgress(Base):
    """Tracks wrong-answer counts per question within an in-progress learn session.

    Written on every wrong answer and deleted on mastery so the table stays lean.
    Used to restore learn_attempts into the Flask session after a browser close/resume.
    """

    __tablename__ = "learn_session_progress"

    session_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("practice_session.id"), primary_key=True
    )
    question_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("question.id"), primary_key=True
    )
    wrong_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)

    session: Mapped["PracticeSession"] = relationship("PracticeSession")
    question: Mapped["Question"] = relationship("Question")


class QuestionAttempt(Base):
    __tablename__ = "question_attempt"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    session_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("practice_session.id"), nullable=False
    )
    question_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("question.id"), nullable=False
    )
    was_correct_first_try: Mapped[bool] = mapped_column(Boolean, nullable=False)
    num_attempts: Mapped[int] = mapped_column(Integer, nullable=False)
    time_seconds: Mapped[float] = mapped_column(Float, nullable=False)
    answered_at: Mapped[datetime] = mapped_column(
        DateTime, nullable=False, default=datetime.utcnow
    )
    # SM-2 grade set by self-grade (Again/Hard/Good/Easy) or cloze auto-grade.
    # Empty string means ungraded (pre-Phase-2 attempts).
    grade: Mapped[str] = mapped_column(String(16), nullable=False, default="")

    session: Mapped["PracticeSession"] = relationship(
        "PracticeSession", back_populates="attempts"
    )
    question: Mapped["Question"] = relationship(
        "Question", back_populates="attempts"
    )


class CardTag(Base):
    """Topic tags specific to flashcards (separate from tracker TopicTag)."""

    __tablename__ = "card_tag"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    name: Mapped[str] = mapped_column(String(255), unique=True, nullable=False)

    questions: Mapped[List["Question"]] = relationship(
        "Question", secondary="question_card_tag", back_populates="card_tags"
    )


class QuestionCardTag(Base):
    """Association table linking Question ↔ CardTag."""

    __tablename__ = "question_card_tag"

    question_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("question.id"), primary_key=True
    )
    card_tag_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("card_tag.id"), primary_key=True
    )
