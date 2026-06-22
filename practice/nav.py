"""Global navigation state shared by every page's sidebar.

The sidebar shows live "due" counts for both products (flashcards and the
LeetCode tracker). These counts must be identical on every page, so they are
computed here and injected into all templates via a context processor rather
than passed ad-hoc by individual routes.
"""

from __future__ import annotations

from sqlalchemy.orm import Session

from practice.scheduling.card_selectors import review_queue
from practice.tracker.domain.selectors import due_queue


def nav_due_counts(s: Session, today: str) -> dict[str, int]:
    """Return the due-item counts shown in the global nav sidebar.

    Args:
        s: active database session.
        today: ISO date string; due-ness is evaluated on or before this date.

    Returns:
        Mapping with ``fc_due_count`` (flashcards due) and ``lc_due_count``
        (tracker problems due).
    """
    return {
        "fc_due_count": len(review_queue(s, today)),
        "lc_due_count": len(due_queue(s, today)),
    }
