from __future__ import annotations

from datetime import date as date_type

from flask import Blueprint, flash, redirect, render_template, request, url_for
from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from practice.db import get_session as db_session
from practice.tracker.domain import attempts as attempts_domain
from practice.tracker.domain import config as config_domain
from practice.tracker.domain import problems as problems_domain
from practice.tracker.domain import scheduler as scheduler_domain
from practice.tracker.domain import solutions as solutions_domain
from practice.tracker.domain import stats as stats_domain
from practice.tracker.domain.calendar import build_calendar_month, month_window, visible_months
from practice.scheduling.dates import diff_days
from practice.tracker.domain.selectors import attempt_count, attempts_per_day, due_queue, last_attempted, new_problems, problems_due_on, review_dates_in_window, success_rate
from practice.tracker.models import (
    Attempt,
    MistakeTag,
    Problem,
    Solution,
    TopicTag,
    TrackerConfig,
    UmpireSection,
)

bp = Blueprint("tracker", __name__, url_prefix="/tracker")


# ── Main tracker page ─────────────────────────────────────────────────────────

@bp.route("/")
def index():
    today = str(date_type.today())
    review_limit = request.args.get("reviews", type=int)
    new_limit = request.args.get("new", type=int)
    active_tab = request.args.get("tab", "solve")
    if active_tab not in ("solve", "progress"):
        active_tab = "solve"
    raw_offset = request.args.get("week_offset", 0, type=int)

    with db_session() as s:
        topic_tags = s.execute(select(TopicTag).order_by(TopicTag.name)).scalars().all()

        # ── Review queue ──
        due_problems = due_queue(s, today)
        if review_limit is not None:
            due_problems = due_problems[:review_limit]

        review_rows = _build_review_rows(due_problems, today)

        # ── New queue ──
        new_rows = []
        for p in new_problems(s, limit=new_limit):
            new_rows.append({
                "id": p.id,
                "title": p.title,
                "number": p.number,
                "official_difficulty": p.official_difficulty,
                "attempt_count": 0,
                "days_since_last": None,
            })

        # ── All problems table ──
        all_problems = s.execute(
            select(Problem)
            .options(selectinload(Problem.topic_tags), selectinload(Problem.attempts))
            .order_by(Problem.title)
        ).scalars().all()

        _grade_values = {"Easy": 4, "Good": 3, "Hard": 2, "Again": 1, "Failed": 0}

        all_rows = []
        for p in all_problems:
            last_attempt = p.attempts[0] if p.attempts else None
            grades = [_grade_values[a.grade] for a in p.attempts if a.grade in _grade_values]
            avg = sum(grades) / len(grades) if grades else None
            if avg is None:
                avg_grade_label = None
            elif avg >= 3.5:
                avg_grade_label = "A"
            elif avg >= 2.5:
                avg_grade_label = "B"
            elif avg >= 1.5:
                avg_grade_label = "C"
            else:
                avg_grade_label = "F"
            all_rows.append({
                "id": p.id,
                "title": p.title,
                "number": p.number,
                "official_difficulty": p.official_difficulty,
                "attempt_count": len(p.attempts),
                "last_solved": last_attempt.date if last_attempt else None,
                "tags": [t.name for t in p.topic_tags],
                "avg_grade": avg,
                "avg_grade_label": avg_grade_label,
            })

        # ── Calendar ──
        calendar_data = _build_calendar_data(s, today, today)

        # ── Weekly chart ──
        weekly_bars = _build_weekly_bars(s, today, today)
        weekly_history = _build_weekly_history(s, today, num_weeks=16)

        # ── Progress tab (moved from the former standalone /tracker/progress page) ──
        progress_ctx = _progress_tab_context(s, today, raw_offset)

    today_dt = date_type.today()
    today_label = today_dt.strftime(f"%A, %B %-d, %Y")

    weekly_total = sum(b["count"] for b in weekly_bars)
    weekly_max = max((b["count"] for b in weekly_bars), default=1) or 1

    return render_template(
        "tracker/index.html",
        review_rows=review_rows,
        new_rows=new_rows,
        all_rows=all_rows,
        today=today,
        today_label=today_label,
        selected_date=today,
        selected_label=_date_label(today),
        calendar_months=calendar_data,
        weekly_bars=weekly_bars,
        weekly_total=weekly_total,
        weekly_max=weekly_max,
        weekly_history=weekly_history,
        topic_tags=topic_tags,
        active_tab=active_tab,
        **progress_ctx,
    )


def _progress_tab_context(s: Session, today: str, raw_offset: int) -> dict:
    """Build the Progress tab's context — extracted so index() and the legacy
    /tracker/progress redirect target can both feed the same merged page."""
    config = config_domain.get_config(s)
    goal_easy = config.goal_easy
    goal_medium = config.goal_medium
    goal_hard = config.goal_hard
    week_blocks = stats_domain.get_weekly_stat_blocks(s)
    diff_solved = stats_domain.get_all_diff_stats(s)
    tag_rows = stats_domain.get_all_time_tag_stats(s)
    selected_ref = _selected_week_ref(week_blocks, raw_offset, today)
    progress_weekly_bars = _build_weekly_bars(s, selected_ref, today)

    goal_total = goal_easy + goal_medium + goal_hard
    neet_diff = [
        {"label": diff, "solved": diff_solved.get(diff, 0), "total": total, "color": color}
        for diff, total, color in [
            ("Easy", goal_easy, "#a8e6cf"),
            ("Medium", goal_medium, "#ffd479"),
            ("Hard", goal_hard, "#ff9b8a"),
        ]
    ]
    goal_solved_count = min(sum(d["solved"] for d in neet_diff), goal_total)

    agg_under = sum(r.under_at_count for r in tag_rows)
    agg_over = sum(r.over_count for r in tag_rows)
    agg_total = agg_under + agg_over
    agg_pct = round(agg_under / agg_total * 100) if agg_total else 0

    max_topic_total = max((r.under_at_count + r.over_count for r in tag_rows), default=1) or 1
    tag_rows_enriched = _enrich_tag_rows(tag_rows, max_topic_total)

    weekly_ctx = _compute_weekly_ctx(week_blocks, progress_weekly_bars, raw_offset)

    return dict(
        goal_solved_count=goal_solved_count,
        goal_total=goal_total,
        neet_diff=neet_diff,
        neetcode_range=range(1, goal_total + 1),
        tag_rows_enriched=tag_rows_enriched,
        agg_pct=agg_pct,
        **weekly_ctx,
    )


