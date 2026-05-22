# Coding Practice App — Implementation Plan
 
A self-hosted, Quizlet-style app for practicing code answers. Solo user, local-first.
 
## Stack
 
- **Backend:** Python 3.11+, Flask, SQLAlchemy 2.x
- **Database:** SQLite (file-based, zero setup)
- **Frontend:** Server-rendered Jinja templates + HTMX for partial updates + small bits of vanilla JS for the textarea behavior and timer
- **Styling:** Tailwind via CDN (no build step) or plain CSS — your call
- **Run:** `flask run` locally on port 5000
## Project Layout
 
```
practice/
├── app.py                  # Flask app factory, route registration
├── models.py               # SQLAlchemy models
├── db.py                   # DB session/engine setup
├── matcher.py              # Answer normalization & comparison
├── parser.py               # Bulk-import parsing logic
├── routes/
│   ├── __init__.py
│   ├── topics.py           # CRUD for topics
│   ├── import_.py          # Bulk import flow
│   ├── practice.py         # Practice session loop
│   └── stats.py            # Session results & history
├── templates/
│   ├── base.html
│   ├── index.html              # Home: list topics, start session, import
│   ├── import_form.html        # Paste textarea + separator config
│   ├── import_preview.html     # Parsed cards w/ inline edit, duplicate flags
│   ├── practice.html           # The question/answer screen
│   ├── practice_result.html    # HTMX partial: correct/wrong feedback
│   ├── session_summary.html    # End-of-session stats
│   └── stats.html              # Lifetime stats per topic/question
├── static/
│   ├── app.js              # Tab-key handling, timer, focus management
│   └── styles.css
├── practice.db             # SQLite file (gitignored)
└── requirements.txt
```
 
## Data Model
 
### Topic
| Field | Type | Notes |
|---|---|---|
| id | int PK | |
| name | str unique | e.g. "Python Lists" |
| created_at | datetime | |
 
### Question
| Field | Type | Notes |
|---|---|---|
| id | int PK | |
| topic_id | int FK → Topic | |
| prompt | text | The question |
| answer | text | Canonical form: 4-space indents, no trailing whitespace, no leading/trailing blank lines |
| created_at | datetime | |
 
### PracticeSession
| Field | Type | Notes |
|---|---|---|
| id | int PK | |
| started_at | datetime | |
| ended_at | datetime nullable | Set when session is finished/abandoned |
| total_seconds | int nullable | Computed at end |
| mode | str | `"normal"` or `"missed_review"` |
| missed_mode | str nullable | `"recent"` / `"threshold"` / `"last_n"` — only set when mode is `missed_review` |
 
### SessionTopic (many-to-many)
| Field | Type | Notes |
|---|---|---|
| session_id | int FK → PracticeSession | composite PK with topic_id |
| topic_id | int FK → Topic | |
 
### QuestionAttempt
| Field | Type | Notes |
|---|---|---|
| id | int PK | |
| session_id | int FK → PracticeSession | |
| question_id | int FK → Question | |
| was_correct_first_try | bool | The key stat |
| num_attempts | int | How many tries (1 if got it; 2 if wrong then retyped correctly) |
| time_seconds | float | Time on this question from prompt-shown to first-submit |
| answered_at | datetime | |
 
**Why a separate `QuestionAttempt` table:** preserves history per session, supports lifetime aggregates, and lets you compute any "missed questions" definition with a query rather than hard-coding it into a column.
 
## Answer Normalization (`matcher.py`)
 
Apply this to both the stored answer (at import time) and the user's submitted answer (at compare time):
 
1. Replace all tab characters with 4 spaces
2. Strip trailing whitespace from every line
3. Collapse runs of blank lines down to a single blank line
4. Strip leading and trailing blank lines from the whole string
5. Leave leading indentation strictly intact
```python
def normalize(text: str) -> str:
    text = text.replace("\t", "    ")
    lines = [line.rstrip() for line in text.split("\n")]
    # collapse multiple blank lines
    collapsed = []
    prev_blank = False
    for line in lines:
        is_blank = (line == "")
        if is_blank and prev_blank:
            continue
        collapsed.append(line)
        prev_blank = is_blank
    # strip leading/trailing blanks
    while collapsed and collapsed[0] == "":
        collapsed.pop(0)
    while collapsed and collapsed[-1] == "":
        collapsed.pop()
    return "\n".join(collapsed)
 
def is_correct(user_answer: str, stored_answer: str) -> bool:
    return normalize(user_answer) == normalize(stored_answer)
```
 
## Bulk Import (`parser.py`)
 
