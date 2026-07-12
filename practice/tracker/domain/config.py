"""Tag and config management, plus first-run seeding."""

from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session

from practice.tracker.domain.result import Result, err, ok
from practice.tracker.domain.validate import validate_umpire_section
from practice.tracker.models import (
    Attempt,
    AttemptUmpireNote,
    MistakeTag,
    Problem,
    TopicTag,
    TrackerConfig,
    UmpireSection,
)

_DEFAULT_TOPIC_TAGS = [
    "Array", "String", "Hash Map", "Two Pointers", "Sliding Window",
    "Binary Search", "Stack", "Linked List", "Tree", "Graph", "DP",
    "Greedy", "Heap",
]

_DEFAULT_MISTAKE_TAGS = [
    "Off-by-one", "Wrong data structure", "Missed edge case",
    "TLE", "Couldn't recall pattern", "Logic error", "Syntax/API slip",
]

_DEFAULT_UMPIRE_SECTIONS = [
    {"label": "Understand", "input_type": "text", "order": 0},
    {"label": "Match",      "input_type": "text", "order": 1},
    {"label": "Plan",       "input_type": "text", "order": 2},
    {"label": "Implement",  "input_type": "code", "order": 3},
    {"label": "Review",     "input_type": "text", "order": 4},
    {"label": "Evaluate",   "input_type": "text", "order": 5},
]


def get_config(s: Session) -> TrackerConfig:
    """Return the singleton config row, creating it with defaults if absent."""
    config = s.execute(select(TrackerConfig)).scalar_one_or_none()
    if config is None:
        config = TrackerConfig()
        s.add(config)
        s.commit()
    return config


def seed_defaults(s: Session) -> None:
    """Populate tags, UMPIRE sections, and config on first run. Idempotent."""
    get_config(s)

    if s.execute(select(TopicTag)).first() is None:
        for name in _DEFAULT_TOPIC_TAGS:
            s.add(TopicTag(name=name))

    if s.execute(select(MistakeTag)).first() is None:
        for name in _DEFAULT_MISTAKE_TAGS:
            s.add(MistakeTag(name=name))

    if s.execute(select(UmpireSection)).first() is None:
        for sec in _DEFAULT_UMPIRE_SECTIONS:
            s.add(UmpireSection(**sec))

    s.commit()


# ── Topic tags ────────────────────────────────────────────────────────────────

_VALID_COLORS = ("coral", "green")


def add_topic_tag(s: Session, name: str, color_category: str = "coral") -> Result:
    """Add a new topic tag. Fails if the name is blank or already exists."""
    name = name.strip()
    if not name:
        return err("Tag name is required.")
    if color_category not in _VALID_COLORS:
        color_category = "coral"
    existing = s.execute(select(TopicTag).where(TopicTag.name == name)).scalar_one_or_none()
    if existing:
        return err(f"Topic tag '{name}' already exists.")
    tag = TopicTag(name=name, color_category=color_category)
    s.add(tag)
    s.commit()
    return ok(tag)


def update_topic_tag_color(s: Session, tag_id: int, color_category: str) -> Result:
    """Update the color category of a topic tag."""
    if color_category not in _VALID_COLORS:
        return err(f"Color must be one of: {', '.join(_VALID_COLORS)}.")
    tag = s.get(TopicTag, tag_id)
    if tag is None:
        return err("Topic tag not found.")
    tag.color_category = color_category
    s.commit()
    return ok(tag)


def remove_topic_tag(s: Session, tag_id: int) -> Result:
    """Remove a topic tag. Blocked if any problems reference it."""
    tag = s.get(TopicTag, tag_id)
    if tag is None:
        return err("Topic tag not found.")
    referencing = [p.id for p in tag.problems]
    if referencing:
        return err(f"Tag is used by problem(s): {referencing}. Remove it from those problems first.")
    s.delete(tag)
    s.commit()
    return ok()


# ── Mistake tags ──────────────────────────────────────────────────────────────

def add_mistake_tag(s: Session, name: str) -> Result:
    """Add a new mistake tag. Fails if the name is blank or already exists."""
    name = name.strip()
    if not name:
        return err("Tag name is required.")
    existing = s.execute(
        select(MistakeTag).where(MistakeTag.name == name)
    ).scalar_one_or_none()
    if existing:
        return err(f"Mistake tag '{name}' already exists.")
    tag = MistakeTag(name=name)
    s.add(tag)
    s.commit()
    return ok(tag)


