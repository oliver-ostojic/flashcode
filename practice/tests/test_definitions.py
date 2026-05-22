from __future__ import annotations

import pytest

from practice.definitions import DefinitionEntry, highlight_prompt


def entry(term: str, body: str) -> DefinitionEntry:
    return DefinitionEntry(term=term, body=body)


# ── No definitions ────────────────────────────────────────────────────────────


def test_no_definitions_returns_escaped_prompt():
    result = highlight_prompt("What is a list?", [])
    assert result == "What is a list?"


def test_no_definitions_escapes_html_chars():
    result = highlight_prompt("Use <b>bold</b> & check", [])
    assert result == "Use &lt;b&gt;bold&lt;/b&gt; &amp; check"


# ── Basic matching ─────────────────────────────────────────────────────────────


def test_term_present_wraps_in_span():
    result = highlight_prompt("What is a closure?", [entry("closure", "A captured scope.")])
    assert '<span class="def-term">' in result
    assert "<strong>closure</strong>" in result
    assert "A captured scope." in result


def test_term_absent_leaves_prompt_as_escaped_text():
    result = highlight_prompt("What is a list?", [entry("closure", "A captured scope.")])
    assert "closure" not in result
    assert result == "What is a list?"


def test_term_matched_case_insensitively():
    result = highlight_prompt("What is a Closure?", [entry("closure", "A captured scope.")])
    assert "<strong>Closure</strong>" in result


def test_original_casing_preserved_in_output():
    result = highlight_prompt("What is CLOSURE?", [entry("closure", "A captured scope.")])
    assert "<strong>CLOSURE</strong>" in result


# ── Multiple terms ─────────────────────────────────────────────────────────────


def test_multiple_terms_both_highlighted():
    defs = [entry("closure", "Captured scope."), entry("decorator", "Wraps a function.")]
    result = highlight_prompt("Use a closure and a decorator.", defs)
    assert "<strong>closure</strong>" in result
    assert "<strong>decorator</strong>" in result


def test_longer_term_matches_before_shorter_substring():
    # "list comprehension" must match before "list"
    defs = [entry("list", "Ordered collection."), entry("list comprehension", "Inline list builder.")]
    result = highlight_prompt("Write a list comprehension.", defs)
    assert "<strong>list comprehension</strong>" in result
    # "list" alone should NOT appear as a separate match
    assert result.count('<span class="def-term">') == 1


# ── HTML escaping ──────────────────────────────────────────────────────────────


def test_non_matched_text_is_html_escaped():
    result = highlight_prompt("Use <div> tags and a closure.", [entry("closure", "X")])
    assert "&lt;div&gt;" in result


def test_definition_body_is_html_escaped():
    result = highlight_prompt("Use a closure.", [entry("closure", "See <docs> & examples.")])
    assert "&lt;docs&gt;" in result
    assert "&amp;" in result


# ── Edge cases ────────────────────────────────────────────────────────────────


def test_empty_prompt_returns_empty_string():
    result = highlight_prompt("", [entry("closure", "X")])
    assert result == ""


def test_term_at_start_of_prompt():
    result = highlight_prompt("Closure is a concept.", [entry("Closure", "Captured scope.")])
    assert result.startswith('<span class="def-term">')


def test_term_at_end_of_prompt():
    result = highlight_prompt("What is a closure", [entry("closure", "Captured scope.")])
    assert result.endswith("</span>")


def test_term_does_not_match_as_substring():
    # "list" should not match inside "blacklist"
    result = highlight_prompt("Add to the blacklist.", [entry("list", "Ordered collection.")])
    assert '<span class="def-term">' not in result


@pytest.mark.parametrize(
    "prompt,term,expected_strong",
    [
        ("Use a generator.", "generator", "<strong>generator</strong>"),
        ("What is yield?", "yield", "<strong>yield</strong>"),
        ("Explain the GIL.", "GIL", "<strong>GIL</strong>"),
    ],
)
def test_various_terms_highlighted(prompt: str, term: str, expected_strong: str):
    result = highlight_prompt(prompt, [entry(term, "definition")])
    assert expected_strong in result
