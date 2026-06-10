from __future__ import annotations

from datetime import date as date_type

from flask import Blueprint, flash, redirect, render_template, request, url_for
from sqlalchemy import select
from sqlalchemy.orm import selectinload

from practice.db import get_session as db_session
from practice.tracker.domain import attempts as attempts_domain
from practice.tracker.domain import config as config_domain
from practice.tracker.domain import problems as problems_domain
from practice.tracker.domain import scheduler as scheduler_domain
from practice.tracker.domain.calendar import build_calendar_month, month_window, visible_months
from practice.scheduling.dates import diff_days
from practice.tracker.domain.selectors import attempt_count, attempts_per_day, due_queue, last_attempted, new_problems, problems_due_on, review_dates_in_window, success_rate
from practice.tracker.models import (
    Attempt,
    MistakeTag,
    Problem,
    TopicTag,
    UmpireSection,
)

bp = Blueprint("tracker", __name__, url_prefix="/tracker")


# ── Main tracker page ─────────────────────────────────────────────────────────

@bp.route("/")
def index():
    today = str(date_type.today())
    review_limit = request.args.get("reviews", type=int)
    new_limit = request.args.get("new", type=int)

    with db_session() as s:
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

        _grade_values = {"Easy": 4, "Good": 3, "Hard": 2, "Again": 1}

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
        weekly_bars = _build_weekly_bars(s, today)
        weekly_history = _build_weekly_history(s, today, num_weeks=16)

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
    )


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
            )
        ).scalar_one_or_none()

        if problem is None:
            flash("Problem not found.", "error")
            return redirect(url_for("tracker.index"))

        sections = s.execute(select(UmpireSection).order_by(UmpireSection.order)).scalars().all()
        sections_by_id = {sec.id: sec for sec in sections}
        umpire_map = _build_umpire_map(problem, sections_by_id)
        _grade_values = {"Easy": 4, "Good": 3, "Hard": 2, "Again": 1}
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
    return render_template(
        "tracker/problem.html",
        problem=problem,
        sections=sections,
        umpire_map=umpire_map,
        stats=stats,
        today=str(date_type.today()),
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

        if request.method == "GET":
            return render_template(
                "tracker/add_attempt.html",
                problem=problem,
                mistake_tags=mistake_tags,
                sections=sections,
                today=str(date_type.today()),
                form_data={},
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
            )

    flash("Attempt logged.", "success")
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
        selected_mistake_ids = {t.id for t in attempt.mistake_tags}
        existing_notes = {n.section_id: n.content for n in attempt.umpire_notes}

        return render_template(
            "tracker/view_attempt.html",
            attempt=attempt,
            problem=problem,
            sections=sections,
            selected_mistake_ids=selected_mistake_ids,
            existing_notes=existing_notes,
        )


# ── Edit attempt ──────────────────────────────────────────────────────────────

@bp.route("/attempt/<int:attempt_id>/edit", methods=["GET", "POST"])
def edit_attempt(attempt_id: int):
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

        mistake_tags = s.execute(select(MistakeTag).order_by(MistakeTag.name)).scalars().all()
        sections = s.execute(select(UmpireSection).order_by(UmpireSection.order)).scalars().all()
        selected_mistake_ids = {t.id for t in attempt.mistake_tags}
        existing_notes = {n.section_id: n.content for n in attempt.umpire_notes}

        problem = s.get(Problem, attempt.problem_id)

        if request.method == "GET":
            return render_template(
                "tracker/edit_attempt.html",
                attempt=attempt,
                problem=problem,
                mistake_tags=mistake_tags,
                sections=sections,
                selected_mistake_ids=selected_mistake_ids,
                existing_notes=existing_notes,
            )

        patch = _parse_attempt_form(request.form, sections)
        result = attempts_domain.update_attempt(s, attempt_id, patch)
        if not result.ok:
            for msg in result.errors:
                flash(msg, "error")
            return render_template(
                "tracker/edit_attempt.html",
                attempt=attempt,
                problem=problem,
                mistake_tags=mistake_tags,
                sections=sections,
                selected_mistake_ids=set(patch.get("mistake_tag_ids", [])),
                existing_notes=existing_notes,
            )
        problem_id = attempt.problem_id

    flash("Attempt updated.", "success")
    return redirect(url_for("tracker.view_problem", problem_id=problem_id))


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
        result = config_domain.add_topic_tag(s, request.form.get("name", ""))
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


def _build_weekly_bars(s, today: str) -> list[dict]:
    """Return 7 bar dicts for Mon–Sun of the week containing today."""
    from datetime import date as _date, timedelta

    today_dt = _date.fromisoformat(today)
    monday = today_dt - timedelta(days=today_dt.weekday())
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
        "hint_used": form.get("hint_used", ""),
        "edge_cases_met": form.get("edge_cases_met", ""),
        "runtime_ideal": form.get("runtime_ideal") == "on",
        "space_ideal": form.get("space_ideal") == "on",
        "mistake_tag_ids": form.getlist("mistake_tag_ids", type=int),
        "mistake_notes": form.get("mistake_notes", ""),
        "umpire_notes": umpire_notes,
    }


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
