"""Markdown rendering for pattern cheatsheet content.

render_markdown(text) -> Markup
    Converts stored markdown to sanitized HTML safe for Jinja's |safe filter.
    Fenced code blocks get Pygments syntax highlighting via the codehilite
    extension; the caller must include the matching Pygments CSS (generated
    separately via generate_pygments_css()).

Usage in templates:
    {{ pattern.core_idea | markdown }}
"""

from __future__ import annotations

import markdown as _md
import bleach
from markupsafe import Markup

# Tags and attributes bleach allows through after markdown renders.
# Enough for prose, tables, and highlighted code; blocks raw <script>, <style>, etc.
_ALLOWED_TAGS = [
    "p", "br", "strong", "em", "code", "pre",
    "h1", "h2", "h3", "h4", "h5", "h6",
    "ul", "ol", "li", "blockquote", "hr",
    "table", "thead", "tbody", "tr", "th", "td",
    "a", "span", "div",
]
_ALLOWED_ATTRS: dict[str, list[str]] = {
    "*": ["class"],
    "a": ["href", "title"],
    "th": ["align"],
    "td": ["align"],
}

_EXTENSIONS = ["fenced_code", "tables", "codehilite", "sane_lists"]
_EXTENSION_CONFIGS = {
    "codehilite": {
        "css_class": "highlight",
        "guess_lang": False,
        "noclasses": False,  # use CSS classes, not inline styles
    },
}


def render_markdown(text: str) -> Markup:
    """Convert markdown text to sanitized HTML.

    Args:
        text: Raw markdown string (as stored in db columns like core_idea, techniques…).

    Returns:
        Markup instance safe to render with Jinja's |safe filter.
    """
    if not text:
        return Markup("")
    raw_html = _md.markdown(
        text,
        extensions=_EXTENSIONS,
        extension_configs=_EXTENSION_CONFIGS,
    )
    clean = bleach.clean(raw_html, tags=_ALLOWED_TAGS, attributes=_ALLOWED_ATTRS)
    return Markup(clean)


def generate_pygments_css(style_light: str = "friendly", style_dark: str = "monokai") -> str:
    """Return a <style> block with both light and dark Pygments themes.

    Light theme (.highlight) matches code-block tokens (ink on canvas).
    Dark theme (.highlight-dark) matches code-block-dark tokens (on-dark on #17171c).

    Args:
        style_light: Pygments style name for light code blocks.
        style_dark:  Pygments style name for dark code blocks.

    Returns:
        CSS string ready to write to a static file.
    """
    from pygments.formatters import HtmlFormatter

    light_css = HtmlFormatter(style=style_light, cssclass="highlight").get_style_defs()
    dark_css = HtmlFormatter(style=style_dark, cssclass="highlight-dark").get_style_defs()
    return f"/* Light code blocks (code-block) */\n{light_css}\n\n/* Dark code blocks (code-block-dark) */\n{dark_css}\n"
