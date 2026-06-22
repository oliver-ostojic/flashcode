"""Pattern CRUD and queries — read-only for now (step 3).

All functions take an active Session and return plain model objects or
lightweight dicts; no Flask imports, no I/O besides SQLAlchemy.
"""

from __future__ import annotations

from dataclasses import dataclass

from sqlalchemy import func, select
from sqlalchemy.orm import Session, selectinload

from practice.tracker.models import Pattern, Problem, Subpattern


@dataclass
class PatternCard:
    """Summary row used on the index page."""

    id: int
    name: str
    slug: str
    one_liner: str
    total_problems: int
    mastered_problems: int

    @property
    def mastered_fraction(self) -> str:
        return f"{self.mastered_problems}/{self.total_problems}"

    @property
    def progress_pct(self) -> int:
        if self.total_problems == 0:
            return 0
        return round(self.mastered_problems / self.total_problems * 100)

    @property
    def progress_pct_str(self) -> str:
        return f"{self.progress_pct}%"


def list_patterns(s: Session) -> list[PatternCard]:
    """Return all patterns ordered by `order`, with problem/mastered counts."""
    patterns = s.execute(
        select(Pattern)
        .options(selectinload(Pattern.subpatterns).selectinload(Subpattern.problems))
        .order_by(Pattern.order, Pattern.name)
    ).scalars().all()

    cards: list[PatternCard] = []
    for p in patterns:
        problems: set[int] = set()
        mastered: set[int] = set()
        for sp in p.subpatterns:
            for prob in sp.problems:
                problems.add(prob.id)
                if prob.schedule_status == "mastered":
                    mastered.add(prob.id)
        cards.append(PatternCard(
            id=p.id,
            name=p.name,
            slug=p.slug,
            one_liner=p.one_liner,
            total_problems=len(problems),
            mastered_problems=len(mastered),
        ))
    return cards


def get_pattern_by_slug(s: Session, slug: str) -> Pattern | None:
    """Return a Pattern with subpatterns + problems + confusable links eager-loaded."""
    return s.execute(
        select(Pattern)
        .where(Pattern.slug == slug)
        .options(
            selectinload(Pattern.subpatterns).selectinload(Subpattern.problems),
            selectinload(Pattern.confusable_links),
        )
    ).scalar_one_or_none()


def problem_difficulty_color(difficulty: str) -> str:
    """Return the CSS variable name for a difficulty label."""
    mapping = {
        "easy": "var(--green-text)",
        "medium": "var(--warn)",
        "hard": "var(--err)",
    }
    return mapping.get(difficulty.lower(), "var(--muted)")
