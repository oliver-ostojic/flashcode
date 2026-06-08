from __future__ import annotations

from dataclasses import dataclass, field

from practice.matcher import normalize


@dataclass
class ParsedCard:
    index: int
    question: str
    answer: str


@dataclass
class ParseError:
    index: int
    reason: str


@dataclass
class ParseResult:
    cards: list[ParsedCard] = field(default_factory=list)
    errors: list[ParseError] = field(default_factory=list)
    duplicate_within_paste: list[int] = field(default_factory=list)
    duplicate_against_db: list[int] = field(default_factory=list)


def parse(
    raw: str,
    card_sep: str = "\n\n",
    qa_sep: str = "\t",
    existing_questions: list[str] | None = None,
) -> ParseResult:
    result = ParseResult()
    existing_questions = existing_questions or []
    seen_questions: dict[str, int] = {}

    raw = raw.replace("\r\n", "\n").replace("\r", "\n")
    raw_cards = raw.split(card_sep)
    card_index = 0

    for raw_card in raw_cards:
        stripped = raw_card.strip()
        if not stripped:
            continue

        card_index += 1

        splittable = raw_card.strip("\n").replace(r'\n', '\n').replace(r'\t', '\t')
        if qa_sep not in splittable:
            result.errors.append(
                ParseError(card_index, f"No Q/A separator ({qa_sep!r}) found")
            )
            continue

        question_part, answer_part = splittable.split(qa_sep, 1)
        question = question_part.strip()
        answer = normalize(answer_part)

        if not question:
            result.errors.append(ParseError(card_index, "Empty question"))
            continue

        if not answer:
            result.errors.append(ParseError(card_index, "Empty answer"))
            continue

        card = ParsedCard(index=card_index, question=question, answer=answer)
        result.cards.append(card)

        if question in seen_questions:
            already_at = seen_questions[question]
            if already_at not in result.duplicate_within_paste:
                result.duplicate_within_paste.append(already_at)
            result.duplicate_within_paste.append(card_index)
        else:
            seen_questions[question] = card_index

        if question in existing_questions:
            result.duplicate_against_db.append(card_index)

    return result
