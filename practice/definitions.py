from __future__ import annotations

import html
import re
from dataclasses import dataclass, field
from typing import NamedTuple


class DefinitionEntry(NamedTuple):
    """A term/body pair, decoupled from the ORM so this module stays pure."""

    term: str
    body: str


@dataclass
class DefinitionParseError:
    line: int  # 1-based
    raw: str
    reason: str


@dataclass
class DefinitionsParseResult:
    entries: list[DefinitionEntry] = field(default_factory=list)
    errors: list[DefinitionParseError] = field(default_factory=list)
    duplicate_within_paste: list[int] = field(default_factory=list)  # 1-based line numbers


def parse_definitions(raw: str, sep: str = "::") -> DefinitionsParseResult:
    """Parse a bulk paste of definitions, one per line: 'term :: body'.

    Empty lines are silently skipped. Returns parsed entries, per-line errors,
    and duplicate term indices detected within the paste itself.
    """
    result = DefinitionsParseResult()
    seen_terms: dict[str, int] = {}  # lower-cased term → first line number

    for line_num, raw_line in enumerate(raw.splitlines(), start=1):
        stripped = raw_line.strip()
        if not stripped:
            continue

        if sep not in stripped:
            result.errors.append(
                DefinitionParseError(
                    line=line_num,
                    raw=stripped,
                    reason=f'No "{sep}" separator found.',
                )
            )
            continue

        term, _, body = stripped.partition(sep)
        term = term.strip()
        body = body.strip()

        if not term:
            result.errors.append(
                DefinitionParseError(line=line_num, raw=stripped, reason="Term is empty.")
            )
            continue

        if not body:
            result.errors.append(
                DefinitionParseError(line=line_num, raw=stripped, reason="Definition is empty.")
            )
            continue

        lower_term = term.lower()
        if lower_term in seen_terms:
            if seen_terms[lower_term] not in result.duplicate_within_paste:
                result.duplicate_within_paste.append(seen_terms[lower_term])
            result.duplicate_within_paste.append(line_num)
        else:
            seen_terms[lower_term] = line_num
            result.entries.append(DefinitionEntry(term=term, body=body))

    return result


def highlight_prompt(prompt: str, definitions: list[DefinitionEntry]) -> str:
    """Return an HTML string with defined terms wrapped in tooltip spans.

    Non-matched text is HTML-escaped. Longer terms are matched first to prevent
    partial substring clobbers (e.g. "list" shadowing "list comprehension").
    Matching is case-insensitive; the original casing is preserved in output.
    """
    if not definitions:
        return html.escape(prompt)

    sorted_defs = sorted(definitions, key=lambda d: len(d.term), reverse=True)
    term_to_body = {d.term.lower(): d.body for d in sorted_defs}
    pattern = "|".join(r"\b" + re.escape(d.term) + r"\b" for d in sorted_defs)

    parts: list[str] = []
    last_end = 0

    for m in re.finditer(pattern, prompt, re.IGNORECASE):
        parts.append(html.escape(prompt[last_end : m.start()]))
        matched_text = m.group(0)
        body = term_to_body[matched_text.lower()]
        parts.append(
            f'<span class="def-term">'
            f"<strong>{html.escape(matched_text)}</strong>"
            f'<span class="def-tooltip">{html.escape(body)}</span>'
            f"</span>"
        )
        last_end = m.end()

    parts.append(html.escape(prompt[last_end:]))
    return "".join(parts)
