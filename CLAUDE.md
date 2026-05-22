# CLAUDE.md

Guidance for Claude Code when working on this repository.

## Project Context

A self-hosted, Quizlet-style app for practicing coding answers. Solo user, local-first. See `practice_app_plan.md` for the full spec and build order.

**Stack:** Python 3.11+, Flask, SQLAlchemy 2.x, SQLite, HTMX, Jinja templates.

## Core Principles

**Clarity over cleverness.** If a junior dev would have to stop and parse it, rewrite it. No clever one-liners, no nested ternaries, no implicit magic.

**Small, single-purpose units.** Functions do one thing. Modules own one concern. If a function needs an "and" to describe it, split it.

**Make the data flow obvious.** Prefer pure functions that take inputs and return outputs over functions that mutate hidden state. Keep I/O (DB, HTTP, filesystem) at the edges; keep logic in the middle pure and testable.

**Write the test first when the logic is non-trivial.** Especially for `matcher.py` and `parser.py` — these have edge cases you won't think of until you write the tests.

**No premature abstraction.** Don't build a plugin system for one plugin. Don't add a config file for one constant. Wait until you have three concrete cases before generalizing.

## Code Standards

### Python style

- **Formatter:** `ruff format` (or `black`). Run before every commit.
- **Linter:** `ruff check` with defaults plus `E`, `F`, `I`, `UP`, `B`, `SIM`, `PL`.
- **Type hints:** required on all function signatures (parameters and return). Use modern syntax: `list[int]` not `List[int]`, `str | None` not `Optional[str]`.
- **Docstrings:** required on public functions and classes. One-line summary minimum; add Args/Returns/Raises if non-obvious. Skip docstrings on trivial helpers.
- **Naming:** `snake_case` for functions/variables, `PascalCase` for classes, `SCREAMING_SNAKE_CASE` for module-level constants. Be specific — `parse_bulk_cards` not `parse`, `normalized_answer` not `data`.
- **Imports:** stdlib, then third-party, then local. Absolute imports only inside the package. No wildcard imports.
- **Line length:** 100 chars. Wrap long lines deliberately, not via backslash continuation.

### Function design

- Max ~30 lines per function as a soft ceiling. If it's longer, look for a split.
- Max 4 positional parameters. Beyond that, take a dataclass or dict.
- Return early to reduce nesting. Avoid pyramids of `if`/`else`.
- Don't return mixed types (`str | None | list`) — pick one shape, use exceptions or sentinel objects for errors.
- Avoid mutable default arguments (`def f(x=[])`). Use `None` and reassign inside.

### Module boundaries

Strict separation, enforced by reviewing import graphs:

- `models.py` — SQLAlchemy ORM only. No business logic, no Flask, no normalization.
- `db.py` — engine, session, lifecycle. Nothing else.
- `matcher.py` — pure functions. Takes strings, returns strings/bools. **No DB, no Flask, no I/O.** Must be testable with zero setup.
- `parser.py` — pure functions. Takes raw text, returns parsed structures + errors. **No DB, no Flask.**
- `routes/*.py` — Flask route handlers only. Thin: parse request → call into logic modules → render template. No SQL inline; query through repository functions or model methods.
- `templates/*.html` — presentation only. No business logic in Jinja. Compute things in the view function, pass results in.
- `static/app.js` — minimal client behavior (Tab handling, timer). Keep it small enough to read in one sitting.

If a route handler is more than ~20 lines, the logic belongs in a module, not the route.

### SQLAlchemy specifics

- Use SQLAlchemy 2.x declarative style with `Mapped[...]` and `mapped_column(...)`. No legacy `Column(...)` at class level.
- All queries use `select()` and `session.execute()`. No legacy `Query` API.
- Sessions scoped per request via Flask's `g` or a context manager. Never share sessions across requests.
- No N+1 queries — use `selectinload` / `joinedload` when iterating relationships.
- Migrations: Alembic when the schema stabilizes. For early dev, `db.create_all()` is fine; mark the cutover explicitly in a commit.

