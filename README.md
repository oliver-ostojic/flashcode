# flashcode

A self-hosted, local-first app for practicing coding knowledge and tracking LeetCode-style problem solving. Two tools in one: a flashcard practice loop and an SM-2 spaced-repetition problem tracker.

**Stack:** Python 3.11+, Flask, SQLAlchemy 2.x, SQLite, HTMX, Jinja2, Tailwind CSS (prebuilt)

---

## Features

### Flashcard Practice

- **Bulk import** — paste Q&A cards with configurable separators; preview before committing
- **Duplicate detection** — flags duplicates within the paste and against existing cards in the DB
- **Practice loop** — shuffled question queue with per-question and session timers
- **Answer grading** — normalization handles tabs, trailing whitespace, blank-line collapsing, and indentation strictly
- **Wrong-answer flow** — shows correct answer side-by-side; requires retyping before advancing
- **Missed-question modes** — `recent` (last attempt wrong), `threshold` (miss rate above N%), `last_n` (wrong in last N attempts)
- **Settings** — configure missed-question mode and thresholds; persisted in the DB

### Problem Tracker (SM-2)

- **Problem library** — store problems with title, number, URL, difficulty, description, key insight, pattern/approach, and optimal time/space complexity
- **Attempt logging** — record time taken, hint usage, edge cases met, runtime/space ideal
- **Automatic grading** — 6-point scoring system:
  - Hint penalty: syntax hint −1, solution hint → immediate Fail
  - Time: ≤ baseline → +2, ≤ 150% baseline → +1
  - Edge cases: all +2, most +1
  - Runtime ideal: +1 · Space ideal: +1
  - Thresholds: ≤1 Fail · 2–3 Hard · 4–5 Good · 6 Easy
- **SM-2 scheduling** — grade maps to quality (Fail=2, Hard=3, Good=4, Easy=5); drives interval and ease factor
- **Review queue** — due/overdue problems surfaced on the overview; next-review date can be manually overridden
- **Problem detail** — stats row shows next review, interval, avg grade, reps, and ease factor; full attempt history
- **Calendar heatmap** — attempt activity by day
- **Edit / delete attempts** — bulk delete with schedule replay so SM-2 state stays consistent
- **Tag support** — topic tags per problem
- **Configurable baselines** — per-difficulty time baselines and mastery threshold in tracker settings

---

## Project Layout

```
practice/
├── app.py                        # Flask app factory + blueprint registration
├── models.py                     # SQLAlchemy models (flashcard side)
├── db.py                         # Engine, session, lifecycle
├── matcher.py                    # Answer normalization & comparison (pure)
├── parser.py                     # Bulk-import parsing (pure)
├── routes/
│   ├── import_.py                # Bulk import flow
│   └── practice.py               # Practice session loop
├── tracker/
│   ├── models.py                 # Problem, Attempt, TrackerConfig ORM models
│   ├── routes.py                 # All tracker HTTP handlers
│   └── domain/
│       ├── grading.py            # Grade computation (pure)
│       ├── sm2.py                # SM-2 algorithm (pure)
│       ├── scheduler.py          # Bridges grading + SM-2 + ORM
│       ├── selectors.py          # Review queue and problem queries
│       ├── attempts.py           # Attempt log/edit/delete logic
│       ├── problems.py           # Problem CRUD logic
│       ├── calendar.py           # Heatmap data
│       ├── config.py             # Tracker settings logic
│       ├── dates.py              # Date arithmetic helpers
│       ├── validate.py           # Input validation
│       └── result.py             # Result type
├── templates/
│   ├── base.html
│   ├── practice.html
│   ├── practice_resume.html
│   ├── settings.html
│   ├── _practice_wrong.html
│   ├── _practice_fill_wrong.html
│   └── tracker/
│       ├── index.html            # Overview + review queue
│       ├── problem.html          # Problem detail + attempt history
│       ├── add_problem.html
│       ├── edit_problem.html
│       ├── add_attempt.html
│       ├── edit_attempt.html
│       ├── view_attempt.html
│       ├── settings.html
│       ├── _calendar.html
│       ├── _review_queue_inner.html
│       └── _macros.html
├── static/
│   ├── app.js                    # Tab handling, timers, HTMX helpers
│   └── styles.css
└── tests/
    ├── test_matcher.py
    ├── test_blanker.py
    ├── test_grading.py
    └── test_tracker_sm2.py
```

---

## Getting Started

```bash
# Install dependencies
pip install -r requirements.txt

# Run
flask --app practice/app.py run

# Tests
pytest practice/tests/
```

The SQLite database (`practice.db`) is created automatically on first run. No migrations needed for local dev — schema is created via `db.create_all()`.

---

## Styling (Tailwind CSS)

Styles are **prebuilt** into `practice/static/tailwind.css` (committed) using the standalone Tailwind v3 CLI — no Node or `npm` required. The CDN is intentionally not used (it causes a flash of unstyled content on first paint).

The build binary (`bin/tailwindcss`) is gitignored. Download it once per machine:

```bash
# macOS arm64 — see github.com/tailwindlabs/tailwindcss/releases for other platforms
curl -sL -o bin/tailwindcss \
  https://github.com/tailwindlabs/tailwindcss/releases/download/v3.4.17/tailwindcss-macos-arm64
chmod +x bin/tailwindcss
```

Rebuild the CSS whenever you add or change utility classes in templates, `app.js`, or `.py` files:

```bash
# one-off (minified)
./bin/tailwindcss -i practice/static/tailwind.src.css -o practice/static/tailwind.css --minify

# watch during development
./bin/tailwindcss -i practice/static/tailwind.src.css -o practice/static/tailwind.css --watch
```

Scanned paths and theme overrides (custom fonts) live in `tailwind.config.js`.

---

## SM-2 Scheduling

Grades map to SM-2 quality values. On every attempt:

- **Failed** (q=2): resets repetition counter to 0, interval back to 1 day
- **Hard** (q=3): advances reps, next interval follows SM-2 progression, ease factor decreases
- **Good** (q=4): standard SM-2 progression, ease factor unchanged
- **Easy** (q=5): standard SM-2 progression, ease factor increases

First two successful reviews always produce 1-day then 6-day intervals regardless of grade. From the third review onward: `interval = round(interval × ease_factor)`. A problem is marked **mastered** once its interval exceeds the configured mastery threshold (default 180 days).
