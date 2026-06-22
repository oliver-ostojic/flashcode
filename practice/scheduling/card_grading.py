"""Pure grading helpers — map learn-loop retry counts to SM-2 grades.

No I/O, no ORM. The learn loop records how many fresh-view attempts a card took
to get right (num_attempts = wrong_count + 1); this module turns that count into
the grade vocabulary the card scheduler consumes.
"""

from __future__ import annotations

# After this many fresh-view misses the learn loop reveals the answer and
# records a lapse instead of looping forever.
MAX_MISSES_BEFORE_REVEAL = 4

# Daily cap on new cards introduced into Queue C. 0 means unlimited.
NEW_CARDS_PER_DAY_DEFAULT = 0


def grade_from_attempts(num_attempts: int) -> str:
    """Map the number of tries it took to get a card right to an SM-2 grade.

    1 try → "Easy", 2 → "Good", 3 → "Hard", 4 or more → "Again".

    Args:
        num_attempts: Total fresh-view attempts including the final correct one.

    Returns:
        A grade key understood by card_scheduler.GRADE_TO_QUALITY.
    """
    if num_attempts <= 1:
        return "Easy"
    if num_attempts == 2:
        return "Good"
    if num_attempts == 3:
        return "Hard"
    return "Again"