### Error handling

- Raise specific exceptions, catch specific exceptions. Never `except Exception:` unless you re-raise or log + re-raise.
- Validation errors at the boundary (route handler) → return a 4xx with a clear message. Don't leak tracebacks to the user.
- Parser errors are **data, not exceptions** — collect them in a list and return alongside successful parses so the preview UI can show "Card 7: no Q/A separator".
- Use `logging`, not `print`. Log at appropriate levels (`debug` for flow, `info` for milestones, `warning` for recoverable, `error` for failures).

### Testing

- `pytest` with fixtures. Tests live in `tests/` mirroring the source layout (`tests/test_matcher.py`, etc.).
- **Required test coverage:**
  - `matcher.py` — every normalization rule, plus is_correct equivalence cases (tabs vs spaces, trailing whitespace, blank-line collapse, indentation strictness).
  - `parser.py` — default separators, custom separators, malformed cards, duplicates within paste, empty input, Q/A separator appearing in answer body.
- Tests use an in-memory SQLite DB (`sqlite:///:memory:`) and roll back between tests.
- Name tests by behavior: `test_normalize_collapses_consecutive_blank_lines`, not `test_normalize_1`.
- One assertion per test where reasonable. Use parametrize for tabular cases.

### Frontend (HTMX + Jinja)

- HTMX attributes belong on the element they affect. No global JS that wires up handlers.
- Server returns partial HTML for HTMX swaps — separate template files in `templates/partials/`.
- No business logic in `{% if %}` chains in templates. Compute presentation flags in the view and pass them in.
- Tailwind classes inline are fine; if a class string gets longer than ~6 utilities and repeats, factor to a CSS class.
- `static/app.js` should have no framework. Vanilla JS, ~100 lines max for v1.

## Workflow Expectations

### Before writing code

- Confirm you understand which build-order step you're on. Don't jump ahead.
- For new modules, sketch the public interface (function signatures + docstrings) before implementation.

### While writing code

- One concern per commit. "Add Question model" and "Add normalization" are two commits, not one.
- Tests alongside the code they test, in the same commit.
- If you find yourself copy-pasting, stop and factor.

### Before saying "done"

- `ruff format .` and `ruff check .` both clean.
- `pytest` green.
- Manually exercise the new behavior at least once (in REPL or browser, depending on the layer).
- Skim the diff yourself — read it as if you were the reviewer.

### When stuck or uncertain

- Surface the ambiguity instead of guessing. "I can normalize answer matching strictly or leniently — the spec says X but case Y is ambiguous, which do you want?" beats picking one silently.
- If you discover the plan is wrong or incomplete, say so and propose the fix before changing course.

## Anti-Patterns to Avoid

- **God modules.** No `utils.py` or `helpers.py` dumping ground. Name things by what they do.
- **Boolean parameter flags that change behavior.** `parse(text, strict=True)` → split into `parse_strict(text)` and `parse_lenient(text)` or use enums.
- **Stringly-typed data.** If a field has 3 valid values, it's an Enum, not a string.
- **Comments that explain *what* the code does.** The code shows the what. Comments are for *why*, or for non-obvious context. Delete comments that just rename the next line in English.
- **Catching exceptions to ignore them.** If you really mean to ignore it, write `# noqa: BLE001  reason: ...` and explain.
- **Reaching across module boundaries.** A route should not import `models` and write SQL inline; go through a repository function. A template should not call a model method that hits the DB.

## Out of Scope (Don't Build These Yet)

Auth, multi-user, spaced repetition (SM-2/Anki), export/import beyond the bulk paste, mobile layout, hints, tags beyond topics. Listed in the plan as "defer past v1" — keep it that way unless explicitly told otherwise.

## When in Doubt

Re-read this file. If the answer isn't here, ask before deciding.