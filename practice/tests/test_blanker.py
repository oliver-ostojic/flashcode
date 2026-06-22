from __future__ import annotations

import pytest
from markupsafe import Markup

from practice.blanker import (
    apply_blank_map,
    blank_answer,
    blank_map_from_indices,
    check_fill,
    parse_cloze_blanks,
    tokenize,
    tokens_to_bubble_html,
    tokens_to_html,
    tokens_to_html_feedback,
)


# ── tokenize ─────────────────────────────────────────────────────────────────

def test_tokenize_simple():
    tokens = tokenize("foo bar")
    assert tokens == [("foo", True), (" ", False), ("bar", True)]


def test_tokenize_with_punctuation():
    # parens and colon are blankable operators; identifiers also blankable
    tokens = tokenize("def foo(x):")
    blankable = [t for t, is_b in tokens if is_b]
    assert blankable == ["def", "foo", "(", "x", ")", ":"]


def test_tokenize_empty():
    assert tokenize("") == []


def test_tokenize_only_whitespace():
    tokens = tokenize("   ")
    assert all(not is_b for _, is_b in tokens)


def test_tokenize_roundtrips():
    text = "x = foo(bar) + 1"
    assert "".join(t for t, _ in tokenize(text)) == text


def test_tokenize_roundtrips_multiline():
    text = "for i in range(n):\n    result += i\nreturn result"
    assert "".join(t for t, _ in tokenize(text)) == text


def test_tokenize_multi_char_operators_are_one_token():
    tokens = tokenize("a == b != c <= d >= e")
    ops = [t for t, is_b in tokens if is_b and not t.isalpha()]
    assert "==" in ops
    assert "!=" in ops
    assert "<=" in ops
    assert ">=" in ops


def test_tokenize_double_slash_and_power():
    tokens = tokenize("n // 2 ** 3")
    ops = [t for t, is_b in tokens if is_b and not t[0].isalnum() and not t[0] == "_"]
    assert "//" in ops
    assert "**" in ops


def test_tokenize_double_quoted_word_blankable_individually():
    tokens = tokenize('x = "hello"')
    blankable = [t for t, is_b in tokens if is_b]
    assert "hello" in blankable
    assert '"' in blankable
    assert '"hello"' not in blankable


def test_tokenize_single_quoted_phrase_splits_into_words():
    tokens = tokenize("a 'hash map' b")
    blankable = [t for t, is_b in tokens if is_b]
    assert "hash" in blankable
    assert "map" in blankable
    assert "'" in blankable


def test_tokenize_numbers_blankable():
    tokens = tokenize("x = 42")
    blankable = [t for t, is_b in tokens if is_b]
    assert "42" in blankable


def test_tokenize_float_blankable():
    tokens = tokenize("rate = 3.14")
    blankable = [t for t, is_b in tokens if is_b]
    assert "3.14" in blankable


def test_tokenize_indent_non_blankable():
    tokens = tokenize("    return x")
    # leading spaces are non-blankable
    assert tokens[0] == ("    ", False)


def test_tokenize_newline_non_blankable():
    tokens = tokenize("a\nb")
    ws_tokens = [t for t, is_b in tokens if not is_b]
    assert "\n" in ws_tokens


# ── blank_answer ─────────────────────────────────────────────────────────────

def test_blank_answer_zero_pct():
    blank_map, _ = blank_answer("hello world", 0)
    assert blank_map == {}


def test_blank_answer_100_pct():
    blank_map, tokens = blank_answer("hello world", 100)
    blankable = [i for i, (_, is_b) in enumerate(tokens) if is_b]
    assert set(blank_map.keys()) == {str(i) for i in blankable}


def test_blank_answer_50_pct_four_words():
    text = "one two three four"
    blank_map, _ = blank_answer(text, 50)
    assert len(blank_map) == 2


def test_blank_answer_values_are_original_tokens():
    text = "return x + y"
    blank_map, tokens = blank_answer(text, 100)
    for idx, word in blank_map.items():
        assert tokens[int(idx)][0] == word


def test_blank_answer_at_least_one_when_pct_positive():
    blank_map, _ = blank_answer("hello", 10)
    assert len(blank_map) >= 1


def test_blank_answer_empty_string():
    blank_map, tokens = blank_answer("", 50)
    assert blank_map == {}
    assert tokens == []


# ── blank_map_from_indices ────────────────────────────────────────────────────

def test_blank_map_from_indices_basic():
    text = "return x + y"
    tokens = tokenize(text)
    blankable = [i for i, (_, is_b) in enumerate(tokens) if is_b]
    blank_map, toks = blank_map_from_indices(text, blankable[:2])
    assert len(blank_map) == 2
    for idx, word in blank_map.items():
        assert toks[int(idx)][0] == word


def test_blank_map_from_indices_empty_list():
    blank_map, _ = blank_map_from_indices("foo bar", [])
    assert blank_map == {}


def test_blank_map_from_indices_out_of_range_ignored():
    blank_map, _ = blank_map_from_indices("foo", [999])
    assert blank_map == {}


