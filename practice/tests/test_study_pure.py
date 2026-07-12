"""Pure-function tests for the Study dashboard: behavioral queue, clock math, rings.

No DB, no Flask — these are the modules CLAUDE.md requires to be zero-setup testable.
"""

from __future__ import annotations

from practice.study.domain.behavioral import (
    CATEGORY_TONE,
    ago_label,
    build_board,
    is_answered_today,
    tone_for,
)
from practice.study.domain.clock import (
    fmt_clock,
    fmt_duration,
    goal_pct,
    live_elapsed_seconds,
    today_seconds,
)
from practice.study.domain.rings import ring_dash, stroke_for
from practice.study.models import BehavioralQuestion


def _q(id_: int, last_answered_date: str | None = None) -> BehavioralQuestion:
    return BehavioralQuestion(id=id_, question=f"Q{id_}", category="Conflict", last_answered_date=last_answered_date)


# ── behavioral.py ────────────────────────────────────────────────────────────


def test_tone_for_known_categories():
    for category, tone in CATEGORY_TONE.items():
        assert tone_for(category) == tone


def test_tone_for_unknown_category_falls_back_to_blue():
    assert tone_for("Nonsense") == "blue"


def test_is_answered_today_compares_exact_date():
    assert is_answered_today(_q(1, "2026-07-08"), "2026-07-08") is True
    assert is_answered_today(_q(1, "2026-07-07"), "2026-07-08") is False
    assert is_answered_today(_q(1, None), "2026-07-08") is False


def test_ago_label_buckets():
    assert ago_label(None, "2026-07-08") == "New"
    assert ago_label("2026-07-08", "2026-07-08") == "Today"
    assert ago_label("2026-07-07", "2026-07-08") == "1d ago"
    assert ago_label("2026-07-03", "2026-07-08") == "5d ago"
    assert ago_label("2026-06-20", "2026-07-08") == "2w ago"


def test_build_board_never_answered_sort_first_and_fill_goal():
    questions = [
        _q(1, "2026-07-01"),  # answered a week ago
        _q(2, None),  # never answered
        _q(3, "2026-07-05"),  # answered 3 days ago
    ]
    board = build_board(questions, today="2026-07-08", goal=2)
    # never-answered (id=2) has priority, then oldest-answered (id=1)
    assert [q.id for q in board.active] == [2, 1]
    assert [q.id for q in board.in_queue] == [3]
    assert board.queue_total == 1
    assert board.solved_today_count == 0
    assert board.remaining_goal == 2  # goal(2) - solved_today(0), independent of due count


def test_build_board_solved_today_excluded_from_active_and_counted():
    questions = [_q(1, "2026-07-08"), _q(2, None)]
    board = build_board(questions, today="2026-07-08", goal=3)
    assert board.solved_today_count == 1
    assert [q.id for q in board.solved_today] == [1]
    # remaining_goal = 3 - 1 solved = 2, but only 1 due question exists
    assert board.remaining_goal == 2
    assert [q.id for q in board.active] == [2]


def test_build_board_queue_display_capped_but_total_is_true_count():
    questions = [_q(i, None) for i in range(1, 8)]  # 7 never-answered, goal=1
    board = build_board(questions, today="2026-07-08", goal=1)
    assert len(board.active) == 1
    assert len(board.in_queue) == 3  # display cap
    assert board.queue_total == 6  # true remaining count (7 - 1 active)


# ── clock.py ─────────────────────────────────────────────────────────────────


def test_fmt_clock_under_and_over_an_hour():
    assert fmt_clock(65) == "01:05"
    assert fmt_clock(3661) == "1:01:01"
    assert fmt_clock(-5) == "00:00"


def test_fmt_duration_under_and_over_an_hour():
    assert fmt_duration(45) == "45m"
    assert fmt_duration(90) == "1h 30m"
    assert fmt_duration(0) == "0m"


def test_today_seconds_not_running_uses_sealed_only():
    from datetime import datetime

    now = datetime(2026, 7, 8, 12, 0, 0)
    assert today_seconds(sealed_minutes=30, running=False, start_at=None, now=now) == 1800


def test_today_seconds_running_adds_live_elapsed():
    from datetime import datetime, timedelta

    start = datetime(2026, 7, 8, 12, 0, 0)
    now = start + timedelta(seconds=90)
    assert today_seconds(sealed_minutes=10, running=True, start_at=start, now=now) == 600 + 90


def test_live_elapsed_seconds_never_negative():
    from datetime import datetime, timedelta

    start = datetime(2026, 7, 8, 12, 0, 0)
    now = start - timedelta(seconds=5)
    assert live_elapsed_seconds(start, now) == 0.0


def test_goal_pct_clamped_0_to_100():
    assert goal_pct(0) == 0
    assert goal_pct(45) == 50.0
    assert goal_pct(1000) == 100.0


# ── rings.py ─────────────────────────────────────────────────────────────────


def test_ring_dash_format():
    assert ring_dash(37) == "37 63"
    assert ring_dash(150) == "100 0"
    assert ring_dash(-10) == "0 100"


def test_stroke_for_buckets():
    assert stroke_for(0) == "var(--hairline)"
    assert stroke_for(50) == "var(--coral)"
    assert stroke_for(100) == "var(--good)"
