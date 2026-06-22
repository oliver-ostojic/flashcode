"""View-model builders for the flashcards dashboard.

Pure reads that take a Session and an injected `today`/`selected` date string,
shaping the data the index template renders. Mirrors the tracker's index
helpers but sourced from Question / QuestionAttempt / CardTag.
"""

from __future__ import annotations

import calendar as _cal
from datetime import date, timedelta

from sqlalchemy import func, select
from sqlalchemy.orm import Session, selectinload

from practice.models import CardTag, Question, QuestionAttempt, QuestionCardTag, Topic
from practice.scheduling.card_selectors import (
    attempts_per_day,
    cards_due_on,
    is_due,
    review_dates_in_window,
    review_queue,
    tag_weakness,
)
from practice.tracker.domain.calendar import (
    build_calendar_month,
    month_window,
    visible_months,
)

_PROMPT_PREVIEW_LEN = 80


def date_label(iso: str) -> str:
    """Return a human label like '9 June 2026' from a YYYY-MM-DD string."""
    try:
        return date.fromisoformat(iso).strftime("%-d %B %Y")
    except ValueError:
        return iso


def build_weekly_bars(s: Session, today: str) -> list[dict]:
    """Return 7 bar dicts for Mon–Sun of the week containing today."""
    today_dt = date.fromisoformat(today)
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
        bars.append({
            "date": day_str,
            "day_label": day_dt.strftime("%a"),
            "date_label": str(day_dt.day),
            "count": count,
            "bar_pct": raw_pct if count == 0 else max(raw_pct, 8),
            "is_today": day_str == today,
            "is_future": day_str > today,
        })
    return bars


