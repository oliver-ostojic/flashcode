# Patterns & Solutions — Build Plan

Status: **in progress**. Steps 1–3 are built and shipped.

- **Step 1 done** (2026-06-20): `Pattern`, `Subpattern`, `Solution` models + Backtracking seed + `Problem.solutions` 1:N relationship.
- **Step 2 done** (2026-06-20): `domain/markdown.py` + Jinja filter + Pygments CSS.
- **Step 3 done** (2026-06-20): `domain/patterns.py` + patterns index + pattern detail (read-only cheatsheet).
- **Problem detail redesign done** (2026-06-20): `tracker/problem.html` rebuilt with Cohere design system; solutions section renders `Problem.solutions` derivation ladders.

## 1. Goal

Add a **Patterns** section to the tracker that captures algorithmic patterns deeply
enough to *re-derive* solutions, not memorize them. It does this by separating two
distinct skills:

1. **Recognition** — what cues in a problem map to which pattern. (Cheatsheet pages.)
2. **Derivation** — *why* a pattern is the natural answer and how to rebuild it from a
   blank page. (Solution "derivation ladders.")

The structure that ties them together:

```
Pattern  ──1:N──>  Subpattern  ──N:M──>  Problem  ──1:N──>  Solution
(Backtracking)     (Subsets)             (Subset XOR)        (optimal code + derivation)
```

The nesting *is* the mental model: a subpattern hangs off a parent technique; a problem
is a concrete instance of a subpattern; a solution is the worked derivation.

## 2. Scope

**In scope (v1)**
- `Pattern`, `Subpattern`, `Solution` entities + join to existing `Problem`.
- `Pattern ↔ Pattern` "confusable with" discriminator links.
- Patterns nav tab, index page, pattern detail (cheatsheet), solution view.
- Server-side markdown rendering with code highlighting.
- Moving the "optimal solution" capture off the attempt form onto `Solution`.

**Out of scope (defer)**
- Editing patterns through a rich WYSIWYG. v1 edits are markdown textareas.
- Auto-suggesting a pattern from a problem's text.
- Spaced repetition *of patterns themselves* (patterns are reference, not review items — for now).
- Any change to the existing SM-2 problem/attempt scheduling.

## 3. Design decisions (the ones that matter)

**D1 — Cheatsheet body is markdown, not normalized fields.**
A cheatsheet is mostly rich prose: keyword lists, a moving-parts table, mental-model
narrative, technique checklists. Normalizing each keyword/technique into rows buys
nothing and makes editing miserable. Store these as markdown text columns; render with a
markdown engine. Only carve out structure where it earns cross-linking or learning value
(see D2, D3).

**D2 — "Template variations" are Subpatterns, not prose.**
The "Quick template variations" section of a cheatsheet (Fixed-size combinations,
Permutations…) is rendered *from* the pattern's `Subpattern` rows, not hand-written. Each
subpattern owns its template code + a one-line "tell." Same rows link to problems. One
source of truth, two uses.

**D3 — "Don't confuse with" is a structured Pattern↔Pattern link.**
The single highest-value structure. A self-referential many-to-many with a `discriminator`
note per link ("Permutations? order matters → `used[]`, not a start index"). This directly
attacks pattern-blur, the main driver of the "I'm just memorizing" feeling.

**D4 — Patterns are separate from TopicTags.**
`TopicTag` stays freeform for filtering/search. Pattern/Subpattern is a small, curated,
deliberately-maintained taxonomy. Do not overload tags to do both.

**D5 — Keep `Problem.true_pattern` / `key_insight`.**
Those stay as problem-level notes. The derivation lives on `Solution` (a problem can have a
brute-force solution and an optimal solution, each with its own ladder + complexity).

**D6 — Open question for review:** does a `Solution` *require* a linked `Subpattern`, or is
it optional? Optional = taxonomy is a nice-to-have; required = taxonomy is mandatory
scaffolding. **Recommendation: optional FK**, so solutions can exist before the taxonomy is
fully built out.

## 4. Data model

New tables, all prefixed `tracker_` to match the existing tracker schema. SQLAlchemy 2.x
declarative, `Mapped[...]` / `mapped_column(...)`, consistent with `tracker/models.py`.

### Pattern (`tracker_pattern`)
| column | type | notes |
|---|---|---|
| id | int pk | |
| name | str(100) unique | "Backtracking — subsets & combinations" |
| slug | str(100) unique | url-safe, e.g. `backtracking-subsets` |
| one_liner | str(255) | mental model in one sentence (shown on index card) |
| recognition_cues | Text (md) | section 1 keyword list |
| mental_model | Text (md) | section 3 narrative + habits |
| core_idea | Text (md) | section 2 prose + moving-parts table |
| base_template | Text | canonical code block (raw, fenced in render) |
| techniques | Text (md) | section 4 ordered checklist |
| order | int | manual sort on index |
| created_at / updated_at | datetime | as elsewhere |

