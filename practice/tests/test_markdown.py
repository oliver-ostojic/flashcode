"""Tests for tracker/domain/markdown.py — render_markdown behaviour."""

from __future__ import annotations

import pytest
from markupsafe import Markup

from practice.tracker.domain.markdown import render_markdown


def test_empty_string_returns_empty_markup():
    result = render_markdown("")
    assert result == Markup("")


def test_returns_markup_type():
    assert isinstance(render_markdown("hello"), Markup)


def test_basic_paragraph_rendered():
    result = render_markdown("hello world")
    assert "<p>hello world</p>" in result


def test_bold_and_italic_rendered():
    result = render_markdown("**bold** and *italic*")
    assert "<strong>bold</strong>" in result
    assert "<em>italic</em>" in result


def test_fenced_code_block_rendered():
    md = "```python\nprint('hi')\n```"
    result = render_markdown(md)
    assert "<pre>" in result
    assert "print" in result


def test_fenced_code_gets_highlight_class():
    md = "```python\nx = 1\n```"
    result = render_markdown(md)
    # codehilite wraps in a div with class="highlight"
    assert 'class="highlight"' in result


def test_table_rendered():
    md = "| a | b |\n|---|---|\n| 1 | 2 |"
    result = render_markdown(md)
    assert "<table>" in result
    assert "<th>" in result
    assert "<td>" in result


def test_unordered_list_rendered():
    result = render_markdown("- one\n- two\n- three")
    assert "<ul>" in result
    assert "<li>one</li>" in result


def test_ordered_list_rendered():
    result = render_markdown("1. first\n2. second")
    assert "<ol>" in result
    assert "<li>first</li>" in result


def test_raw_html_script_tag_stripped():
    # bleach escapes the tag to &lt;script&gt; — inert, not executable
    result = render_markdown("<script>alert('xss')</script>")
    assert "<script>" not in result


def test_raw_html_style_tag_stripped():
    result = render_markdown("<style>body{color:red}</style>")
    assert "<style>" not in result


def test_inline_code_rendered():
    result = render_markdown("use `path.pop()` to backtrack")
    assert "<code>" in result
    assert "path.pop()" in result


def test_headings_rendered():
    result = render_markdown("## Section\n\nsome text")
    assert "<h2>" in result


@pytest.mark.parametrize("text", [
    "just text",
    "**bold**",
    "- item",
    "```\ncode\n```",
    "| h |\n|---|\n| v |",
])
def test_render_does_not_raise(text: str):
    render_markdown(text)