def _compute_weekly_ctx(week_blocks: list, weekly_bars: list, raw_offset: int) -> dict:
    """Return the template context dict for the weekly section."""
    max_back = max(0, len(week_blocks) - 1)
    week_offset = max(-max_back, min(0, raw_offset))
    week_index = len(week_blocks) - 1 + week_offset

    current_week = week_blocks[week_index] if week_blocks else None
    prev_week_block = week_blocks[week_index - 1] if week_index > 0 else None

    can_go_back = week_offset > -max_back
    can_go_forward = week_offset < 0

    week_range_label = _week_range_str(current_week.week_start, current_week.week_end) if current_week else ""
    prev_week_label = prev_week_block.week_label if prev_week_block else ""

    daily_counts = [b["count"] for b in weekly_bars if not b["is_future"]]
    sparkline_path, sparkline_last_x, sparkline_last_y, sparkline_med_y, sparkline_median = (
        _compute_sparkline(daily_counts)
    )

    if current_week:
        week_on_total = current_week.under_at_count + current_week.over_count
        week_on_pct = round(current_week.under_at_count / week_on_total * 100) if week_on_total else 100
        week_ot_gauge_off = round(100 - 100 * current_week.under_at_count / week_on_total, 1) if week_on_total else 0.0
        week_easy_time = current_week.avg_time_by_difficulty.get("Easy")
        week_med_time = current_week.avg_time_by_difficulty.get("Medium")
        week_hard_time = current_week.avg_time_by_difficulty.get("Hard")
        gm = current_week.grade_mix
        gm_max = max(gm.values(), default=1) or 1
        week_grade_mix = [
            {"fill": fill, "h": f"{round(gm.get(g, 0) / gm_max * 100)}%"}
            for g, fill in [("A", "var(--green-text)"), ("B", "var(--accent-blue)"), ("C", "var(--warn)"), ("F", "var(--err)")]
            if gm.get(g, 0) > 0
        ]
        week_total_graded = sum(gm.values())
        _diff_entries = [
            (week_easy_time, "var(--good)"),
            (week_med_time, "var(--warn)"),
            (week_hard_time, "var(--over)"),
        ]
        _max_time = max((t for t, _ in _diff_entries if t is not None), default=1) or 1
        time_bars = [
            {"h": f"{max(round(t / _max_time * 100), 14)}%", "fill": color} if t
            else {"h": "14%", "fill": "var(--bar-track)"}
            for t, color in _diff_entries
        ]
        if prev_week_block:
            cur_pd = current_week.avg_problems_per_day
            prev_pd = prev_week_block.avg_problems_per_day
            if cur_pd > prev_pd:
                week_per_day_delta, week_per_day_delta_color = "↑", "var(--good)"
            elif cur_pd < prev_pd:
                week_per_day_delta, week_per_day_delta_color = "↓", "var(--over)"
            else:
                week_per_day_delta, week_per_day_delta_color = "", ""
        else:
            week_per_day_delta, week_per_day_delta_color = "", ""
    else:
        week_on_pct = 0
        week_ot_gauge_off = 100.0
        week_easy_time = None
        week_med_time = None
        week_hard_time = None
        week_grade_mix = []
        week_total_graded = 0
        time_bars = [{"h": "14%", "fill": "var(--bar-track)"} for _ in range(3)]
        week_per_day_delta, week_per_day_delta_color = "", ""

    prev_comparison = (
        _build_prev_comparison(current_week, prev_week_block, week_on_pct, week_easy_time)
        if current_week and prev_week_block else []
    )

    return dict(
        current_week=current_week,
        week_range_label=week_range_label,
        wow_weeks=_build_wow_weeks(week_blocks),
        daily_counts=daily_counts,
        sparkline_path=sparkline_path,
        sparkline_last_x=sparkline_last_x,
        sparkline_last_y=sparkline_last_y,
        sparkline_med_y=sparkline_med_y,
        sparkline_median=sparkline_median,
        week_on_pct=week_on_pct,
        week_ot_gauge_off=week_ot_gauge_off,
        week_easy_time=week_easy_time,
        week_med_time=week_med_time,
        week_hard_time=week_hard_time,
        week_grade_mix=week_grade_mix,
        week_total_graded=week_total_graded,
        time_bars=time_bars,
        week_per_day_delta=week_per_day_delta,
        week_per_day_delta_color=week_per_day_delta_color,
        prev_comparison=prev_comparison,
        prev_week_label=prev_week_label,
        week_offset=week_offset,
        can_go_back=can_go_back,
        can_go_forward=can_go_forward,
    )


@bp.route("/progress")
def progress():
    """Legacy URL — Progress is now a tab on the Problems page, not its own page."""
    week_offset = request.args.get("week_offset", type=int)
    kwargs = {"tab": "progress"}
    if week_offset is not None:
        kwargs["week_offset"] = week_offset
    return redirect(url_for("tracker.index", **kwargs), code=301)


@bp.route("/progress/weekly")
def progress_weekly():
    """HTMX partial: weekly stats section only, for in-place navigation."""
    today = str(date_type.today())
    raw_offset = request.args.get("week_offset", 0, type=int)
    with db_session() as s:
        week_blocks = stats_domain.get_weekly_stat_blocks(s)
        selected_ref = _selected_week_ref(week_blocks, raw_offset, today)
        weekly_bars = _build_weekly_bars(s, selected_ref, today)

    weekly_ctx = _compute_weekly_ctx(week_blocks, weekly_bars, raw_offset)
    return render_template("partials/_progress_weekly.html", **weekly_ctx)


@bp.route("/reviews-for-date")
def reviews_for_date():
    date_str = request.args.get("date", "")
    if not _is_valid_date(date_str):
        return "", 400

    today = str(date_type.today())
    with db_session() as s:
        if date_str > today:
            due_problems = problems_due_on(s, date_str)
        else:
            due_problems = due_queue(s, date_str)

    review_rows = _build_review_rows(due_problems, today)
    return render_template(
        "tracker/_review_queue_inner.html",
        review_rows=review_rows,
        selected_label=_date_label(date_str),
    )