def build_weekly_history(s: Session, today: str, num_weeks: int = 16) -> list[dict]:
    """Return num_weeks bar dicts, oldest first, each one Mon–Sun week of attempts."""
    today_dt = date.fromisoformat(today)
    current_monday = today_dt - timedelta(days=today_dt.weekday())
    start_monday = current_monday - timedelta(weeks=num_weeks - 1)
    end_sunday = current_monday + timedelta(days=6)

    daily = attempts_per_day(s, start_monday.isoformat(), end_sunday.isoformat())

    weeks = []
    for i in range(num_weeks):
        week_monday = start_monday + timedelta(weeks=i)
        total = sum(
            daily.get((week_monday + timedelta(days=d)).isoformat(), 0)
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


def build_calendar_data(s: Session, today: str, selected: str) -> list[dict]:
    """Build the list of month dicts the calendar template renders."""
    t = date.fromisoformat(today)
    far_end = date(t.year + 1, t.month, _cal.monthrange(t.year + 1, t.month)[1])
    all_dates = review_dates_in_window(s, today[:8] + "01", far_end.isoformat())

    months = visible_months(today, all_dates)
    if not months:
        months = [(t.year, t.month)]

    win_start, win_end = month_window(months)
    all_dates = review_dates_in_window(s, win_start, win_end)

    result = []
    for i, (year, month) in enumerate(months):
        result.append({
            "key": f"{year}-{month:02d}",
            "label": date(year, month, 1).strftime("%B %Y"),
            "is_current": i == 0,
            "grid": build_calendar_month(year, month, all_dates, today, selected),
        })
    return result


def build_review_view(s: Session, selected: str, today: str) -> dict:
    """Return the review-queue view-model for the selected calendar date.

    For today/past dates the queue accumulates everything due on or before the
    date; for a future date it shows only cards scheduled exactly then.
    """
    if selected > today:
        cards = cards_due_on(s, selected)
    else:
        cards = review_queue(s, selected)

    today_dt = date.fromisoformat(today)
    card_rows: list[dict] = []
    if cards:
        qids = [c.id for c in cards]
        attempt_stats = {
            row.question_id: row
            for row in s.execute(
                select(
                    QuestionAttempt.question_id,
                    func.count(QuestionAttempt.id).label("attempt_count"),
                    func.max(QuestionAttempt.answered_at).label("last_dt"),
                )
                .where(QuestionAttempt.question_id.in_(qids))
                .group_by(QuestionAttempt.question_id)
            ).all()
        }
        for c in cards:
            stat = attempt_stats.get(c.id)
            last_dt = stat.last_dt if stat else None
            card_rows.append({
                "id": c.id,
                "prompt_preview": (c.prompt or "")[:_PROMPT_PREVIEW_LEN],
                "topic_name": c.topic.name if c.topic else "—",
                "schedule_status": c.schedule_status or "review",
                "attempt_count": stat.attempt_count if stat else 0,
                "days_since_last": (today_dt - last_dt.date()).days if last_dt else None,
            })

    return {
        "due_total": len(cards),
        "card_rows": card_rows,
        "is_today": selected == today,
        "selected_label": date_label(selected),
    }


def build_new_rows(s: Session, today: str) -> list[dict]:
    """Return decks with new cards, enriched with attempt_count and days_since_last."""
    from practice.scheduling.card_selectors import new_cards_by_deck

    rows = new_cards_by_deck(s)
    if not rows:
        return rows

    today_dt = date.fromisoformat(today)
    topic_ids = [r["topic_id"] for r in rows]

    stats = s.execute(
        select(
            Question.topic_id,
            func.count(QuestionAttempt.id).label("attempt_count"),
            func.max(QuestionAttempt.answered_at).label("last_dt"),
        )
        .join(Question, QuestionAttempt.question_id == Question.id)
        .where(Question.topic_id.in_(topic_ids))
        .group_by(Question.topic_id)
    ).all()

    stats_by_topic = {row.topic_id: row for row in stats}
    for row in rows:
        stat = stats_by_topic.get(row["topic_id"])
        row["attempt_count"] = stat.attempt_count if stat else 0
        if stat and stat.last_dt:
            row["days_since_last"] = (today_dt - stat.last_dt.date()).days
        else:
            row["days_since_last"] = None
    return rows


def build_weak_rows(s: Session, window_start: str, today: str, min_attempts: int = 3) -> list[dict]:
    """Return weak-topic ranking rows enriched with days_since_last."""
    weaknesses = tag_weakness(s, window_start, today, min_attempts=min_attempts)
    if not weaknesses:
        return []

    today_dt = date.fromisoformat(today)
    tag_ids = [w.tag_id for w in weaknesses]

    last_by_tag = {
        row.card_tag_id: row.last_dt
        for row in s.execute(
            select(
                QuestionCardTag.card_tag_id,
                func.max(QuestionAttempt.answered_at).label("last_dt"),
            )
            .join(Question, QuestionAttempt.question_id == Question.id)
            .join(QuestionCardTag, QuestionCardTag.question_id == Question.id)
            .where(QuestionCardTag.card_tag_id.in_(tag_ids))
            .group_by(QuestionCardTag.card_tag_id)
        ).all()
    }

    # Eligible drill pool per tag: non-new cards carrying the tag (mirrors
    # weak_topic_queue), used to gate which drill-size buttons the card shows.
    card_count_by_tag = {
        row.card_tag_id: row.card_count
        for row in s.execute(
            select(
                QuestionCardTag.card_tag_id,
                func.count().label("card_count"),
            )
            .join(Question, QuestionCardTag.question_id == Question.id)
            .where(QuestionCardTag.card_tag_id.in_(tag_ids))
            .where(Question.schedule_status != "new")
            .group_by(QuestionCardTag.card_tag_id)
        ).all()
    }

    return [
        {
            "tag_id": w.tag_id,
            "tag_name": w.tag_name,
            "attempts": w.attempts,
            "misses": w.misses,
            "correct_pct": round((1 - w.miss_rate) * 100),
            "card_count": card_count_by_tag.get(w.tag_id, 0),
            "days_since_last": (
                (today_dt - last_by_tag[w.tag_id].date()).days
                if w.tag_id in last_by_tag and last_by_tag[w.tag_id]
                else None
            ),
        }
        for w in weaknesses
    ]


_DEFAULT_SECS_PER_CARD = 30


def _format_tags(tags: list[str]) -> str:
    """Format top 2 tag names with overflow count: 'Arrays · Trees +3'."""
    if not tags:
        return ""
    label = " · ".join(tags[:2])
    rest = len(tags) - 2
    if rest > 0:
        label += f" +{rest}"
    return label


def build_console_rows(s: Session, today: str) -> list[dict]:
    """Return all decks enriched for the New Cards Console.

    Each row includes new_count, started_count, last session label,
    estimated session time from per-card avg, and top card tags.
    """
    today_dt = date.fromisoformat(today)

    topics = s.execute(select(Topic.id, Topic.name).order_by(Topic.name)).all()
    if not topics:
        return []

    topic_ids = [t.id for t in topics]

    # Card status counts per deck
    status_rows = s.execute(
        select(Question.topic_id, Question.schedule_status, func.count())
        .where(Question.topic_id.in_(topic_ids))
        .group_by(Question.topic_id, Question.schedule_status)
    ).all()

    new_by_topic: dict[int, int] = {}
    total_by_topic: dict[int, int] = {}
    for topic_id, status, cnt in status_rows:
        total_by_topic[topic_id] = total_by_topic.get(topic_id, 0) + cnt
        if status == "new":
            new_by_topic[topic_id] = cnt

    # Attempt stats: distinct started cards, last answered date, avg time
    attempt_stats = s.execute(
        select(
            Question.topic_id,
            func.count(func.distinct(QuestionAttempt.question_id)).label("started"),
            func.max(QuestionAttempt.answered_at).label("last_dt"),
            func.avg(QuestionAttempt.time_seconds).label("avg_time"),
        )
        .join(Question, QuestionAttempt.question_id == Question.id)
        .where(Question.topic_id.in_(topic_ids))
        .group_by(Question.topic_id)
    ).all()

    stats_by_topic = {row.topic_id: row for row in attempt_stats}

    # Top tags per deck, ordered by frequency descending within each deck
    tag_rows = s.execute(
        select(
            Question.topic_id,
            CardTag.name,
            func.count().label("cnt"),
        )
        .join(QuestionCardTag, QuestionCardTag.question_id == Question.id)
        .join(CardTag, CardTag.id == QuestionCardTag.card_tag_id)
        .where(Question.topic_id.in_(topic_ids))
        .group_by(Question.topic_id, CardTag.name)
        .order_by(Question.topic_id, func.count().desc())
    ).all()

    tags_by_topic: dict[int, list[str]] = {}
    for topic_id, tag_name, _ in tag_rows:
        tags_by_topic.setdefault(topic_id, []).append(tag_name)

    rows = []
    for t in topics:
        stat = stats_by_topic.get(t.id)
        new_count = new_by_topic.get(t.id, 0)
        started_count = stat.started if stat else 0

        last_label = "never"
        last_dt_iso: str | None = None
        if stat and stat.last_dt:
            last_dt = stat.last_dt.date()
            last_dt_iso = last_dt.isoformat()
            delta = (today_dt - last_dt).days
            if delta == 0:
                last_label = "today"
            elif delta == 1:
                last_label = "1 day ago"
            else:
                last_label = f"{delta} days ago"

        avg_secs = float(stat.avg_time) if stat and stat.avg_time else _DEFAULT_SECS_PER_CARD
        est_mins = max(1, round(avg_secs * new_count / 60)) if new_count > 0 else 0
        est_label = f"~{est_mins} min" if new_count > 0 else "—"

        rows.append({
            "topic_id": t.id,
            "name": t.name,
            "initial": t.name[0].upper(),
            "new_count": new_count,
            "total_count": total_by_topic.get(t.id, 0),
            "started_count": started_count,
            "last_label": last_label,
            "last_dt_iso": last_dt_iso,
            "est_label": est_label,
            "tag_label": _format_tags(tags_by_topic.get(t.id, [])),
            "is_fresh": started_count == 0,
        })

    return rows


def build_deck_rows(s: Session, today: str) -> list[dict]:
    """Return one row per deck with card-status stats for the All-Decks table."""
    topics = s.execute(
        select(Topic)
        .options(selectinload(Topic.questions).selectinload(Question.attempts))
        .order_by(Topic.name)
    ).scalars().all()

    rows = []
    for t in topics:
        questions = t.questions
        new = sum(1 for q in questions if q.schedule_status == "new")
        mastered = sum(1 for q in questions if q.schedule_status == "mastered")
        due = sum(1 for q in questions if is_due(q, today))

        last_practiced = None
        for q in questions:
            for a in q.attempts:
                day = a.answered_at.date().isoformat()
                if last_practiced is None or day > last_practiced:
                    last_practiced = day

        rows.append({
            "id": t.id,
            "name": t.name,
            "cards": len(questions),
            "new": new,
            "due": due,
            "mastered": mastered,
            "last_practiced": last_practiced,
        })
    return rows
