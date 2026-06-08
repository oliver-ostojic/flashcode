from __future__ import annotations

import pytest
from markupsafe import Markup

from practice.blanker import (
    apply_blank_map,
    blank_answer,
    check_fill,
    tokenize,
    tokens_to_html,
    tokens_to_html_feedback,
)


# ── tokenize ────────────────────────────────────────────────────────────────

def test_tokenize_simple():
    tokens = tokenize("foo bar")
    assert tokens == [("foo", True), (" ", False), ("bar", True)]


def test_tokenize_with_punctuation():
    tokens = tokenize("def foo(x):")
    words = [t for t, is_w in tokens if is_w]
    assert words == ["def", "foo", "x"]


def test_tokenize_empty():
    assert tokenize("") == []


def test_tokenize_only_punctuation():
    tokens = tokenize("  ,  ")
    assert all(not is_w for _, is_w in tokens)


def test_tokenize_roundtrips():
    text = "x = foo(bar) + 1"
    assert "".join(t for t, _ in tokenize(text)) == text


# ── blank_answer ─────────────────────────────────────────────────────────────

def test_blank_answer_zero_pct():
    blank_map, _ = blank_answer("hello world", 0)
    assert blank_map == {}


def test_blank_answer_100_pct():
    blank_map, tokens = blank_answer("hello world", 100)
    word_indices = [i for i, (_, is_w) in enumerate(tokens) if is_w]
    assert set(blank_map.keys()) == {str(i) for i in word_indices}


def test_blank_answer_50_pct():
    text = "one two three four"
    blank_map, _ = blank_answer(text, 50)
    # 4 words × 50% = 2 blanks
    assert len(blank_map) == 2


def test_blank_answer_values_are_original_words():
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


# ── apply_blank_map ──────────────────────────────────────────────────────────

def test_apply_blank_map_returns_tokens():
    text = "foo bar"
    blank_map = {"0": "foo"}
    tokens = apply_blank_map(text, blank_map)
    assert "".join(t for t, _ in tokens) == text


# ── check_fill ───────────────────────────────────────────────────────────────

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
    assert result["0"] is True  # case-insensitive matching


# ── tokens_to_html ───────────────────────────────────────────────────────────

def test_tokens_to_html_no_blanks():
    tokens = tokenize("hello world")
    html = tokens_to_html(tokens, {})
    assert isinstance(html, Markup)
    assert "hello" in html
    assert "<input" not in html


def test_tokens_to_html_with_blank():
    tokens = tokenize("hello world")
    # word index 0 = "hello"
    blank_map = {"0": "hello"}
    html = tokens_to_html(tokens, blank_map)
    assert '<input' in html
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


# ── tokens_to_html_feedback ──────────────────────────────────────────────────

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