# ── Add problem ───────────────────────────────────────────────────────────────

@bp.route("/problem/add", methods=["GET", "POST"])
def add_problem():
    with db_session() as s:
        topic_tags = s.execute(select(TopicTag).order_by(TopicTag.name)).scalars().all()

        if request.method == "GET":
            return render_template(
                "tracker/add_problem.html",
                topic_tags=topic_tags,
                form_data={},
            )

        problem_data = _parse_problem_form(request.form)
        result = problems_domain.create_problem(s, problem_data)
        if not result.ok:
            for msg in result.errors:
                flash(msg, "error")
            return render_template(
                "tracker/add_problem.html",
                topic_tags=topic_tags,
                form_data=request.form,
            )
        new_id, new_title = result.value.id, result.value.title

    flash(f"'{new_title}' added.", "success")
    return redirect(url_for("tracker.view_problem", problem_id=new_id))


# ── Problem detail ────────────────────────────────────────────────────────────

@bp.route("/problem/<int:problem_id>")
def view_problem(problem_id: int):
    with db_session() as s:
        problem = s.execute(
            select(Problem)
            .where(Problem.id == problem_id)
            .options(
                selectinload(Problem.topic_tags),
                selectinload(Problem.attempts).selectinload(Attempt.mistake_tags),
                selectinload(Problem.attempts).selectinload(Attempt.umpire_notes),
                selectinload(Problem.solutions),
            )
        ).scalar_one_or_none()

        if problem is None:
            flash("Problem not found.", "error")
            return redirect(url_for("tracker.index"))

        sections = s.execute(select(UmpireSection).order_by(UmpireSection.order)).scalars().all()
        sections_by_id = {sec.id: sec for sec in sections}
        umpire_map = _build_umpire_map(problem, sections_by_id)
        _grade_values = {"Easy": 4, "Good": 3, "Hard": 2, "Again": 1, "Failed": 0}
        grades = [_grade_values[a.grade] for a in problem.attempts if a.grade in _grade_values]
        avg_grade_value = round(sum(grades) / len(grades), 1) if grades else None
        if avg_grade_value is None:
            avg_grade_label = None
        elif avg_grade_value >= 3.5:
            avg_grade_label = "A"
        elif avg_grade_value >= 2.5:
            avg_grade_label = "B"
        elif avg_grade_value >= 1.5:
            avg_grade_label = "C"
        else:
            avg_grade_label = "F"

        stats = {
            "count": attempt_count(s, problem_id),
            "last": last_attempted(s, problem_id),
            "rate": round(success_rate(s, problem_id) * 100),
            "avg_grade": avg_grade_value,
            "avg_grade_label": avg_grade_label,
        }

        last_solved = problem.attempts[0].date if problem.attempts else None
        next_review_days, next_review_weekday = _compute_next_review_meta(
            problem.schedule_next_review
        )

    return render_template(
        "tracker/problem.html",
        problem=problem,
        sections=sections,
        umpire_map=umpire_map,
        stats=stats,
        today=str(date_type.today()),
        last_solved=last_solved,
        next_review_days=next_review_days,
        next_review_weekday=next_review_weekday,
    )


# ── Edit problem ──────────────────────────────────────────────────────────────

@bp.route("/problem/<int:problem_id>/edit", methods=["GET", "POST"])
def edit_problem(problem_id: int):
    with db_session() as s:
        problem = s.execute(
            select(Problem)
            .where(Problem.id == problem_id)
            .options(selectinload(Problem.topic_tags))
        ).scalar_one_or_none()

        if problem is None:
            flash("Problem not found.", "error")
            return redirect(url_for("tracker.index"))

        topic_tags = s.execute(select(TopicTag).order_by(TopicTag.name)).scalars().all()
        selected_tag_ids = {t.id for t in problem.topic_tags}

        if request.method == "GET":
            return render_template(
                "tracker/edit_problem.html",
                problem=problem,
                topic_tags=topic_tags,
                selected_tag_ids=selected_tag_ids,
            )

        patch = _parse_problem_form(request.form)
        result = problems_domain.update_problem(s, problem_id, patch)
        if not result.ok:
            for msg in result.errors:
                flash(msg, "error")
            return render_template(
                "tracker/edit_problem.html",
                problem=problem,
                topic_tags=topic_tags,
                selected_tag_ids=set(patch.get("topic_tag_ids", [])),
            )

    flash("Problem updated.", "success")
    return redirect(url_for("tracker.view_problem", problem_id=problem_id))



# ── Bulk delete problems ──────────────────────────────────────────────────────

@bp.route("/problems/bulk-delete", methods=["POST"])
def bulk_delete_problems():
    ids = request.form.getlist("problem_id", type=int)
    with db_session() as s:
        for pid in ids:
            problems_domain.delete_problem(s, pid)
    return redirect(url_for("tracker.index"))


# ── Delete problem ────────────────────────────────────────────────────────────

@bp.route("/problem/<int:problem_id>/delete", methods=["POST"])
def delete_problem(problem_id: int):
    with db_session() as s:
        result = problems_domain.delete_problem(s, problem_id)
    if not result.ok:
        flash(result.errors[0], "error")
    else:
        flash("Problem deleted.", "success")
    return redirect(url_for("tracker.index"))


# ── Add attempt ───────────────────────────────────────────────────────────────

@bp.route("/problem/<int:problem_id>/attempt/add", methods=["GET", "POST"])
def add_attempt(problem_id: int):
    with db_session() as s:
        problem = s.get(Problem, problem_id)
        if problem is None:
            flash("Problem not found.", "error")
            return redirect(url_for("tracker.index"))

        mistake_tags = s.execute(select(MistakeTag).order_by(MistakeTag.name)).scalars().all()
        sections = s.execute(select(UmpireSection).order_by(UmpireSection.order)).scalars().all()
        config = s.execute(select(TrackerConfig)).scalar_one_or_none() or TrackerConfig()
        _baselines = {"Easy": config.baseline_easy, "Medium": config.baseline_medium, "Hard": config.baseline_hard}
        time_baseline = _baselines.get(problem.official_difficulty, 0)

        if request.method == "GET":
            return render_template(
                "tracker/add_attempt.html",
                problem=problem,
                mistake_tags=mistake_tags,
                sections=sections,
                today=str(date_type.today()),
                form_data={},
                time_baseline=time_baseline,
            )

        attempt_data = _parse_attempt_form(request.form, sections)
        result = attempts_domain.log_attempt(
            s, problem_id, attempt_data, scheduler_domain.run
        )
        if not result.ok:
            for msg in result.errors:
                flash(msg, "error")
            return render_template(
                "tracker/add_attempt.html",
                problem=problem,
                mistake_tags=mistake_tags,
                sections=sections,
                today=str(date_type.today()),
                form_data=request.form,
                time_baseline=time_baseline,
            )

    flash("Attempt logged.", "success")
    return redirect(url_for("tracker.view_problem", problem_id=problem_id))