def remove_mistake_tag(s: Session, tag_id: int) -> Result:
    """Remove a mistake tag. Blocked if any attempts reference it."""
    tag = s.get(MistakeTag, tag_id)
    if tag is None:
        return err("Mistake tag not found.")
    referencing = [a.id for a in tag.attempts]
    if referencing:
        return err(f"Tag is used by attempt(s): {referencing}. Remove it from those attempts first.")
    s.delete(tag)
    s.commit()
    return ok()


# ── UMPIRE sections ───────────────────────────────────────────────────────────

def add_umpire_section(s: Session, data: dict) -> Result:
    """Add a UMPIRE section. Appended after existing sections."""
    errors = validate_umpire_section(data)
    if errors:
        return err(*errors)
    max_order = s.execute(
        select(UmpireSection.order).order_by(UmpireSection.order.desc())
    ).first()
    next_order = (max_order[0] + 1) if max_order else 0
    section = UmpireSection(
        label=data["label"].strip(),
        input_type=data.get("input_type", "text"),
        visible=True,
        order=next_order,
    )
    s.add(section)
    s.commit()
    return ok(section)


def update_umpire_section(s: Session, section_id: int, data: dict) -> Result:
    """Update label, input_type, or visibility of a UMPIRE section."""
    section = s.get(UmpireSection, section_id)
    if section is None:
        return err("Section not found.")
    errors = validate_umpire_section(data)
    if errors:
        return err(*errors)
    section.label = data["label"].strip()
    section.input_type = data.get("input_type", section.input_type)
    if "visible" in data:
        section.visible = bool(data["visible"])
    s.commit()
    return ok(section)


def remove_umpire_section(s: Session, section_id: int) -> Result:
    """Remove a UMPIRE section and all notes written in it."""
    section = s.get(UmpireSection, section_id)
    if section is None:
        return err("Section not found.")
    s.delete(section)
    s.commit()
    return ok()


# ── Baselines ─────────────────────────────────────────────────────────────────

def update_baselines(
    s: Session,
    easy: int,
    medium: int,
    hard: int,
    mastery_threshold_days: int,
) -> Result:
    """Update the time baselines and mastery threshold used by the SM-2 scheduler."""
    if any(v < 0 for v in (easy, medium, hard)):
        return err("Baselines must be non-negative.")
    if mastery_threshold_days < 1:
        return err("Mastery threshold must be at least 1 day.")
    config = get_config(s)
    config.baseline_easy = easy
    config.baseline_medium = medium
    config.baseline_hard = hard
    config.mastery_threshold_days = mastery_threshold_days
    s.commit()
    return ok(config)


def update_goal_targets(s: Session, easy: int, medium: int, hard: int) -> Result:
    """Update the personal goal problem counts per difficulty."""
    if any(v < 0 for v in (easy, medium, hard)):
        return err("Goal targets must be non-negative.")
    config = get_config(s)
    config.goal_easy = easy
    config.goal_medium = medium
    config.goal_hard = hard
    s.commit()
    return ok(config)


def update_scheduling(
    s: Session,
    *,
    baseline_easy: int,
    baseline_medium: int,
    baseline_hard: int,
    mastery_threshold_days: int,
    sm2_start_ease: float,
    sm2_min_ease: float,
    sm2_easy_bonus: float,
    sm2_first_interval: int,
    sm2_second_interval: int,
    sm2_interval_mod: float,
) -> Result:
    """Save all scheduling parameters (grade thresholds + SM-2) in one call."""
    if any(v < 0 for v in (baseline_easy, baseline_medium, baseline_hard)):
        return err("Grade thresholds must be non-negative.")
    if mastery_threshold_days < 1:
        return err("Mastery threshold must be at least 1 day.")
    if sm2_min_ease < 1.0:
        return err("Minimum ease must be at least 1.0.")
    if sm2_start_ease < sm2_min_ease:
        return err("Starting ease must be at or above the minimum ease.")
    if sm2_easy_bonus < 1.0:
        return err("Easy bonus must be at least 1.0.")
    if sm2_first_interval < 1:
        return err("First interval must be at least 1 day.")
    if sm2_second_interval < sm2_first_interval:
        return err("Second interval must be greater than the first interval.")
    if sm2_interval_mod <= 0:
        return err("Interval modifier must be positive.")

    config = get_config(s)
    config.baseline_easy = baseline_easy
    config.baseline_medium = baseline_medium
    config.baseline_hard = baseline_hard
    config.mastery_threshold_days = mastery_threshold_days
    config.sm2_start_ease = sm2_start_ease
    config.sm2_min_ease = sm2_min_ease
    config.sm2_easy_bonus = sm2_easy_bonus
    config.sm2_first_interval = sm2_first_interval
    config.sm2_second_interval = sm2_second_interval
    config.sm2_interval_mod = sm2_interval_mod
    s.commit()
    return ok(config)
