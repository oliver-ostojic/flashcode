from __future__ import annotations

import json
import random
import re
from html import escape

from markupsafe import Markup

from practice.matcher import is_correct

Token = tuple[str, bool]  # (text, is_blankable)

# Ordered alternation: longest/most-specific patterns first so they take
# priority over the catch-alls at the end.
_TOKEN_PATTERN = re.compile(
    r"""
    (?P<number>  \b\d+(?:\.\d+)?\b )                          # int / float
  | (?P<word>    \w+ )                                         # identifiers / keywords
  | (?P<op>      ==|!=|<=|>=|//|\*\*|->|<<|>> | [^\s\w] )    # operators / punctuation
  | (?P<ws>      \s+ )                                         # whitespace / indent
    """,
    re.VERBOSE,
)


def tokenize(text: str) -> list[Token]:
    """Split *text* into (fragment, is_blankable) pairs.

    Blankable token types: numbers, identifiers, operators (including quote
    characters). Words inside quotes are tokenized individually so they can be
    blanked one at a time. Whitespace (including indent and newlines) is
    non-blankable so code structure is always visible.

    The round-trip invariant holds: ''.join(t for t, _ in tokenize(x)) == x.
    """
    tokens: list[Token] = []
    for m in _TOKEN_PATTERN.finditer(text):
        is_blankable = m.lastgroup != "ws"
        tokens.append((m.group(), is_blankable))
    return tokens


def blank_answer(text: str, pct: int, seed: int | None = None) -> tuple[dict[str, str], list[Token]]:
    """Return (blank_map, tokens). blank_map maps str(token_index) → original text."""
    tokens = tokenize(text)
    blankable = [i for i, (_, is_b) in enumerate(tokens) if is_b]

    k = max(1, round(len(blankable) * pct / 100)) if blankable and pct > 0 else 0
    rng = random.Random(seed)
    chosen = rng.sample(blankable, min(k, len(blankable)))

    blank_map = {str(i): tokens[i][0] for i in chosen}
    return blank_map, tokens


def blank_map_from_indices(text: str, indices: list[int]) -> tuple[dict[str, str], list[Token]]:
    """Build a blank_map from an explicit list of token indices (authored cloze).

    Out-of-range or non-blankable indices are silently skipped.
    """
    tokens = tokenize(text)
    blankable = {i for i, (_, is_b) in enumerate(tokens) if is_b}
    blank_map = {
        str(i): tokens[i][0]
        for i in indices
        if i in blankable
    }
    return blank_map, tokens


def parse_cloze_blanks(raw: str) -> list[int]:
    """Parse a JSON list of token indices from a form field value.

    Returns an empty list on any parse error — never raises.
    """
    try:
        parsed = json.loads(raw)
        if isinstance(parsed, list):
            return [int(x) for x in parsed if isinstance(x, (int, float))]
        return []
    except (ValueError, TypeError):
        return []


def apply_blank_map(text: str, blank_map: dict[str, str]) -> list[Token]:
    """Re-tokenize text (used when re-rendering feedback after a wrong answer)."""
    return tokenize(text)


def check_fill(form_data: dict[str, str], blank_map: dict[str, str]) -> dict[str, bool]:
    return {
        idx: is_correct(form_data.get(f"blank_{idx}", ""), word)
        for idx, word in blank_map.items()
    }


def tokens_to_html(tokens: list[Token], blank_map: dict[str, str]) -> Markup:
    """Answering phase: editable inline inputs sized to the answer length."""
    parts: list[str] = []
    for i, (text, _) in enumerate(tokens):
        key = str(i)
        if key in blank_map:
            word = blank_map[key]
            w = max(len(word) + 1, 4)
            style = (
                "font-family:'JetBrains Mono',monospace;font-size:16px;font-weight:500;"
                "text-align:center;"
                f"width:calc({w}ch + 24px);min-width:calc({w}ch + 24px);max-width:100%;"
                "padding:6px 10px;border-radius:9px;outline:none;margin:0 3px;vertical-align:middle;"
                "border:1.5px solid var(--hairline);background:var(--surface);color:var(--ink);"
                "transition:border-color .2s ease,background .2s ease;"
            )
            parts.append(
                f'<input class="fill-blank" name="blank_{i}"'
                f' style="{style}"'
                f' autocomplete="off" spellcheck="false" />'
            )
        else:
            parts.append(escape(text))
    return Markup("".join(parts))


def tokens_to_html_review(
    tokens: list[Token],
    blank_map: dict[str, str],
    check: dict[str, bool],
    user_values: dict[str, str],
) -> Markup:
    """Review phase: disabled inputs — green for correct blanks, red for wrong, showing user-typed values."""
    parts: list[str] = []
    for i, (text, _) in enumerate(tokens):
        key = str(i)
        if key in blank_map:
            word = blank_map[key]
            user_val = user_values.get(key, "").strip()
            display_val = escape(user_val if user_val else "—")
            is_right = check.get(key, False)
            w = max(len(word) + 1, 4)
            if is_right:
                border, bg, color = "var(--b-green-fg)", "var(--b-green-bg)", "var(--b-green-fg)"
            else:
                border, bg, color = "var(--err)", "var(--err-bg)", "var(--err)"
            style = (
                "font-family:'JetBrains Mono',monospace;font-size:16px;font-weight:500;"
                "text-align:center;"
                f"width:calc({w}ch + 24px);min-width:calc({w}ch + 24px);max-width:100%;"
                "padding:6px 10px;border-radius:9px;outline:none;margin:0 3px;vertical-align:middle;"
                f"border:1.5px solid {border};background:{bg};color:{color};cursor:default;"
                "transition:border-color .2s ease,background .2s ease;"
            )
            parts.append(
                f'<input class="fill-blank" value="{display_val}" disabled style="{style}" />'
            )
        else:
            parts.append(escape(text))
    return Markup("".join(parts))