# ── Add solution ──────────────────────────────────────────────────────────────

@bp.route("/problem/<int:problem_id>/solution/add", methods=["GET", "POST"])
def add_solution(problem_id: int):
    with db_session() as s:
        problem = s.execute(
            select(Problem)
            .where(Problem.id == problem_id)
            .options(selectinload(Problem.topic_tags), selectinload(Problem.solutions))
        ).scalar_one_or_none()

        if problem is None:
            flash("Problem not found.", "error")
            return redirect(url_for("tracker.index"))

        if request.method == "GET":
            return render_template(
                "tracker/add_solution.html",
                problem=problem,
                form_data={},
            )

        data = {
            "kind": request.form.get("kind", "").strip(),
            "approach_name": request.form.get("approach_name", "").strip(),
            "subtitle": request.form.get("subtitle", "").strip(),
            "note": request.form.get("note", "").strip(),
            "time_complexity": request.form.get("time_complexity", "").strip(),
            "space_complexity": request.form.get("space_complexity", "").strip(),
            "code": request.form.get("code", "").strip(),
        }
        result = solutions_domain.create_solution(s, problem_id, data)
        if not result.ok:
            for msg in result.errors:
                flash(msg, "error")
            return render_template(
                "tracker/add_solution.html",
                problem=problem,
                form_data=request.form,
            )

    flash("Solution added.", "success")
    return redirect(url_for("tracker.view_problem", problem_id=problem_id))


# ── Edit solution ─────────────────────────────────────────────────────────────

@bp.route("/solution/<int:solution_id>/edit", methods=["GET", "POST"])
def edit_solution(solution_id: int):
    with db_session() as s:
        solution = s.execute(
            select(Solution)
            .where(Solution.id == solution_id)
            .options(selectinload(Solution.problem).selectinload(Problem.topic_tags))
        ).scalar_one_or_none()

        if solution is None:
            flash("Solution not found.", "error")
            return redirect(url_for("tracker.index"))

        problem = solution.problem
        problem_id = problem.id

        if request.method == "GET":
            prefill = {
                "kind": solution.kind or "",
                "approach_name": solution.approach_name,
                "subtitle": solution.d_insight,
                "note": solution.d_bruteforce,
                "time_complexity": solution.time_complexity,
                "space_complexity": solution.space_complexity,
                "code": solution.code,
            }
            return render_template(
                "tracker/add_solution.html",
                problem=problem,
                form_data=prefill,
                is_edit=True,
                solution_id=solution_id,
            )

        data = {
            "kind": request.form.get("kind", "").strip(),
            "approach_name": request.form.get("approach_name", "").strip(),
            "subtitle": request.form.get("subtitle", "").strip(),
            "note": request.form.get("note", "").strip(),
            "time_complexity": request.form.get("time_complexity", "").strip(),
            "space_complexity": request.form.get("space_complexity", "").strip(),
            "code": request.form.get("code", "").strip(),
        }
        result = solutions_domain.update_solution(s, solution_id, data)
        if not result.ok:
            for msg in result.errors:
                flash(msg, "error")
            return render_template(
                "tracker/add_solution.html",
                problem=problem,
                form_data=request.form,
                is_edit=True,
                solution_id=solution_id,
            )

    flash("Solution updated.", "success")
    return redirect(url_for("tracker.view_problem", problem_id=problem_id))


# ── View attempt (read-only) ──────────────────────────────────────────────────

@bp.route("/attempt/<int:attempt_id>", methods=["GET"])
def view_attempt(attempt_id: int):
    with db_session() as s:
        attempt = s.execute(
            select(Attempt)
            .where(Attempt.id == attempt_id)
            .options(
                selectinload(Attempt.mistake_tags),
                selectinload(Attempt.umpire_notes),
            )
        ).scalar_one_or_none()

        if attempt is None:
            flash("Attempt not found.", "error")
            return redirect(url_for("tracker.index"))

        problem = s.get(Problem, attempt.problem_id)
        sections = s.execute(select(UmpireSection).order_by(UmpireSection.order)).scalars().all()
        mistake_tags = s.execute(select(MistakeTag).order_by(MistakeTag.name)).scalars().all()
        existing_notes = {n.section_id: n.content for n in attempt.umpire_notes}
        selected_mistake_ids = {t.id for t in attempt.mistake_tags}

        # Date formatting
        d = date_type.fromisoformat(attempt.date)
        date_short = f"{d.strftime('%b')} {d.day}"
        date_long = f"{d.strftime('%B')} {d.day}, {d.year}"

        # Attempt index within this problem (1 = most recent)
        all_ids = s.execute(
            select(Attempt.id)
            .where(Attempt.problem_id == attempt.problem_id)
            .order_by(Attempt.date.desc())
        ).scalars().all()
        total_attempts = len(all_ids)
        attempt_index = next(
            (i + 1 for i, aid in enumerate(all_ids) if aid == attempt.id),
            total_attempts,
        )
        if attempt_index == 1:
            attempt_index_label = f"Most recent of {total_attempts}"
        else:
            attempt_index_label = f"#{attempt_index} of {total_attempts}"

        # Grade ring computation (A/B/C/D/F from 12-pt scale)
        pts = (
            (2 if not attempt.syntax_hint_used else 0)
            + (3 if not attempt.solution_hint_used else 0)
            + (2 if attempt.runtime_ideal else 0)
            + (2 if attempt.space_ideal else 0)
            + (3 if attempt.edge_cases_met == "all" else (2 if attempt.edge_cases_met == "most" else 0))
        )
        max_pts = 12
        pct = pts / max_pts
        if attempt.solution_hint_used:
            grade_letter, grade_color = "F", "#ff6b6b"
        elif pct >= 0.9:
            grade_letter, grade_color = "A", "#36d399"
        elif pct >= 0.7:
            grade_letter, grade_color = "B", "#5b9dff"
        elif pct >= 0.5:
            grade_letter, grade_color = "C", "#ffc24b"
        elif pct >= 0.3:
            grade_letter, grade_color = "D", "#ff9f45"
        else:
            grade_letter, grade_color = "F", "#ff6b6b"
        ring_deg = round(pct * 360, 1)
        met_count = sum([
            not attempt.syntax_hint_used,
            not attempt.solution_hint_used,
            attempt.runtime_ideal,
            attempt.space_ideal,
        ])

        # Time display
        hrs = attempt.time_taken_minutes // 60
        mins = attempt.time_taken_minutes % 60
        time_display = f"{hrs}h {mins}m" if hrs > 0 else f"{mins}m"

        return render_template(
            "tracker/view_attempt.html",
            attempt=attempt,
            problem=problem,
            sections=sections,
            existing_notes=existing_notes,
            mistake_tags=mistake_tags,
            selected_mistake_ids=selected_mistake_ids,
            date_short=date_short,
            date_long=date_long,
            attempt_index_label=attempt_index_label,
            pts=pts,
            max_pts=max_pts,
            grade_letter=grade_letter,
            grade_color=grade_color,
            ring_deg=ring_deg,
            met_count=met_count,
            time_display=time_display,
        )


