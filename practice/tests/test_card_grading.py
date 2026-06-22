"""Tests for practice/scheduling/card_grading.py — pure, no fixtures."""

from __future__ import annotations

import pytest

from practice.scheduling.card_grading import (
    MAX_MISSES_BEFORE_REVEAL,
    NEW_CARDS_PER_DAY_DEFAULT,
    grade_from_attempts,
)


@pytest.mark.parametrize(
    "num_attempts,expected",
    [
        (1, "Easy"),
        (2, "Good"),
        (3, "Hard"),
        (4, "Again"),
        (5, "Again"),
        (10, "Again"),
    ],
)
def test_grade_from_attempts(num_attempts, expected):
    assert grade_from_attempts(num_attempts) == expected


def test_grade_from_attempts_zero_or_negative_treated_as_easy():
    # Defensive: a count below 1 still maps to the best grade.
    assert grade_from_attempts(0) == "Easy"


def test_reveal_threshold_matches_again_boundary():
    # The miss cap should line up with where grading flips to "Again".
    assert grade_from_attempts(MAX_MISSES_BEFORE_REVEAL) == "Again"


def test_new_cards_default_is_unlimited():
    assert NEW_CARDS_PER_DAY_DEFAULT == 0