### Subpattern (`tracker_subpattern`)
| column | type | notes |
|---|---|---|
| id | int pk | |
| pattern_id | int fk → tracker_pattern | |
| name | str(100) | "Fixed-size combinations" |
| description | Text (md) | |
| template | Text | code variation block |
| tell | str(255) | the one-line distinguishing cue |
| record_rule | str(255) | "record when len(path)==k" (optional) |
| order | int | |

### Solution (`tracker_solution`)
| column | type | notes |
|---|---|---|
| id | int pk | |
| problem_id | int fk → tracker_problem | |
| subpattern_id | int fk → tracker_subpattern, nullable | per D6 |
| approach_name | str(120) | "Iterative DP", "Backtracking" |
| time_complexity | str(64) | "O(n·2^n)" |
| space_complexity | str(64) | |
| code | Text | the optimal solution code |
| is_primary | bool | the canonical solution for this problem |
| order | int | |
| **derivation ladder** | | the anti-memorization core |
| d_bruteforce | Text (md) | naive approach + its complexity |
| d_bottleneck | Text (md) | what's wasteful |
| d_insight | Text (md) | the "aha" that removes it |
| d_pattern_link | Text (md) | how the insight *is* the pattern's mechanism |
| d_invariant | Text (md) | why it's correct |
| created_at / updated_at | datetime | |

### Join tables
- `tracker_subpattern_problem` (subpattern_id, problem_id) — composite pk, mirrors
  `tracker_problem_topic_tag`.
- `tracker_pattern_confusable` (pattern_id, confused_with_id, discriminator Text) —
  self-referential; store one row per directed pair (render both directions, or store both
  rows — decide at build; recommend storing both directions for simpler queries).

### Relationships
- `Pattern.subpatterns` (1:N, cascade delete, ordered by `order`).
- `Subpattern.problems` / `Problem.subpatterns` (N:M via join).
- `Problem.solutions` (1:N, cascade delete, ordered `is_primary desc, order`).
- `Solution.subpattern` (N:1, optional).
- `Pattern.confusable_with` (self-referential N:M with `discriminator`).

## 5. Migrations

Two mechanisms already in use, both apply cleanly:
- **New tables** are created automatically by `Base.metadata.create_all` in `init_db`
  (`practice/db.py`). Just defining the models is enough — no migration entry needed.
- **No `ALTER` needed** since we add no columns to existing tables. (`Problem` is untouched;
  we relate via new join/child tables.)

So: define models → tables appear on next boot. Add a `_seed_patterns` step only if we want
starter content (see §9).

## 6. Module layout

Follow the tracker's existing `domain/` + thin-route convention. Logic in domain modules
returning `Result`; routes parse request → call domain → render.

```
practice/tracker/
  models.py                 # + Pattern, Subpattern, Solution, joins
  domain/
    patterns.py             # CRUD + queries for Pattern/Subpattern/confusable links
    solutions.py            # CRUD for Solution (+ derivation fields)
    markdown.py             # render_markdown(text) -> safe HTML (shared helper)
  routes.py                 # + pattern/solution routes (or split, see note)
templates/tracker/
  patterns/
    index.html              # pattern gallery
    detail.html             # the cheatsheet
    _subpattern.html        # accordion item partial (HTMX expand)
    _confusable.html        # discriminator callout partial
    solution.html           # derivation-ladder view
    _solution_step.html     # one ladder rung (progressive reveal partial)
    form_pattern.html       # markdown-textarea editor
    form_solution.html      # solution + derivation editor
```

Note: `routes.py` is already large. Recommend a **second blueprint** `patterns_bp`
(`url_prefix="/tracker/patterns"`) in `practice/tracker/patterns_routes.py`, registered in
`app.py` alongside `tracker_bp`. Keeps the cheatsheet routes from bloating the existing file
and respects the CLAUDE.md "thin routes / one concern per module" rule.

## 7. Routes

