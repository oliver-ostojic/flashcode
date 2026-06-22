"""Grade computation — pure function, no I/O."""

from __future__ import annotations

# SM-2 quality values per grade.
# Only Failed (q=2) is below the passing threshold, so only Failed resets interval.
GRADE_TO_QUALITY: dict[str, int] = {
    "Failed": 2,
    "Hard": 3,
    "Good": 4,
    "Easy": 5,
}

_EDGE_POINTS: dict[str, int] = {"all": 2, "most": 1, "none": 0}
_TIME_FAST_RATIO = 1.0   # ≤ 100% of baseline → 2 time points
_TIME_GOOD_RATIO = 1.5   # ≤ 150% of baseline → 1 time point; else 0


def compute_grade(
    syntax_hint_used: bool,
    solution_hint_used: bool,
    time_taken_minutes: int,
    official_difficulty: str,
    baselines: dict[str, int],
    edge_cases_met: str,
    runtime_ideal: bool,
    space_ideal: bool,
) -> str:
    """Compute a grade from attempt data. Pure function — no side effects.

    Scoring (max 6 points):
      solution hint : True → immediate Failed (hard rule)
      syntax hint   : True → −1 penalty
      time          : ≤100% baseline → +2, ≤150% → +1, else +0
      edge cases    : all → +2, most → +1, none → +0
      runtime ideal : yes → +1
      space ideal   : yes → +1

    Grade thresholds: ≤1 → Failed, 2–3 → Hard, 4–5 → Good, 6 → Easy.
    Both hints can be independently checked; solution_hint_used takes priority.
    """
    if solution_hint_used:
        return "Failed"

    score = -1 if syntax_hint_used else 0

    baseline = baselines.get(official_difficulty, 0)
    if baseline > 0:
        ratio = time_taken_minutes / baseline
        if ratio <= _TIME_FAST_RATIO:
            score += 2
        elif ratio <= _TIME_GOOD_RATIO:
            score += 1

    score += _EDGE_POINTS[edge_cases_met]
    score += 1 if runtime_ideal else 0
    score += 1 if space_ideal else 0

    if score <= 1:
        return "Failed"
    if score <= 3:
        return "Hard"
    if score <= 5:
        return "Good"
    return "Easy"
