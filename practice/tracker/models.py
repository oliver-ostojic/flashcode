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
    color_category: Mapped[str] = mapped_column(String(16), nullable=False, default="coral")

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
    baseline_medium: Mapped[int] = mapped_column(Integer, nullable=False, default=20)
    baseline_hard: Mapped[int] = mapped_column(Integer, nullable=False, default=35)
    mastery_threshold_days: Mapped[int] = mapped_column(Integer, nullable=False, default=90)
    goal_easy: Mapped[int] = mapped_column(Integer, nullable=False, default=60)
    goal_medium: Mapped[int] = mapped_column(Integer, nullable=False, default=140)
    goal_hard: Mapped[int] = mapped_column(Integer, nullable=False, default=50)
    # SM-2 algorithm parameters
    sm2_start_ease: Mapped[float] = mapped_column(Float, nullable=False, default=2.50)
    sm2_min_ease: Mapped[float] = mapped_column(Float, nullable=False, default=1.30)
    sm2_easy_bonus: Mapped[float] = mapped_column(Float, nullable=False, default=1.30)
    sm2_first_interval: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    sm2_second_interval: Mapped[int] = mapped_column(Integer, nullable=False, default=6)
    sm2_interval_mod: Mapped[float] = mapped_column(Float, nullable=False, default=1.00)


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
    subpatterns: Mapped[list["Subpattern"]] = relationship(
        "Subpattern", secondary="tracker_subpattern_problem", back_populates="problems"
    )
    solutions: Mapped[list["Solution"]] = relationship(
        "Solution",
        back_populates="problem",
        cascade="all, delete-orphan",
        order_by="Solution.is_primary.desc(), Solution.order",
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
    syntax_hint_used: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    solution_hint_used: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    edge_cases_met: Mapped[str] = mapped_column(String(8), nullable=False, default="all")
    runtime_ideal: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    space_ideal: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    mistake_notes: Mapped[str] = mapped_column(Text, nullable=False, default="")
    runtime_complexity: Mapped[Optional[str]] = mapped_column(String(32), nullable=True)
    space_complexity: Mapped[Optional[str]] = mapped_column(String(32), nullable=True)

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


class Pattern(Base):
    """A top-level algorithmic pattern cheatsheet (e.g. Backtracking).

    The cheatsheet body lives as markdown text columns; structured cross-links
    (subpatterns, confusable patterns) are separate rows. See patterns_plan.md §4.
    """

    __tablename__ = "tracker_pattern"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    name: Mapped[str] = mapped_column(String(100), unique=True, nullable=False)
    slug: Mapped[str] = mapped_column(String(100), unique=True, nullable=False)
    one_liner: Mapped[str] = mapped_column(String(255), nullable=False, default="")
    recognition_cues: Mapped[str] = mapped_column(Text, nullable=False, default="")
    mental_model: Mapped[str] = mapped_column(Text, nullable=False, default="")
    core_idea: Mapped[str] = mapped_column(Text, nullable=False, default="")
    base_template: Mapped[str] = mapped_column(Text, nullable=False, default="")
    techniques: Mapped[str] = mapped_column(Text, nullable=False, default="")
    order: Mapped[int] = mapped_column(Integer, nullable=False, default=0)

    created_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, default=datetime.utcnow)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime, nullable=False, default=datetime.utcnow, onupdate=datetime.utcnow
    )

    subpatterns: Mapped[list["Subpattern"]] = relationship(
        "Subpattern",
        back_populates="pattern",
        cascade="all, delete-orphan",
        order_by="Subpattern.order",
    )
    confusable_links: Mapped[list["PatternConfusable"]] = relationship(
        "PatternConfusable",
        foreign_keys="PatternConfusable.pattern_id",
        back_populates="pattern",
        cascade="all, delete-orphan",
    )


class Subpattern(Base):
    """A variation within a Pattern (e.g. Subsets under Backtracking)."""

    __tablename__ = "tracker_subpattern"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    pattern_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("tracker_pattern.id"), nullable=False
    )
    name: Mapped[str] = mapped_column(String(100), nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False, default="")
    template: Mapped[str] = mapped_column(Text, nullable=False, default="")
    tell: Mapped[str] = mapped_column(String(255), nullable=False, default="")
    record_rule: Mapped[str] = mapped_column(String(255), nullable=False, default="")
    order: Mapped[int] = mapped_column(Integer, nullable=False, default=0)

    pattern: Mapped["Pattern"] = relationship("Pattern", back_populates="subpatterns")
    problems: Mapped[list["Problem"]] = relationship(
        "Problem", secondary="tracker_subpattern_problem", back_populates="subpatterns"
    )
    solutions: Mapped[list["Solution"]] = relationship(
        "Solution", back_populates="subpattern"
    )


class Solution(Base):
    """An optimal (or brute-force) solution for a Problem, with a derivation ladder.

    The ladder (d_* columns) captures *how to re-derive* the solution rather than
    just the final code — the anti-memorization core. See patterns_plan.md §4.
    """

    __tablename__ = "tracker_solution"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    problem_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("tracker_problem.id"), nullable=False
    )
    subpattern_id: Mapped[Optional[int]] = mapped_column(
        Integer, ForeignKey("tracker_subpattern.id"), nullable=True
    )
    kind: Mapped[Optional[str]] = mapped_column(String(32), nullable=True)
    approach_name: Mapped[str] = mapped_column(String(120), nullable=False, default="")
    time_complexity: Mapped[str] = mapped_column(String(64), nullable=False, default="")
    space_complexity: Mapped[str] = mapped_column(String(64), nullable=False, default="")
    code: Mapped[str] = mapped_column(Text, nullable=False, default="")
    is_primary: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    order: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    # Derivation ladder — brute force → bottleneck → insight → pattern link → invariant
    d_bruteforce: Mapped[str] = mapped_column(Text, nullable=False, default="")
    d_bottleneck: Mapped[str] = mapped_column(Text, nullable=False, default="")
    d_insight: Mapped[str] = mapped_column(Text, nullable=False, default="")
    d_pattern_link: Mapped[str] = mapped_column(Text, nullable=False, default="")
    d_invariant: Mapped[str] = mapped_column(Text, nullable=False, default="")

    created_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, default=datetime.utcnow)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime, nullable=False, default=datetime.utcnow, onupdate=datetime.utcnow
    )

    problem: Mapped["Problem"] = relationship("Problem", back_populates="solutions")
    subpattern: Mapped[Optional["Subpattern"]] = relationship(
        "Subpattern", back_populates="solutions"
    )


class SubpatternProblem(Base):
    __tablename__ = "tracker_subpattern_problem"

    subpattern_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("tracker_subpattern.id"), primary_key=True
    )
    problem_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("tracker_problem.id"), primary_key=True
    )


class PatternConfusable(Base):
    """A directed "don't confuse with" link between two patterns, with a discriminator.

    Stored as an association object (not a plain join) because each link carries the
    distinguishing cue. Both directions are stored as separate rows for simple queries.
    """

    __tablename__ = "tracker_pattern_confusable"

    pattern_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("tracker_pattern.id"), primary_key=True
    )
    confused_with_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("tracker_pattern.id"), primary_key=True
    )
    discriminator: Mapped[str] = mapped_column(Text, nullable=False, default="")

    pattern: Mapped["Pattern"] = relationship(
        "Pattern", foreign_keys=[pattern_id], back_populates="confusable_links"
    )
    confused_with: Mapped["Pattern"] = relationship(
        "Pattern", foreign_keys=[confused_with_id]
    )
