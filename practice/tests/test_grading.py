"""Tests for compute_grade() in tracker/domain/grading.py.

Scoring recap:
  hint_used   : none → 0, syntax → −1, solution → immediate Failed
  time        : ≤100% baseline → +2, ≤150% → +1, else +0
  edge_cases  : all → +2, most → +1, none → +0
  runtime_ideal: +1 if True
  space_ideal  : +1 if True
  thresholds  : score ≤1 → Failed, 2–3 → Hard, 4–5 → Good, 6 → Easy
"""

from __future__ import annotations

import pytest

from practice.tracker.domain.grading import compute_grade

BASELINES = {"Easy": 10, "Medium": 25, "Hard": 45}


def grade(
    *,
    hint: str = "none",
    minutes: int = 20,
    difficulty: str = "Medium",
    edges: str = "all",
    runtime: bool = True,
    space: bool = True,
) -> str:
    return compute_grade(hint, minutes, difficulty, BASELINES, edges, runtime, space)


# ── Solution hint → always Failed ─────────────────────────────────────────────

def test_solution_hint_is_always_failed_regardless_of_everything_else():
    result = grade(hint="solution", minutes=1, edges="all", runtime=True, space=True)
    assert result == "Failed"


def test_solution_hint_ignores_fast_time_and_all_edges():
    assert grade(hint="solution", minutes=5, difficulty="Medium", edges="all") == "Failed"


# ── Perfect attempts ───────────────────────────────────────────────────────────

@pytest.mark.parametrize("difficulty,fast_minutes", [
    ("Easy", 5),     # 5/10 = 50% → threshold, borderline fast
    ("Medium", 12),  # 12/25 = 48% → fast
    ("Hard", 22),    # 22/45 = 48% → fast
])
def test_perfect_no_hint_fast_all_edges_both_ideal_is_easy(difficulty, fast_minutes):
    # score: 0 + 2 + 2 + 1 + 1 = 6 → Easy
    result = grade(hint="none", minutes=fast_minutes, difficulty=difficulty,
                   edges="all", runtime=True, space=True)
    assert result == "Easy"


def test_no_hint_fast_all_edges_no_ideal_is_good():
    # score: 0 + 2 + 2 + 0 + 0 = 4 → Good
    assert grade(hint="none", minutes=10, difficulty="Medium",
                 edges="all", runtime=False, space=False) == "Good"


# ── Syntax hint caps at Good ───────────────────────────────────────────────────

def test_syntax_hint_perfect_otherwise_is_good_not_easy():
    # score: −1 + 2 + 2 + 1 + 1 = 5 → Good (Easy requires 6)
    assert grade(hint="syntax", minutes=10, difficulty="Medium",
                 edges="all", runtime=True, space=True) == "Good"


def test_syntax_hint_normal_time_all_edges_both_ideal_is_good():
    # score: −1 + 1 + 2 + 1 + 1 = 4 → Good
    assert grade(hint="syntax", minutes=20, difficulty="Medium",
                 edges="all", runtime=True, space=True) == "Good"


def test_syntax_hint_slow_all_edges_both_ideal_is_good():
    # 35/25 = 1.4 → ≤150% → +1; score: −1 + 1 + 2 + 1 + 1 = 4 → Good
    assert grade(hint="syntax", minutes=35, difficulty="Medium",
                 edges="all", runtime=True, space=True) == "Good"


def test_syntax_hint_normal_most_edges_no_ideal_is_hard():
    # 20/25 = 0.8 → ≤100% → +2; score: −1 + 2 + 1 + 0 + 0 = 2 → Hard
    assert grade(hint="syntax", minutes=20, difficulty="Medium",
                 edges="most", runtime=False, space=False) == "Hard"


# ── Time scoring ───────────────────────────────────────────────────────────────

def test_time_under_50pct_baseline_earns_two_time_points():
    # 12/25 = 0.48 → fast (+2); edges=none, no ideal → score = 0+2+0+0+0 = 2 → Hard
    assert grade(hint="none", minutes=12, difficulty="Medium",
                 edges="none", runtime=False, space=False) == "Hard"


def test_time_at_baseline_earns_two_time_points():
    # 25/25 = 1.0 → ≤100% → +2; edges=all, both ideal → score = 0+2+2+1+1 = 6 → Easy
    assert grade(hint="none", minutes=25, difficulty="Medium",
                 edges="all", runtime=True, space=True) == "Easy"


