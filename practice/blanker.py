from __future__ import annotations

import random
import re
from html import escape

from markupsafe import Markup

from practice.matcher import is_correct

Token = tuple[str, bool]  # (text, is_word)


def tokenize(text: str) -> list[Token]:
    return [
        (m.group(), bool(re.match(r"\w", m.group())))
        for m in re.finditer(r"\w+|\W+", text)
    ]


def blank_answer(text: str, pct: int, seed: int | None = None) -> tuple[dict[str, str], list[Token]]:
    """Return (blank_map, tokens). blank_map maps str(token_index) → original word."""
    tokens = tokenize(text)
    word_indices = [i for i, (_, is_word) in enumerate(tokens) if is_word]

    k = max(1, round(len(word_indices) * pct / 100)) if word_indices and pct > 0 else 0
    rng = random.Random(seed)
    chosen = rng.sample(word_indices, min(k, len(word_indices)))

    blank_map = {str(i): tokens[i][0] for i in chosen}
    return blank_map, tokens


def apply_blank_map(text: str, blank_map: dict[str, str]) -> list[Token]:
    """Re-tokenize text and mark blanked positions."""
    return tokenize(text)


def check_fill(form_data: dict[str, str], blank_map: dict[str, str]) -> dict[str, bool]:
    return {
        idx: is_correct(form_data.get(f"blank_{idx}", ""), word)
        for idx, word in blank_map.items()
    }


def tokens_to_html(tokens: list[Token], blank_map: dict[str, str]) -> Markup:
    parts: list[str] = []
    for i, (text, _) in enumerate(tokens):
        key = str(i)
        if key in blank_map:
            word = blank_map[key]
            width = len(word)
            parts.append(
                f'<input class="fill-blank" name="blank_{i}"'
                f' style="width: calc({width}ch + 1rem)"'
                f' autocomplete="off" spellcheck="false" />'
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
                parts.append(
                    f'<span class="fill-blank-correct">{escape(word)}</span>'
                )
            else:
                parts.append(
                    f'<span class="fill-blank-wrong">{escape(word)}</span>'
                )
        else:
            parts.append(escape(text))
    return Markup("".join(parts))