# ── Edit attempt ──────────────────────────────────────────────────────────────

@bp.route("/attempt/<int:attempt_id>/edit", methods=["GET", "POST"])
def edit_attempt(attempt_id: int):
    if request.method == "GET":
        return redirect(url_for("tracker.view_attempt", attempt_id=attempt_id))

    with db_session() as s:
        attempt = s.execute(
            select(Attempt)
            .where(Attempt.id == attempt_id)
            .options(selectinload(Attempt.umpire_notes))
        ).scalar_one_or_none()

        if attempt is None:
            flash("Attempt not found.", "error")
            return redirect(url_for("tracker.index"))

        sections = s.execute(select(UmpireSection).order_by(UmpireSection.order)).scalars().all()
        patch = _parse_attempt_form(request.form, sections)
        result = attempts_domain.update_attempt(s, attempt_id, patch)

        if not result.ok:
            for msg in result.errors:
                flash(msg, "error")

    return redirect(url_for("tracker.view_attempt", attempt_id=attempt_id))


# ── Bulk delete attempts ──────────────────────────────────────────────────────

@bp.route("/problem/<int:problem_id>/attempts/bulk-delete", methods=["POST"])
def bulk_delete_attempts(problem_id: int):
    ids = request.form.getlist("attempt_id", type=int)
    with db_session() as s:
        attempts_domain.bulk_delete_attempts(s, problem_id, ids)
    return redirect(url_for("tracker.view_problem", problem_id=problem_id))


# ── Delete attempt ────────────────────────────────────────────────────────────

@bp.route("/attempt/<int:attempt_id>/delete", methods=["POST"])
def delete_attempt(attempt_id: int):
    with db_session() as s:
        attempt = s.get(Attempt, attempt_id)
        problem_id = attempt.problem_id if attempt else None
        result = attempts_domain.delete_attempt(s, attempt_id)
    if not result.ok:
        flash(result.errors[0], "error")
        return redirect(url_for("tracker.index"))
    flash("Attempt deleted.", "success")
    return redirect(
        url_for("tracker.view_problem", problem_id=problem_id)
        if problem_id else url_for("tracker.index")
    )


# ── Settings ──────────────────────────────────────────────────────────────────


@bp.route("/settings/topic-tag", methods=["POST"])
def add_topic_tag():
    with db_session() as s:
        result = config_domain.add_topic_tag(
            s,
            request.form.get("name", ""),
            request.form.get("color_category", "coral"),
        )
    if not result.ok:
        flash(result.errors[0], "error")
    return redirect(url_for("import_.settings"))


@bp.route("/settings/topic-tag/<int:tag_id>/color", methods=["POST"])
def update_topic_tag_color(tag_id: int):
    with db_session() as s:
        result = config_domain.update_topic_tag_color(
            s, tag_id, request.form.get("color_category", "coral")
        )
    if not result.ok:
        flash(result.errors[0], "error")
    return redirect(url_for("import_.settings"))


@bp.route("/settings/topic-tag/<int:tag_id>/delete", methods=["POST"])
def delete_topic_tag(tag_id: int):
    with db_session() as s:
        result = config_domain.remove_topic_tag(s, tag_id)
    if not result.ok:
        flash(result.errors[0], "error")
    return redirect(url_for("import_.settings"))


@bp.route("/settings/mistake-tag", methods=["POST"])
def add_mistake_tag():
    with db_session() as s:
        result = config_domain.add_mistake_tag(s, request.form.get("name", ""))
    if not result.ok:
        flash(result.errors[0], "error")
    return redirect(url_for("import_.settings"))


@bp.route("/settings/mistake-tag/<int:tag_id>/delete", methods=["POST"])
def delete_mistake_tag(tag_id: int):
    with db_session() as s:
        result = config_domain.remove_mistake_tag(s, tag_id)
    if not result.ok:
        flash(result.errors[0], "error")
    return redirect(url_for("import_.settings"))


@bp.route("/settings/umpire", methods=["POST"])
def add_umpire_section():
    with db_session() as s:
        data = {
            "label": request.form.get("label", ""),
            "input_type": request.form.get("input_type", "text"),
        }
        result = config_domain.add_umpire_section(s, data)
    if not result.ok:
        flash(result.errors[0], "error")
    return redirect(url_for("import_.settings"))


@bp.route("/settings/umpire/<int:section_id>/edit", methods=["POST"])
def edit_umpire_section(section_id: int):
    with db_session() as s:
        data = {
            "label": request.form.get("label", ""),
            "input_type": request.form.get("input_type", "text"),
            "visible": request.form.get("visible") == "1",
        }
        result = config_domain.update_umpire_section(s, section_id, data)
    if not result.ok:
        flash(result.errors[0], "error")
    return redirect(url_for("import_.settings"))


