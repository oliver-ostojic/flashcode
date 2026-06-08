"""Pure validation functions — no DB, no Flask, fully unit-testable."""

from __future__ import annotations

from datetime import datetime

VALID_DIFFICULTIES: frozenset[str] = frozenset({"Easy", "Medium", "Hard"})
VALID_HINT_USED: frozenset[str] = frozenset({"none", "syntax", "solution"})
VALID_EDGE_CASES: frozenset[str] = frozenset({"all", "most", "none"})
VALID_INPUT_TYPES: frozenset[str] = frozenset({"text", "code"})


def validate_problem(data: dict) -> list[str]:
    """Return a list of human-readable error strings for problem input."""
    errors: list[str] = []
    if not str(data.get("title", "")).strip():
        errors.append("Title is required.")
    if data.get("official_difficulty") not in VALID_DIFFICULTIES:
        errors.append("Difficulty must be Easy, Medium, or Hard.")
    if data.get("number") is not None:
        try:
            n = int(data["number"])
            if n <= 0:
                errors.append("LeetCode number must be a positive integer.")
        except (ValueError, TypeError):
            errors.append("LeetCode number must be an integer.")
    return errors


def validate_attempt(data: dict) -> list[str]:
    """Return a list of human-readable error strings for attempt input."""
    errors: list[str] = []
    date_str = str(data.get("date", "")).strip()
    if not date_str:
        errors.append("Date is required.")
    else:
        try:
            datetime.strptime(date_str, "%Y-%m-%d")
        except ValueError:
            errors.append("Date must be in YYYY-MM-DD format.")

    try:
        minutes = int(data.get("time_taken_minutes", -1))
        if minutes < 0:
            errors.append("Time taken must be 0 or more minutes.")
    except (ValueError, TypeError):
        errors.append("Time taken must be a whole number of minutes.")

    if data.get("hint_used") not in VALID_HINT_USED:
        errors.append("Hint used must be none, syntax, or solution.")

    if data.get("edge_cases_met") not in VALID_EDGE_CASES:
        errors.append("Edge cases met must be all, most, or none.")

    return errors


def validate_umpire_section(data: dict) -> list[str]:
    """Return a list of error strings for a UMPIRE section input."""
    errors: list[str] = []
    if not str(data.get("label", "")).strip():
        errors.append("Section label is required.")
    if data.get("input_type") not in VALID_INPUT_TYPES:
        errors.append("Input type must be 'text' or 'code'.")
    return errors
