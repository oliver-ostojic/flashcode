"""SQLAlchemy models for the Study dashboard (books, tasks, projects, behavioral Q&A).

No business logic here — see practice/study/domain/ for that.
"""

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


class StudyBook(Base):
    __tablename__ = "study_book"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    title: Mapped[str] = mapped_column(String(255), nullable=False)
    author: Mapped[str] = mapped_column(String(255), nullable=False, default="")
    total_pages: Mapped[int] = mapped_column(Integer, nullable=False)
    current_page: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    order: Mapped[int] = mapped_column(Integer, nullable=False, default=0)


class StudyTask(Base):
    __tablename__ = "study_task"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    order: Mapped[int] = mapped_column(Integer, nullable=False, default=0)

    checkins: Mapped[list["StudyTaskCheckin"]] = relationship(
        "StudyTaskCheckin", back_populates="task", cascade="all, delete-orphan"
    )


class StudyTaskCheckin(Base):
    __tablename__ = "study_task_checkin"
    __table_args__ = (UniqueConstraint("task_id", "date", name="uq_task_checkin_date"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    task_id: Mapped[int] = mapped_column(Integer, ForeignKey("study_task.id"), nullable=False)
    date: Mapped[str] = mapped_column(String(10), nullable=False)

    task: Mapped["StudyTask"] = relationship("StudyTask", back_populates="checkins")


class StudyProject(Base):
    __tablename__ = "study_project"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    order: Mapped[int] = mapped_column(Integer, nullable=False, default=0)

    checkins: Mapped[list["StudyProjectCheckin"]] = relationship(
        "StudyProjectCheckin", back_populates="project", cascade="all, delete-orphan"
    )


class StudyProjectCheckin(Base):
    __tablename__ = "study_project_checkin"
    __table_args__ = (UniqueConstraint("project_id", "date", name="uq_project_checkin_date"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    project_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("study_project.id"), nullable=False
    )
    date: Mapped[str] = mapped_column(String(10), nullable=False)

    project: Mapped["StudyProject"] = relationship("StudyProject", back_populates="checkins")


class BehavioralQuestion(Base):
    __tablename__ = "study_behavioral_question"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    question: Mapped[str] = mapped_column(Text, nullable=False)
    category: Mapped[str] = mapped_column(String(32), nullable=False)
    last_answered_date: Mapped[Optional[str]] = mapped_column(String(10), nullable=True)
    mine: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    order: Mapped[int] = mapped_column(Integer, nullable=False, default=0)

    answers: Mapped[list["BehavioralAnswer"]] = relationship(
        "BehavioralAnswer",
        back_populates="question",
        cascade="all, delete-orphan",
        order_by="BehavioralAnswer.order",
    )


class BehavioralAnswer(Base):
    __tablename__ = "study_behavioral_answer"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    question_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("study_behavioral_question.id"), nullable=False
    )
    note: Mapped[str] = mapped_column(String(255), nullable=False, default="")
    text: Mapped[str] = mapped_column(Text, nullable=False)
    order: Mapped[int] = mapped_column(Integer, nullable=False, default=0)

    question: Mapped["BehavioralQuestion"] = relationship(
        "BehavioralQuestion", back_populates="answers"
    )


class StudyClock(Base):
    """Singleton row (id=1) tracking the job-prep punch clock's live state."""

    __tablename__ = "study_clock"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, default=1)
    running: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    start_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)


class StudyDayLog(Base):
    """Persisted daily snapshot driving the Week/Month/Year views."""

    __tablename__ = "study_day_log"

    date: Mapped[str] = mapped_column(String(10), primary_key=True)
    pct: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    minutes: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