@bp.route("/settings/umpire/<int:section_id>/delete", methods=["POST"])
def delete_umpire_section(section_id: int):
    with db_session() as s:
        result = config_domain.remove_umpire_section(s, section_id)
    if not result.ok:
        flash(result.errors[0], "error")
    return redirect(url_for("import_.settings"))


@bp.route("/settings/baselines", methods=["POST"])
def update_baselines():
    with db_session() as s:
        try:
            easy = int(request.form.get("baseline_easy", 10))
            medium = int(request.form.get("baseline_medium", 25))
            hard = int(request.form.get("baseline_hard", 45))
            mastery_threshold_days = int(request.form.get("mastery_threshold_days", 180))
        except ValueError:
            flash("Scheduling values must be whole numbers.", "error")
            return redirect(url_for("import_.settings"))
        result = config_domain.update_baselines(s, easy, medium, hard, mastery_threshold_days)
    if not result.ok:
        flash(result.errors[0], "error")
    else:
        flash("Scheduling settings updated.", "success")
    return redirect(url_for("import_.settings"))


@bp.route("/settings/goal-targets", methods=["POST"])
def update_goal_targets():
    with db_session() as s:
        try:
            easy = int(request.form.get("goal_easy", 60))
            medium = int(request.form.get("goal_medium", 140))
            hard = int(request.form.get("goal_hard", 50))
        except ValueError:
            flash("Goal targets must be whole numbers.", "error")
            return redirect(url_for("import_.settings"))
        result = config_domain.update_goal_targets(s, easy, medium, hard)
    if not result.ok:
        flash(result.errors[0], "error")
    else:
        flash("Personal goal updated.", "success")
    return redirect(url_for("import_.settings"))


@bp.route("/settings/scheduling", methods=["POST"])
def update_scheduling():
    with db_session() as s:
        try:
            params = {
                "baseline_easy": int(request.form.get("baseline_easy", 10)),
                "baseline_medium": int(request.form.get("baseline_medium", 20)),
                "baseline_hard": int(request.form.get("baseline_hard", 35)),
                "mastery_threshold_days": int(request.form.get("mastery_threshold_days", 90)),
                "sm2_start_ease": float(request.form.get("sm2_start_ease", 2.5)),
                "sm2_min_ease": float(request.form.get("sm2_min_ease", 1.3)),
                "sm2_easy_bonus": float(request.form.get("sm2_easy_bonus", 1.3)),
                "sm2_first_interval": int(request.form.get("sm2_first_interval", 1)),
                "sm2_second_interval": int(request.form.get("sm2_second_interval", 6)),
                "sm2_interval_mod": float(request.form.get("sm2_interval_mod", 1.0)),
            }
        except ValueError:
            flash("Scheduling values must be valid numbers.", "error")
            return redirect(url_for("import_.settings"))
        result = config_domain.update_scheduling(s, **params)
    if not result.ok:
        flash(result.errors[0], "error")
        return redirect(url_for("import_.settings"))
    return redirect(url_for("import_.settings", saved="1"))


@bp.route("/problem/<int:problem_id>/set-next-review", methods=["POST"])
def set_next_review(problem_id: int):
    iso_date = request.form.get("next_review_date", "").strip()
    with db_session() as s:
        result = problems_domain.set_next_review(s, problem_id, iso_date)
    if not result.ok:
        flash(result.errors[0], "error")
    else:
        flash("Next review date set.", "success")
    return redirect(url_for("tracker.view_problem", problem_id=problem_id))


# ── Private helpers ───────────────────────────────────────────────────────────

_TOPIC_CATEGORY: dict[str, str] = {
    "Array": "blue", "Stack": "blue", "String": "blue", "Hash Map": "blue", "Linked List": "blue",
    "Binary Search": "green", "DFS": "green", "Recursion": "green",
    "Sliding Window": "green", "Two Pointers": "green",
    "Tree": "violet", "Heap": "violet",
}
_TOPIC_DOT: dict[str, str] = {
    "blue": "var(--b-blue-fg)", "green": "var(--b-green-fg)", "violet": "var(--b-violet-fg)",
}
_GRADE_COLOR: dict[str | None, str] = {
    "A": "var(--green-text)", "B": "var(--accent-blue)", "C": "var(--warn)", "F": "var(--err)", None: "var(--muted)",
}


def _build_wow_weeks(week_blocks: list) -> list[dict]:
    """Convert the most recent WeekBlocks (up to 7) into WoW chart row dicts."""
    _GRADE_VALUES: dict[str, int] = {"A": 4, "B": 3, "C": 2, "F": 1}
    _MONTHS = ["Jan","Feb","Mar","Apr","May","Jun","Jul","Aug","Sep","Oct","Nov","Dec"]

    recent = week_blocks[-7:]
    rows = []
    for i, block in enumerate(recent):
        total_grades = sum(block.grade_mix.values())
        numeric_grade = (
            round(sum(_GRADE_VALUES[g] * cnt for g, cnt in block.grade_mix.items()) / total_grades, 1)
            if total_grades > 0 else None
        )

        total_attempts = block.under_at_count + block.over_count
        ontime_pct = round(block.under_at_count / total_attempts * 100, 1) if total_attempts else None

        times = [v for v in block.avg_time_by_difficulty.values() if v is not None]
        avg_time = round(sum(times) / len(times), 1) if times else None

        label = _MONTHS[block.week_start.month - 1] + " " + str(block.week_start.day)

        rows.append({
            "label": label,
            "solved": block.avg_problems_per_day,
            "grade": numeric_grade,
            "ontime": ontime_pct,
            "time": avg_time,
            "current": i == len(recent) - 1,
        })

    return rows


def _selected_week_ref(week_blocks: list, raw_offset: int, today: str) -> str:
    """Return the ISO date string for monday of the week selected by raw_offset."""
    if not week_blocks:
        return today
    max_back = max(0, len(week_blocks) - 1)
    week_offset = max(-max_back, min(0, raw_offset))
    week_index = len(week_blocks) - 1 + week_offset
    return week_blocks[week_index].week_start.isoformat()


def _week_range_str(start: date_type, end: date_type) -> str:
    months = ["Jan","Feb","Mar","Apr","May","Jun","Jul","Aug","Sep","Oct","Nov","Dec"]
    s = f"{months[start.month - 1]} {start.day}"
    if start.month == end.month:
        return f"{s} – {end.day}, {end.year}"
    return f"{s} – {months[end.month - 1]} {end.day}, {end.year}"