def test_blank_map_from_indices_non_blankable_skipped():
    # index 1 in "foo bar" is the space — non-blankable
    tokens = tokenize("foo bar")
    ws_idx = next(i for i, (_, is_b) in enumerate(tokens) if not is_b)
    blank_map, _ = blank_map_from_indices("foo bar", [ws_idx])
    assert blank_map == {}


# ── parse_cloze_blanks ────────────────────────────────────────────────────────

def test_parse_cloze_blanks_valid():
    assert parse_cloze_blanks("[0, 3, 7]") == [0, 3, 7]


def test_parse_cloze_blanks_empty_list():
    assert parse_cloze_blanks("[]") == []


def test_parse_cloze_blanks_invalid_json():
    assert parse_cloze_blanks("not-json") == []


def test_parse_cloze_blanks_non_list():
    assert parse_cloze_blanks('{"a": 1}') == []


def test_parse_cloze_blanks_empty_string():
    assert parse_cloze_blanks("") == []


# ── apply_blank_map ───────────────────────────────────────────────────────────

def test_apply_blank_map_returns_tokens():
    text = "foo bar"
    blank_map = {"0": "foo"}
    tokens = apply_blank_map(text, blank_map)
    assert "".join(t for t, _ in tokens) == text


# ── check_fill ────────────────────────────────────────────────────────────────

def test_check_fill_all_correct():
    blank_map = {"0": "foo", "2": "bar"}
    form_data = {"blank_0": "foo", "blank_2": "bar"}
    result = check_fill(form_data, blank_map)
    assert result == {"0": True, "2": True}


def test_check_fill_all_wrong():
    blank_map = {"0": "foo"}
    form_data = {"blank_0": "xyz"}
    result = check_fill(form_data, blank_map)
    assert result == {"0": False}


def test_check_fill_missing_input_is_wrong():
    blank_map = {"0": "foo"}
    result = check_fill({}, blank_map)
    assert result == {"0": False}


def test_check_fill_case_insensitive():
    blank_map = {"0": "Return"}
    form_data = {"blank_0": "return"}
    result = check_fill(form_data, blank_map)
    assert result["0"] is True


# ── tokens_to_html ────────────────────────────────────────────────────────────

def test_tokens_to_html_no_blanks():
    tokens = tokenize("hello world")
    html = tokens_to_html(tokens, {})
    assert isinstance(html, Markup)
    assert "hello" in html
    assert "<input" not in html


def test_tokens_to_html_with_blank():
    tokens = tokenize("hello world")
    blank_map = {"0": "hello"}
    html = tokens_to_html(tokens, blank_map)
    assert "<input" in html
    assert 'name="blank_0"' in html
    assert "world" in html


def test_tokens_to_html_escapes_special_chars():
    tokens = tokenize("a < b")
    html = tokens_to_html(tokens, {})
    assert "&lt;" in html


def test_tokens_to_html_renders_fill_blank_input():
    tokens = tokenize("foobar")
    blank_map = {"0": "foobar"}
    html = tokens_to_html(tokens, blank_map)
    assert 'class="fill-blank"' in html
    assert 'name="blank_0"' in html


# ── tokens_to_html_feedback ───────────────────────────────────────────────────

def test_feedback_correct_class():
    tokens = tokenize("hello")
    blank_map = {"0": "hello"}
    check = {"0": True}
    html = tokens_to_html_feedback(tokens, blank_map, check)
    assert "fill-blank-correct" in html
    assert "hello" in html


def test_feedback_wrong_class():
    tokens = tokenize("hello")
    blank_map = {"0": "hello"}
    check = {"0": False}
    html = tokens_to_html_feedback(tokens, blank_map, check)
    assert "fill-blank-wrong" in html


def test_feedback_non_blank_tokens_rendered_as_text():
    tokens = tokenize("foo bar")
    blank_map = {"0": "foo"}
    check = {"0": True}
    html = tokens_to_html_feedback(tokens, blank_map, check)
    assert "bar" in html
    assert "<input" not in html


# ── tokens_to_bubble_html ─────────────────────────────────────────────────────

def test_bubble_html_unselected_token_has_bubble_class():
    tokens = tokenize("foo")
    html = tokens_to_bubble_html(tokens, selected=set())
    assert 'class="bubble"' in html
    assert "foo" in html


def test_bubble_html_selected_token_has_bubble_selected_class():
    tokens = tokenize("foo")
    html = tokens_to_bubble_html(tokens, selected={0})
    assert 'class="bubble-selected"' in html


def test_bubble_html_whitespace_not_a_button():
    tokens = tokenize("foo bar")
    html = tokens_to_bubble_html(tokens, selected=set())
    assert html.count("<button") == 2  # foo and bar, not the space


def test_bubble_html_data_idx_matches_token_position():
    tokens = tokenize("a + b")
    html = tokens_to_bubble_html(tokens, selected=set())
    assert 'data-idx="0"' in html  # "a" at index 0