| method | path | purpose |
|---|---|---|
| GET | `/tracker/patterns/` | index gallery |
| GET | `/tracker/patterns/<slug>` | cheatsheet detail |
| GET/POST | `/tracker/patterns/new` · `/<slug>/edit` | pattern editor |
| POST | `/tracker/patterns/<slug>/subpatterns` | add subpattern |
| POST | `/tracker/patterns/<slug>/confusable` | link a confusable pattern + discriminator |
| GET | `/tracker/problems/<id>/solutions` | solutions for a problem (or inline on problem page) |
| GET/POST | `/tracker/problems/<id>/solutions/new` · `/solutions/<sid>/edit` | solution editor |
| (delete routes mirror the tracker's existing pattern) | | |

Cross-links to wire in existing pages:
- Problem detail page → list its `Solution`s + its `Subpattern`(s) (breadcrumb up to pattern).
- Attempt form → **remove** the per-attempt optimal-solution entry; link to the problem's
  `Solution` instead (D5). Confirm exactly which current fields move before deleting.

## 8. Visual system & markdown rendering

### 8a. Design system — locked

The Patterns UI is built on the **Cohere DESIGN.md** system (`DESIGN-cohere.md`), with
open-source font substitutes and a code-block component already folded in. Treat the
DESIGN.md as the source of truth for tokens, type scale, and component recipes; hand it to
the design/build step before writing any UI.

**Fonts (locked, all on Google Fonts):**
- Display → **Space Grotesk** 400 (carved, monospaced-feeling — carries the headlines).
- Body/UI → **Inter** 400/500/600.
- Code & mono labels → **JetBrains Mono** 400/500.

Add the `@import` from the DESIGN.md's Font Family section to the global stylesheet. The repo
already uses Tailwind (`tailwind.config.js`, `static/tailwind.css`) — implement the Cohere
tokens by **extending the Tailwind theme** (colors, radius, spacing, fontFamily) rather than
hand-rolling CSS, so component classes stay token-referenced.

**Component mapping — our entities onto Cohere recipes:**

| Our surface | Cohere component | Notes |
|---|---|---|
| Patterns index cards | `capability-card` / `product-card` | name + one-liner + progress; flat, hairline-bordered |
| Pattern detail page shell | white `canvas` with `section` (80px) rhythm | one oversized headline, then restrained body |
| "Don't confuse with" callout | `dark-feature-band` (deep-green) or stone block | make it visually distinct per the design brief |
| Recognition cues / techniques | unframed rows + `hairline` rules | Cohere favors rules over boxes |
| Subpattern accordion item | `product-card` (soft-stone) | each holds a code template + tell |
| Code templates (light surface) | **`code-block`** | the JetBrains Mono editorial surface |
| Code inside a card/accordion | **`code-block-inset`** | soft-stone, nested |
| Solution code on a dark band | **`code-block-dark`** | near-black, for derivation ladder on dark sections |
| Complexity badges (time/space) | `badge-pill` / `mono-label` | uppercase mono labels |
| Editor forms | `contact-form-card` + `text-input` | markdown textareas in a rounded white card |

### 8b. Markdown rendering

New dependency. Decision to lock once:
- `markdown` library with extensions: `fenced_code`, `tables`, `codehilite` (Pygments),
  `sane_lists`.
- Sanitize output with `bleach` (allowlist tags/attrs) — content is self-authored but we
  still escape to avoid accidental breakage.
- Expose as a Jinja filter `markdown` (mirrors the existing `render_inline` filter
  registered in `app.py`), implemented in `domain/markdown.py` so it's unit-testable.
- Pygments CSS: generate a `static/` stylesheet whose colors match the **`code-block`**
  tokens (ink text on white/`canvas`, `JetBrains Mono`) for light surfaces, plus a dark
  variant matching **`code-block-dark`** (`on-dark` text on `primary` #17171c) for code on
  dark bands. Don't ship Pygments' stock theme — it'll clash with the Cohere palette.

Render-time, not store-time (store raw markdown; render on display) so edits stay editable.

## 9. Seeding (optional, recommended)

Mirror `_seed_tracker`: a `_seed_patterns(db_url)` that inserts the Backtracking cheatsheet
from the worked example as the first real Pattern + its Subpatterns (Subsets, Fixed-size
combinations, Permutations) + the permutation/subset discriminator. Gives a non-empty,
realistic page to design and test against on first boot. Idempotent (skip if any Pattern
exists).

## 10. Testing

Per CLAUDE.md + testing rules. In-memory SQLite, behavior-named tests.
- `domain/markdown.py` — fenced code renders, tables render, raw HTML is escaped/sanitized,
  code highlighting wraps in expected spans.
- `domain/patterns.py` — create pattern, add subpattern (ordering), confusable link stores
  discriminator, slug uniqueness/collision, cascade delete removes subpatterns.
- `domain/solutions.py` — create solution with derivation fields, `is_primary` ordering,
  optional subpattern FK (D6), cascade delete with problem.
- Route smoke tests — index renders, detail 404s on bad slug, editor round-trips markdown.

## 11. Build order

1. ~~Models + relationships + (optional) seed. Boot, confirm tables exist.~~ **done**
2. ~~`domain/markdown.py` + filter + Pygments CSS + tests.~~ **done**
3. ~~`domain/patterns.py` + index + detail (read-only, render seeded content).~~ **done**
4. Pattern/subpattern/confusable editors. *(next)*
5. `domain/solutions.py` + solution view (derivation ladder) + editor. *(commit)*
6. Cross-links: problem page ↔ solutions/subpatterns; retire attempt-form optimal entry. *(commit)*
7. Nav tab + any index polish. *(commit)*

Each step is independently shippable and leaves the app working.

## 12. Risks / things to watch

- **`routes.py` bloat** — mitigated by the separate `patterns_bp`.
- **Confusable direction** — decide one-row-per-pair vs. both-directions early; it changes
  queries and the editor.
- **Attempt-form migration** — deleting the per-attempt optimal field is the only
  destructive change; verify no existing data/templates depend on it first.
- **Markdown XSS** — self-authored, but still sanitize; never `| safe` raw user text.