### Input form fields
- **Topic** — text input. Autocomplete from existing topics; if name is new, create it. If existing, append cards.
- **Card separator** — default: blank line (`\n\n`). Custom string allowed (e.g. `---`).
- **Q/A separator** — default: tab. Custom string allowed (e.g. ` :: `).
- **Paste area** — large textarea.
### Parser behavior
- Split input by card separator
- For each card: split on the **first** occurrence of the Q/A separator only (answer may contain it)
- Strip whitespace from question; normalize answer using the `matcher.normalize` function
- Skip empty cards silently
- Collect parse errors (no Q/A separator found, empty question, empty answer) with card index — do NOT crash
- Detect duplicates **within the paste** (same question text) and flag them
- Detect duplicates **against the database** for the chosen topic and flag them
### Preview page
- Numbered list of all parsed cards: question on left, answer (with visible whitespace via `<pre>` blocks) on right
- Inline "Edit" button per card → small form to fix the parsed result before commit
- Inline "Delete" button per card to skip it
- Banner at top showing parse errors with card numbers
- Banner showing duplicate warnings (within-paste and against-DB)
- "Import N cards" button at the bottom — only commits after explicit click
## Practice Session Flow
 
1. **Home screen**: list all topics with question counts. Checkboxes to select 1+. Plus a "Missed Questions" pseudo-topic that uses the currently configured missed-questions mode.
2. **Mode toggle** (visible on home): dropdown for missed-questions definition — `recent`, `threshold` (with input field), `last_n` (with input field). Persisted in localStorage so the choice sticks.
3. **Start session**: POST → creates `PracticeSession` and `SessionTopic` rows → redirects to practice screen.
4. **Practice screen**:
   - Build the question queue: all questions in selected topics, shuffled. (If "Missed Questions" is selected, compute the question list using the configured missed mode — see below.)
   - Display: question prompt + textarea + submit button + running session timer + progress (X of N) + current-question timer.
   - Textarea behavior (`static/app.js`):
     - Tab inserts 4 spaces
     - Shift+Tab dedents 4 spaces
     - Enter inserts a newline (does NOT submit)
     - Ctrl/Cmd+Enter submits the form
   - On submit (HTMX POST to `/practice/submit`):
     - Server normalizes input, compares to stored answer
     - **If correct on first try:** record `QuestionAttempt(was_correct_first_try=True, num_attempts=1, time_seconds=...)`, swap in a brief "✓ Correct" partial, auto-advance after ~600ms
     - **If wrong:** record nothing yet, swap in a partial that shows the correct answer side-by-side with the user's answer, plus a new textarea labeled "Type it correctly". On successful retype, record `QuestionAttempt(was_correct_first_try=False, num_attempts=2, time_seconds=<first-attempt time>)` and advance.
5. **End of session**: when the queue is empty, set `ended_at` and `total_seconds`, render summary page.
## Missed-Questions Modes
 
The "Missed Questions" pseudo-topic computes its question list at session start using whichever mode is configured:
 
- **`recent`** (most recent attempt was wrong): for each question that has ever been attempted, find its most recent `QuestionAttempt`; include if `was_correct_first_try == False`.
- **`threshold`**: for each question, compute miss rate = `count(was_correct_first_try=False) / count(*)` across all attempts; include if rate > configured threshold (e.g. 0.3) AND total attempts >= some minimum (e.g. 3) to avoid noise.
- **`last_n`**: for each question, look at its last N attempts; include if any of them was `was_correct_first_try=False`.
Each mode is a single SQL query — keep them in `routes/practice.py` or factor into a small `missed.py` module.
 
## Stats Page
 
- Per topic: total questions, lifetime accuracy %, avg time per question
- Per question (drill-down): all attempts ever, sparkline of correct/wrong over time
- Per session (from summary page): N questions, X correct first try, total time, avg time per question, list of missed questions with the correct answers shown
## Niceties Confirmed for v1
 
- ✅ Duplicate detection in preview (both within-paste and against-DB)
- ✅ Edit-in-preview (fix cards before commit)
- ✅ Bulk-add to existing topic (topic autocomplete; new name → create, existing → append)
- ⏭️ Multi-topic-in-one-paste — keep parser flexible enough to add later but skip for v1
## Build Order
 
1. **Models + DB setup** — `models.py`, `db.py`, alembic or just `db.create_all()` for now. Confirm schema by creating a Topic and Question manually in a REPL.
2. **`matcher.py` + unit tests** — normalize + is_correct. Test edge cases: tabs, trailing spaces, blank-line collapsing, indent strictness.
3. **`parser.py` + unit tests** — bulk parse with default and custom separators, error collection, duplicate detection.
4. **Import flow UI** — form → preview → commit. Get real data in.
5. **Practice loop** — start session, question screen with HTMX submit, correct/wrong partials, advance logic. Use seed data from step 4.
6. **Textarea JS** — Tab/Shift+Tab/Ctrl+Enter handling. Should be ~30 lines.
7. **Timer** — session-level and per-question. Vanilla JS, displayed in the header.
8. **Missed-questions modes** — implement all three queries, toggle in UI, persist choice in localStorage.
9. **Session summary page**.
10. **Stats page** — start simple (per-topic accuracy and avg time), add per-question drill-down later.
## Things to Defer Past v1
 
- Auth / multi-user (you're the only user)
- Spaced repetition scheduling (SM-2 / Anki-style) — different problem from "missed review"
- Export / backup (SQLite file is the backup)
- Mobile-optimized layout
- Hint system
- Question categories beyond topic (tags)