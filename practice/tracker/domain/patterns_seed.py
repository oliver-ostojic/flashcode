"""Seed the first real Pattern (Backtracking) so the cheatsheet UI has content.

Idempotent: does nothing if any Pattern already exists. The Subsets subpattern is
linked to an existing "subset XOR" problem when one is present in the database.
"""

from __future__ import annotations

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from practice.tracker.models import Pattern, Problem, Subpattern

_RECOGNITION_CUES = """\
When a problem says any of these, jump to *backtracking with a start index*:

- "all subsets" / "all possible subsets" / "the power set"
- "all combinations" / "all ways to choose"
- "every group of size k" / "choose k from n"
- "all subsequences" (non-contiguous picks)
- "sum / count / XOR over all subsets"
- anything where the answer is built from **every possible selection** of elements,
  and **order within a selection doesn't matter**
"""

_MENTAL_MODEL = """\
Picture the elements on a shelf in order. You walk left to right. At each item you may
take it, then keep walking forward — you can never walk back for an item you've passed.
`i` = "where I am on the shelf right now."

Two non-negotiable habits flow from this:

- **Record at the top of the call**, not at a base case — in subset problems *every*
  node (every partial selection, including the empty one) is itself a valid subset.
- **append → recurse → pop** — you reuse one shared `path` list, so you must undo your
  choice before the loop tries the next sibling.
"""

_CORE_IDEA = """\
Build each selection incrementally by walking the list left to right. At each call,
decide which element to add next, recurse, then undo it and try the next one.

The three moving parts:

| Part | What it is | Why it's there |
|---|---|---|
| `i` (start index) | smallest index still allowed to pick | stops re-picking and duplicate orderings like [5,1] vs [1,5] |
| `path` (current subset) | what's been chosen so far | each call needs the partial selection to record / extend it |
| `j + 1` in the recursive call | next allowed index is one past what you took | can't reuse element j; can't go back before j |
"""

_BASE_TEMPLATE = """\
def solve(nums):
    res = []

    def backtrack(i, path):
        # RECORD: every node is a valid subset, so record at the top of the call
        res.append(path[:])

        # BRANCH: try each remaining element, from i onward
        for j in range(i, len(nums)):
            path.append(nums[j])    # choose
            backtrack(j + 1, path)  # explore everything after index j
            path.pop()              # un-choose (backtrack)

    backtrack(0, [])
    return res
"""

_TECHNIQUES = """\
1. **Draw the subset tree by hand first.** Root = `[]`, children = each single element you
   can start with, each child's children = elements that come *after* it. Makes the
   "start index = forward only" rule visible, and shows there are exactly 2^n nodes.
2. **Write the function signature before the body.** Name the state: "what have I chosen"
   (`path`) and "what may I still choose" (`i`). Then the body almost writes itself.
3. **Decide where you record.** Subsets → every node (top of call). Combinations of fixed
   size k → only when `len(path) == k`. Permutations → only at a leaf.
4. **Sanity-check on a size-3 input by hand.** Confirm 2^n distinct subsets, no repeats.
   If [5,1] and [1,5] both appear, your start index is missing or wrong.
5. **Know the complexity up front.** Enumerating all subsets is O(n · 2^n). If the problem
   only wants an aggregate (sum, count, XOR), pause — there's often a math shortcut to O(n).
"""

_SUBSETS_TEMPLATE = """\
def backtrack(i, path):
    res.append(path[:])            # record every node
    for j in range(i, len(nums)):
        path.append(nums[j])
        backtrack(j + 1, path)
        path.pop()
"""

_COMBINATIONS_TEMPLATE = """\
def backtrack(i, path):
    if len(path) == k:
        res.append(path[:])
        return
    for j in range(i, len(nums)):
        path.append(nums[j])
        backtrack(j + 1, path)
        path.pop()
"""

_PERMUTATIONS_TEMPLATE = """\
def backtrack(path, used):
    if len(path) == len(nums):
        res.append(path[:])
        return
    for j in range(len(nums)):
        if used[j]:
            continue
        used[j] = True
        path.append(nums[j])
        backtrack(path, used)
        path.pop()
        used[j] = False
"""


def _find_subset_xor_problem(s: Session) -> Problem | None:
    """Return a problem whose title looks like the 'subset XOR' problem, if present."""
    stmt = select(Problem).where(func.lower(Problem.title).like("%xor%subset%"))
    found = s.execute(stmt).scalars().first()
    if found is not None:
        return found
    stmt = select(Problem).where(func.lower(Problem.title).like("%subset%xor%"))
    return s.execute(stmt).scalars().first()


def seed_patterns(s: Session) -> None:
    """Insert the Backtracking pattern + subpatterns if no Pattern exists yet."""
    if s.execute(select(Pattern.id).limit(1)).first() is not None:
        return

    pattern = Pattern(
        name="Backtracking — subsets & combinations",
        slug="backtracking-subsets",
        one_liner="Build every selection by walking the list forward with a start index.",
        recognition_cues=_RECOGNITION_CUES,
        mental_model=_MENTAL_MODEL,
        core_idea=_CORE_IDEA,
        base_template=_BASE_TEMPLATE,
        techniques=_TECHNIQUES,
        order=0,
    )
    s.add(pattern)
    s.flush()

    xor_problem = _find_subset_xor_problem(s)
    subsets = Subpattern(
        pattern_id=pattern.id,
        name="Subsets",
        description="Generate the full power set. Every node of the recursion is a subset.",
        template=_SUBSETS_TEMPLATE,
        tell="Record at every node (top of the call), no base case.",
        record_rule="record at every node",
        order=0,
    )
    if xor_problem is not None:
        subsets.problems = [xor_problem]

    combinations = Subpattern(
        pattern_id=pattern.id,
        name="Fixed-size combinations (choose k)",
        description="Only selections of length k are valid; record at the leaf.",
        template=_COMBINATIONS_TEMPLATE,
        tell="Record only when len(path) == k.",
        record_rule="record when len(path) == k",
        order=1,
    )
    permutations = Subpattern(
        pattern_id=pattern.id,
        name="Permutations",
        description="Order matters, so there is no start index — track used elements instead.",
        template=_PERMUTATIONS_TEMPLATE,
        tell="Uses a used[] array and loops from 0 — NOT a start index.",
        record_rule="record at a leaf (len(path) == n)",
        order=2,
    )
    s.add_all([subsets, combinations, permutations])
