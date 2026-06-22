"""CardTag helpers — parse tag strings and attach tags to cards.

Tags are flashcard-specific (CardTag) and created on demand. Names are matched
case-insensitively so "Recursion" and "recursion" resolve to one tag.
"""

from __future__ import annotations

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from practice.models import CardTag, Question


def parse_tag_string(raw: str) -> list[str]:
    """Split a comma-separated tag string into cleaned, de-duplicated names.

    Preserves first-seen order; drops blanks and case-insensitive duplicates.
    """
    seen: set[str] = set()
    names: list[str] = []
    for chunk in raw.split(","):
        name = chunk.strip()
        if not name:
            continue
        key = name.lower()
        if key in seen:
            continue
        seen.add(key)
        names.append(name)
    return names


def get_or_create_tag(s: Session, name: str) -> CardTag:
    """Return the CardTag with this name (case-insensitive), creating it if absent."""
    existing = s.execute(
        select(CardTag).where(func.lower(CardTag.name) == name.lower())
    ).scalar_one_or_none()
    if existing:
        return existing
    tag = CardTag(name=name)
    s.add(tag)
    s.flush()
    return tag


def set_card_tags(s: Session, question: Question, names: list[str]) -> None:
    """Replace a card's tags with the given names (creating tags as needed)."""
    question.card_tags = [get_or_create_tag(s, n) for n in names]
