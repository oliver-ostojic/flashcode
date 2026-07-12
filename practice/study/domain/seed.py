"""First-run seed data for the Study dashboard — mirrors the design handoff's example content."""

from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session

from practice.study.models import (
    BehavioralAnswer,
    BehavioralQuestion,
    StudyBook,
    StudyProject,
    StudyTask,
)

_BOOKS = [
    {"title": "Cracking the Coding Interview", "author": "Gayle Laakmann McDowell", "total_pages": 708, "current_page": 214},
    {"title": "Designing Data-Intensive Applications", "author": "Martin Kleppmann", "total_pages": 590, "current_page": 132},
    {"title": "System Design Interview, Vol. 1", "author": "Alex Xu", "total_pages": 322, "current_page": 288},
]

_TASKS = ["Code review"]

_PROJECTS = ["Portfolio site"]

_BEHAVIORAL = [
    {
        "question": "Tell me about a time you had a conflict with a teammate.",
        "category": "Conflict",
        "answers": [
            {
                "note": "clear STAR, ends on a lasting change",
                "text": (
                    "On a checkout-service rewrite, a senior engineer and I disagreed on "
                    "adopting a new message queue, and it was blocking the sprint. I set up a "
                    "30-minute call, wrote both options as a one-page trade-off doc, and "
                    "proposed a small spike to test his latency concern directly. The spike "
                    "showed the queue held up under our load, so we shipped it — and I now "
                    "write a short trade-off doc before big decisions, which the team adopted "
                    "as a habit."
                ),
            },
            {
                "note": "shorter version, leads with the outcome",
                "text": (
                    "A teammate and I were stuck on whether to refactor now or ship first. "
                    "Rather than argue in Slack, I proposed we timebox a two-day spike so the "
                    "decision was based on data, not opinions. The spike made the trade-off "
                    "obvious, we shipped on schedule, and the teammate later said the neutral "
                    "framing was what made it work."
                ),
            },
        ],
    },
    {
        "question": "Tell me about a time you failed.",
        "category": "Failure",
        "answers": [
            {
                "note": "owns it, shows the fix generalized",
                "text": (
                    "I owned a data migration and estimated two weeks without accounting for a "
                    "legacy record format, so it slipped ten days and delayed a partner launch. "
                    "I flagged the slip to my manager early, cut scope to the critical tables, "
                    "and wrote a migration runbook so the rest could ship safely. Afterward I "
                    "started adding an explicit risk column to estimates, and my next three "
                    "projects landed on time."
                ),
            },
        ],
    },
    {
        "question": "Describe a project you are most proud of.",
        "category": "Project",
        "answers": [
            {
                "note": "scoped small, measured real impact",
                "text": (
                    "I built an internal triage tool because on-call engineers spent about 20 "
                    "minutes per alert hunting through logs. I prototyped a one-click context "
                    "page, validated it with three on-call folks, then shipped it behind a "
                    "flag. Median triage time dropped under five minutes and adoption hit 90% "
                    "within a month — I am proud because I kept it small and proved the impact "
                    "with numbers."
                ),
            },
        ],
    },
]


def seed_study(s: Session) -> None:
    """Populate example books/tasks/projects/behavioral questions on first run. Idempotent."""
    if s.execute(select(StudyBook)).first() is None:
        for i, b in enumerate(_BOOKS):
            s.add(StudyBook(**b, order=i))

    if s.execute(select(StudyTask)).first() is None:
        for i, name in enumerate(_TASKS):
            s.add(StudyTask(name=name, order=i))

    if s.execute(select(StudyProject)).first() is None:
        for i, name in enumerate(_PROJECTS):
            s.add(StudyProject(name=name, order=i))

    if s.execute(select(BehavioralQuestion)).first() is None:
        for i, q in enumerate(_BEHAVIORAL):
            question = BehavioralQuestion(question=q["question"], category=q["category"], order=i)
            s.add(question)
            s.flush()
            for j, a in enumerate(q["answers"]):
                s.add(BehavioralAnswer(question_id=question.id, note=a["note"], text=a["text"], order=j))
