from __future__ import annotations

from datetime import datetime
from typing import Optional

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


class TopicTag(Base):
    __tablename__ = "tracker_topic_tag"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    name: Mapped[str] = mapped_column(String(100), unique=True, nullable=False)

    problems: Mapped[list["Problem"]] = relationship(
        "Problem", secondary="tracker_problem_topic_tag", back_populates="topic_tags"
    )


class MistakeTag(Base):
    __tablename__ = "tracker_mistake_tag"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    name: Mapped[str] = mapped_column(String(100), unique=True, nullable=False)

    attempts: Mapped[list["Attempt"]] = relationship(
        "Attempt", secondary="tracker_attempt_mistake_tag", back_populates="mistake_tags"
    )


class UmpireSection(Base):
    """An ordered, user-editable section of the UMPIRE framework."""

    __tablename__ = "tracker_umpire_section"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    label: Mapped[str] = mapped_column(String(100), nullable=False)
    input_type: Mapped[str] = mapped_column(String(10), nullable=False, default="text")
    visible: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    order: Mapped[int] = mapped_column(Integer, nullable=False, default=0)

    notes: Mapped[list["AttemptUmpireNote"]] = relationship(
        "AttemptUmpireNote", back_populates="section", cascade="all, delete-orphan"
    )


class TrackerConfig(Base):
    """Singleton row holding app-wide settings. Always id=1."""

    __tablename__ = "tracker_config"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, default=1)
    baseline_easy: Mapped[int] = mapped_column(Integer, nullable=False, default=10)
    baseline_medium: Mapped[int] = mapped_column(Integer, nullable=False, default=25)
    baseline_hard: Mapped[int] = mapped_column(Integer, nullable=False, default=45)
    mastery_threshold_days: Mapped[int] = mapped_column(Integer, nullable=False, default=180)


class Problem(Base):
    __tablename__ = "tracker_problem"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    title: Mapped[str] = mapped_column(String(255), nullable=False)
    number: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    url: Mapped[Optional[str]] = mapped_column(String(512), nullable=True)
    official_difficulty: Mapped[str] = mapped_column(String(16), nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False, default="")
    true_pattern: Mapped[str] = mapped_column(Text, nullable=False, default="")
    optimal_time: Mapped[str] = mapped_column(String(64), nullable=False, default="")
    optimal_space: Mapped[str] = mapped_column(String(64), nullable=False, default="")
    key_insight: Mapped[str] = mapped_column(Text, nullable=False, default="")
    source: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    # SM-2 schedule — computed in Phase 2, initialized to defaults here
    schedule_n: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    schedule_ease: Mapped[float] = mapped_column(Float, nullable=False, default=2.5)
    schedule_interval: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    schedule_next_review: Mapped[Optional[str]] = mapped_column(String(10), nullable=True)
    schedule_status: Mapped[str] = mapped_column(String(16), nullable=False, default="new")
    schedule_overridden: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)

    created_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, default=datetime.utcnow)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime, nullable=False, default=datetime.utcnow, onupdate=datetime.utcnow
    )

    topic_tags: Mapped[list["TopicTag"]] = relationship(
        "TopicTag", secondary="tracker_problem_topic_tag", back_populates="problems"
    )
    attempts: Mapped[list["Attempt"]] = relationship(
        "Attempt",
        back_populates="problem",
        cascade="all, delete-orphan",
        order_by="Attempt.date.desc()",
    )


class Attempt(Base):
    __tablename__ = "tracker_attempt"
    __table_args__ = (UniqueConstraint("problem_id", "date", name="uq_attempt_problem_date"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    problem_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("tracker_problem.id"), nullable=False
    )
    date: Mapped[str] = mapped_column(String(10), nullable=False)
    time_taken_minutes: Mapped[int] = mapped_column(Integer, nullable=False)
    grade: Mapped[str] = mapped_column(String(16), nullable=False, default="")
    hint_used: Mapped[str] = mapped_column(String(16), nullable=False, default="none")
    edge_cases_met: Mapped[str] = mapped_column(String(8), nullable=False, default="all")
    runtime_ideal: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    space_ideal: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    mistake_notes: Mapped[str] = mapped_column(Text, nullable=False, default="")

    created_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, default=datetime.utcnow)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime, nullable=False, default=datetime.utcnow, onupdate=datetime.utcnow
    )

    problem: Mapped["Problem"] = relationship("Problem", back_populates="attempts")
    mistake_tags: Mapped[list["MistakeTag"]] = relationship(
        "MistakeTag", secondary="tracker_attempt_mistake_tag", back_populates="attempts"
    )
    umpire_notes: Mapped[list["AttemptUmpireNote"]] = relationship(
        "AttemptUmpireNote", back_populates="attempt", cascade="all, delete-orphan"
    )


class ProblemTopicTag(Base):
    __tablename__ = "tracker_problem_topic_tag"

    problem_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("tracker_problem.id"), primary_key=True
    )
    topic_tag_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("tracker_topic_tag.id"), primary_key=True
    )


class AttemptMistakeTag(Base):
    __tablename__ = "tracker_attempt_mistake_tag"

    attempt_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("tracker_attempt.id"), primary_key=True
    )
    mistake_tag_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("tracker_mistake_tag.id"), primary_key=True
    )


class AttemptUmpireNote(Base):
    __tablename__ = "tracker_attempt_umpire_note"

    attempt_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("tracker_attempt.id"), primary_key=True
    )
    section_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("tracker_umpire_section.id"), primary_key=True
    )
    content: Mapped[str] = mapped_column(Text, nullable=False, default="")

    attempt: Mapped["Attempt"] = relationship("Attempt", back_populates="umpire_notes")
    section: Mapped["UmpireSection"] = relationship("UmpireSection", back_populates="notes")