def tokens_to_retype_html(
    tokens: list[Token],
    blank_map: dict[str, str],
    check: dict[str, bool],
) -> Markup:
    """Retype phase: correct blanks are disabled green, wrong blanks are editable with placeholder = answer."""
    parts: list[str] = []
    for i, (text, _) in enumerate(tokens):
        key = str(i)
        if key in blank_map:
            word = blank_map[key]
            is_right = check.get(key, False)
            w = max(len(word) + 1, 4)
            if is_right:
                style = (
                    "font-family:'JetBrains Mono',monospace;font-size:16px;font-weight:500;"
                    "text-align:center;"
                    f"width:calc({w}ch + 24px);min-width:calc({w}ch + 24px);max-width:100%;"
                    "padding:6px 10px;border-radius:9px;outline:none;margin:0 3px;vertical-align:middle;"
                    "border:1.5px solid var(--b-green-fg);background:var(--b-green-bg);color:var(--b-green-fg);cursor:default;"
                    "transition:border-color .2s ease,background .2s ease;"
                )
                parts.append(
                    f'<input class="fill-blank" value="{escape(word)}" disabled style="{style}" />'
                    f'<input type="hidden" name="blank_{i}" value="{escape(word)}" />'
                )
            else:
                style = (
                    "font-family:'JetBrains Mono',monospace;font-size:16px;font-weight:500;"
                    "text-align:center;"
                    f"width:calc({w}ch + 24px);min-width:calc({w}ch + 24px);max-width:100%;"
                    "padding:6px 10px;border-radius:9px;outline:none;margin:0 3px;vertical-align:middle;"
                    "border:1.5px solid var(--coral);background:var(--surface);color:var(--ink);"
                    "transition:border-color .2s ease,background .2s ease;"
                )
                parts.append(
                    f'<input class="fill-blank fill-blank-retype" name="blank_{i}"'
                    f' placeholder="{escape(word)}" style="{style}"'
                    f' autocomplete="off" spellcheck="false" />'
                )
        else:
            parts.append(escape(text))
    return Markup("".join(parts))


def tokens_to_html_correct(tokens: list[Token], blank_map: dict[str, str]) -> Markup:
    """Correct phase: all blanks disabled green showing the correct answers."""
    parts: list[str] = []
    for i, (text, _) in enumerate(tokens):
        key = str(i)
        if key in blank_map:
            word = blank_map[key]
            w = max(len(word) + 1, 4)
            style = (
                "font-family:'JetBrains Mono',monospace;font-size:16px;font-weight:500;"
                "text-align:center;"
                f"width:calc({w}ch + 24px);min-width:calc({w}ch + 24px);max-width:100%;"
                "padding:6px 10px;border-radius:9px;outline:none;margin:0 3px;vertical-align:middle;"
                "border:1.5px solid var(--b-green-fg);background:var(--b-green-bg);color:var(--b-green-fg);cursor:default;"
                "transition:border-color .2s ease,background .2s ease;"
            )
            parts.append(
                f'<input class="fill-blank" value="{escape(word)}" disabled style="{style}" />'
            )
        else:
            parts.append(escape(text))
    return Markup("".join(parts))


def tokens_to_html_feedback(
    tokens: list[Token], blank_map: dict[str, str], check: dict[str, bool]
) -> Markup:
    parts: list[str] = []
    for i, (text, _) in enumerate(tokens):
        key = str(i)
        if key in blank_map:
            word = blank_map[key]
            if check.get(key):
                parts.append(f'<span class="fill-blank-correct">{escape(word)}</span>')
            else:
                parts.append(f'<span class="fill-blank-wrong">{escape(word)}</span>')
        else:
            parts.append(escape(text))
    return Markup("".join(parts))


def tokens_to_bubble_html(tokens: list[Token], selected: set[int]) -> Markup:
    """Render answer tokens as interactive bubbles for the import-preview picker.

    Blankable tokens are <button> elements; whitespace/indent is emitted as-is.
    Buttons pre-selected as blanks get the 'bubble-selected' class.
    The token index is stored in data-idx for JS toggling.
    """
    parts: list[str] = []
    for i, (text, is_b) in enumerate(tokens):
        if not is_b:
            parts.append(escape(text))
        else:
            cls = "bubble-selected" if i in selected else "bubble"
            parts.append(
                f'<button type="button" class="{cls}" data-idx="{i}">'
                f'{escape(text)}</button>'
            )
    return Markup("".join(parts))