def _smooth_catmull_rom(pts: list[tuple[float, float]]) -> str:
    if len(pts) < 2:
        return ""
    d = f"M{pts[0][0]:.1f} {pts[0][1]:.1f}"
    for i in range(len(pts) - 1):
        p0 = pts[i - 1] if i > 0 else pts[i]
        p1 = pts[i]
        p2 = pts[i + 1]
        p3 = pts[i + 2] if i + 2 < len(pts) else p2
        c1x = p1[0] + (p2[0] - p0[0]) / 6
        c1y = p1[1] + (p2[1] - p0[1]) / 6
        c2x = p2[0] - (p3[0] - p1[0]) / 6
        c2y = p2[1] - (p3[1] - p1[1]) / 6
        d += f" C{c1x:.1f} {c1y:.1f} {c2x:.1f} {c2y:.1f} {p2[0]:.1f} {p2[1]:.1f}"
    return d


def _compute_sparkline(counts: list[int]) -> tuple[str, float, float, float, float]:
    """Return (path, last_x, last_y, med_y, median_val)."""
    LW, LH, PAD = 130, 56, 7
    if not counts:
        return "", float(LW - PAD), float(LH) / 2, float(LH) / 2, 0.0
    vmin = min(counts) - 0.5
    vmax = max(counts) + 0.5
    if vmax <= vmin:
        vmax = vmin + 1

    def map_y(v: float) -> float:
        return LH - PAD - (v - vmin) / (vmax - vmin) * (LH - 2 * PAD)

    pts = [
        (PAD + i * (LW - 2 * PAD) / max(len(counts) - 1, 1), map_y(v))
        for i, v in enumerate(counts)
    ]
    sorted_c = sorted(counts)
    half = len(sorted_c) // 2
    med_val = (sorted_c[half - 1] + sorted_c[half]) / 2.0 if len(sorted_c) % 2 == 0 else float(sorted_c[half])
    return _smooth_catmull_rom(pts), pts[-1][0], pts[-1][1], map_y(med_val), med_val


def _build_prev_comparison(
    cur: stats_domain.WeekBlock,
    prev: stats_domain.WeekBlock,
    cur_on_pct: int,
    cur_easy_time: float | None,
) -> list[dict]:
    prev_on_total = prev.under_at_count + prev.over_count
    prev_on_pct = round(prev.under_at_count / prev_on_total * 100) if prev_on_total else 100
    prev_easy = prev.avg_time_by_difficulty.get("Easy")
    grade_rank = {"A": 4, "B": 3, "C": 2, "F": 1}

    def _dir(curr_val: float | None, prev_val: float | None, higher_better: bool = True) -> tuple[str, str]:
        if curr_val is None or prev_val is None:
            return "—", "var(--muted)"
        if curr_val > prev_val:
            return ("↑", "var(--good)") if higher_better else ("↑", "var(--over)")
        if curr_val < prev_val:
            return ("↓", "var(--over)") if higher_better else ("↓", "var(--good)")
        return "=", "var(--muted)"

    d_pd = _dir(cur.avg_problems_per_day, prev.avg_problems_per_day)
    d_gr = _dir(grade_rank.get(cur.avg_grade_label, 0), grade_rank.get(prev.avg_grade_label, 0))
    d_ot = _dir(float(cur_on_pct), float(prev_on_pct))
    d_et = _dir(cur_easy_time, prev_easy, higher_better=False) if cur_easy_time and prev_easy else ("—", "var(--muted)")

    return [
        {"label": "Solved/day", "val": str(prev.avg_problems_per_day), "delta": d_pd[0], "delta_color": d_pd[1]},
        {"label": "Grade", "val": prev.avg_grade_label or "—", "delta": d_gr[0], "delta_color": d_gr[1]},
        {"label": "On time", "val": f"{prev_on_pct}%", "delta": d_ot[0], "delta_color": d_ot[1]},
        {"label": "Easy time", "val": f"{int(prev_easy)}m" if prev_easy else "—", "delta": d_et[0], "delta_color": d_et[1]},
    ]


def _enrich_tag_rows(tag_rows: list, max_total: int) -> list[dict]:
    rows = []
    for i, row in enumerate(tag_rows):
        total = row.under_at_count + row.over_count
        cat = _TOPIC_CATEGORY.get(row.tag_name, "neutral")
        bar_w = f"{total / max_total * 100:.1f}%"
        green_w = f"{row.under_at_count / total * 100:.1f}%" if total else "0%"
        coral_w = f"{row.over_count / total * 100:.1f}%" if total else "0%"
        rows.append({
            "name": row.tag_name,
            "solved": row.problems_solved,
            "under_at": row.under_at_count,
            "over": row.over_count,
            "avg_time": row.avg_time_minutes,
            "grade": row.avg_grade_label or "—",
            "grade_color": _GRADE_COLOR.get(row.avg_grade_label, "var(--muted)"),
            "dot": _TOPIC_DOT.get(cat, "var(--muted)"),
            "bar_w": bar_w,
            "green_w": green_w,
            "coral_w": coral_w,
            "delay": f"{i * 0.04:.2f}s",
            "on_time_ratio": row.under_at_count / total if total else 0.0,
            "grade_rank": {"A": 4, "B": 3, "C": 2, "F": 1}.get(row.avg_grade_label, 0),
        })
    return rows


def _build_review_rows(problems: list, today: str) -> list[dict]:
    """Convert a list of Problem ORM objects into template-ready dicts."""
    rows = []
    for p in problems:
        last_attempt = p.attempts[0] if p.attempts else None
        rows.append({
            "id": p.id,
            "title": p.title,
            "number": p.number,
            "official_difficulty": p.official_difficulty,
            "attempt_count": len(p.attempts),
            "days_since_last": diff_days(last_attempt.date, today) if last_attempt else None,
            "last_grade": last_attempt.grade if last_attempt else None,
        })
    return rows