def test_time_at_120pct_baseline_earns_normal_points():
    # 30/25 = 1.2 exactly → ≤ 1.2 → +1
    assert grade(hint="none", minutes=30, difficulty="Medium",
                 edges="all", runtime=True, space=True) == "Good"  # 0+1+2+1+1=5


def test_time_over_120pct_earns_zero_time_points():
    # 31/25 = 1.24 → slow (+0); all edges + both ideal → score = 0+0+2+1+1 = 4 → Good
    assert grade(hint="none", minutes=31, difficulty="Medium",
                 edges="all", runtime=True, space=True) == "Good"


def test_very_slow_with_all_edges_no_ideal_is_hard():
    # 60/25 = 2.4 → slow (+0); edges=all (+2); no ideal → score = 0+0+2+0+0 = 2 → Hard
    assert grade(hint="none", minutes=60, difficulty="Medium",
                 edges="all", runtime=False, space=False) == "Hard"


# ── Edge case scoring ──────────────────────────────────────────────────────────

def test_missed_all_edge_cases_and_slow_time_is_failed():
    # score: 0 + 0 + 0 + 0 + 0 = 0 → Failed
    assert grade(hint="none", minutes=60, difficulty="Medium",
                 edges="none", runtime=False, space=False) == "Failed"


def test_most_edges_with_fast_time_no_ideal_is_hard():
    # score: 0 + 2 + 1 + 0 + 0 = 3 → Hard
    assert grade(hint="none", minutes=10, difficulty="Medium",
                 edges="most", runtime=False, space=False) == "Hard"


def test_most_edges_with_fast_time_one_ideal_is_good():
    # score: 0 + 2 + 1 + 1 + 0 = 4 → Good
    assert grade(hint="none", minutes=10, difficulty="Medium",
                 edges="most", runtime=True, space=False) == "Good"


# ── Complexity scoring ─────────────────────────────────────────────────────────

def test_runtime_ideal_adds_one_point():
    # 20/25 = 0.8 → +2; edges=most → base: 0+2+1+0+0 = 3 → Hard; with runtime: 4 → Good
    without = grade(hint="none", minutes=20, difficulty="Medium",
                    edges="most", runtime=False, space=False)
    with_runtime = grade(hint="none", minutes=20, difficulty="Medium",
                         edges="most", runtime=True, space=False)
    assert without == "Hard"
    assert with_runtime == "Good"


def test_space_ideal_adds_one_point():
    # 20/25 = 0.8 → +2; edges=most → base: 0+2+1+0+0 = 3 → Hard; with space: 4 → Good
    without = grade(hint="none", minutes=20, difficulty="Medium",
                    edges="most", runtime=False, space=False)
    with_space = grade(hint="none", minutes=20, difficulty="Medium",
                       edges="most", runtime=False, space=True)
    assert without == "Hard"
    assert with_space == "Good"


# ── Grade boundary table ───────────────────────────────────────────────────────

@pytest.mark.parametrize("hint,minutes,edges,runtime,space,expected", [
    # score 0 → Failed
    ("none",   60, "none", False, False, "Failed"),
    # score 1 → Failed (just over the Failed boundary)
    ("none",   60, "none", True,  False, "Failed"),
    # score 2 → Hard
    ("none",   12, "none", False, False, "Hard"),
    # score 3 → Hard
    ("none",   12, "none", True,  False, "Hard"),
    # score 4 → Good
    ("none",   12, "none", True,  True,  "Good"),
    # score 5 → Good
    ("none",   12, "most", True,  True,  "Good"),
    # score 6 → Easy
    ("none",   12, "all",  True,  True,  "Easy"),
    # syntax penalty: score 5 (would be Easy without penalty) → Good
    ("syntax", 12, "all",  True,  True,  "Good"),
    # solution → always Failed
    ("solution", 1, "all", True,  True,  "Failed"),
])
def test_grade_boundary_table(hint, minutes, edges, runtime, space, expected):
    result = grade(hint=hint, minutes=minutes, difficulty="Medium",
                   edges=edges, runtime=runtime, space=space)
    assert result == expected, (
        f"hint={hint!r} minutes={minutes} edges={edges!r} "
        f"runtime={runtime} space={space} → expected {expected!r}, got {result!r}"
    )