def _build_calendar_data(s, today: str, selected: str) -> list[dict]:
    """Build the list of month dicts passed to the calendar template."""
    # First pass: gather all review dates with a wide window to find visible months
    from datetime import date as _date
    import calendar as _cal

    t = _date.fromisoformat(today)
    # Look ahead 13 months to capture any SM-2 intervals (max ~6 months typical)
    far_end = _date(t.year + 1, t.month, _cal.monthrange(t.year + 1, t.month)[1])
    all_dates = review_dates_in_window(s, today[:8] + "01", far_end.isoformat())

    months = visible_months(today, all_dates)
    if not months:
        months = [(t.year, t.month)]

    # Now get the full window for the actual visible months
    win_start, win_end = month_window(months)
    all_dates = review_dates_in_window(s, win_start, win_end)

    result = []
    for i, (year, month) in enumerate(months):
        grid = build_calendar_month(year, month, all_dates, today, selected)
        result.append({
            "key": f"{year}-{month:02d}",
            "label": _date(year, month, 1).strftime("%B %Y"),
            "is_current": i == 0,
            "grid": grid,
        })
    return result


def _build_weekly_history(s, today: str, num_weeks: int = 8) -> list[dict]:
    """Return num_weeks bar dicts, oldest first, each representing one Mon–Sun week."""
    from datetime import date as _date, timedelta

    today_dt = _date.fromisoformat(today)
    current_monday = today_dt - timedelta(days=today_dt.weekday())
    start_monday = current_monday - timedelta(weeks=num_weeks - 1)
    end_sunday = current_monday + timedelta(days=6)

    daily_counts = attempts_per_day(s, start_monday.isoformat(), end_sunday.isoformat())

    weeks = []
    for i in range(num_weeks):
        week_monday = start_monday + timedelta(weeks=i)
        total = sum(
            daily_counts.get((week_monday + timedelta(days=d)).isoformat(), 0)
            for d in range(7)
        )
        weeks.append({
            "week_start": week_monday.isoformat(),
            "label": week_monday.strftime("%b %-d"),
            "count": total,
            "is_current": week_monday == current_monday,
        })

    history_max = max((w["count"] for w in weeks), default=1) or 1
    for w in weeks:
        raw_pct = int(w["count"] / history_max * 100)
        w["bar_pct"] = raw_pct if w["count"] == 0 else max(raw_pct, 8)

    return weeks


def _build_weekly_bars(s, week_ref: str, today: str) -> list[dict]:
    """Return 7 bar dicts for Mon–Sun of the week containing week_ref."""
    from datetime import date as _date, timedelta

    ref_dt = _date.fromisoformat(week_ref)
    monday = ref_dt - timedelta(days=ref_dt.weekday())
    sunday = monday + timedelta(days=6)

    counts = attempts_per_day(s, monday.isoformat(), sunday.isoformat())
    weekly_max = max(counts.values(), default=1) or 1

    bars = []
    for i in range(7):
        day_dt = monday + timedelta(days=i)
        day_str = day_dt.isoformat()
        count = counts.get(day_str, 0)
        raw_pct = int(count / weekly_max * 100)
        bar_pct = raw_pct if count == 0 else max(raw_pct, 8)
        bars.append({
            "date": day_str,
            "day_label": day_dt.strftime("%a"),
            "date_label": str(day_dt.day),
            "count": count,
            "bar_pct": bar_pct,
            "is_today": day_str == today,
            "is_future": day_str > today,
        })
    return bars


def _date_label(iso: str) -> str:
    """Return a human-readable label like 'June 7, 2026' from a YYYY-MM-DD string."""
    from datetime import date as _date
    try:
        return _date.fromisoformat(iso).strftime("%-d %B %Y")
    except ValueError:
        return iso


def _is_valid_date(value: str) -> bool:
    """Return True if value is a valid YYYY-MM-DD string."""
    from datetime import date as _date
    try:
        _date.fromisoformat(value)
        return True
    except ValueError:
        return False


# ── Form parsing helpers ──────────────────────────────────────────────────────

def _parse_problem_form(form) -> dict:
    return {
        "title": form.get("title", ""),
        "number": form.get("number") or None,
        "url": form.get("url", "").strip() or None,
        "official_difficulty": form.get("official_difficulty", ""),
        "description": form.get("description", ""),
        "true_pattern": form.get("true_pattern", ""),
        "optimal_time": form.get("optimal_time", ""),
        "optimal_space": form.get("optimal_space", ""),
        "key_insight": form.get("key_insight", ""),
        "source": form.get("source", "").strip() or None,
        "topic_tag_ids": form.getlist("topic_tag_ids", type=int),
    }


def _parse_attempt_form(form, sections) -> dict:
    umpire_notes = {sec.id: form.get(f"umpire_{sec.id}", "") for sec in sections}
    return {
        "date": form.get("date", ""),
        "time_taken_minutes": form.get("time_taken_minutes", 0),
        "syntax_hint_used": form.get("syntax_hint_used") == "on",
        "solution_hint_used": form.get("solution_hint_used") == "on",
        "edge_cases_met": form.get("edge_cases_met", ""),
        "runtime_ideal": form.get("runtime_ideal") == "on",
        "space_ideal": form.get("space_ideal") == "on",
        "mistake_tag_ids": form.getlist("mistake_tag_ids", type=int),
        "mistake_notes": form.get("mistake_notes", ""),
        "umpire_notes": umpire_notes,
        "runtime_complexity": form.get("runtime_complexity", "").strip() or None,
        "space_complexity": form.get("space_complexity", "").strip() or None,
    }


def _compute_next_review_meta(next_review: str | None) -> tuple[int | None, str | None]:
    """Return (days_until, weekday_name) for a YYYY-MM-DD next-review date."""
    if not next_review:
        return None, None
    try:
        nr_dt = date_type.fromisoformat(next_review)
        delta = (nr_dt - date_type.today()).days
        return delta, nr_dt.strftime("%A")
    except ValueError:
        return None, None


def _build_umpire_map(problem: Problem, sections_by_id: dict) -> dict:
    """Return {attempt_id: [{label, content, input_type}]} in section order."""
    result = {}
    for attempt in problem.attempts:
        notes_by_section = {n.section_id: n.content for n in attempt.umpire_notes}
        result[attempt.id] = [
            {
                "label": sec.label,
                "input_type": sec.input_type,
                "content": notes_by_section.get(sec.id, ""),
            }
            for sec in sorted(sections_by_id.values(), key=lambda s: s.order)
            if notes_by_section.get(sec.id, "").strip()
        ]
    return result
