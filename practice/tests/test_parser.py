import pytest
from practice.parser import parse, ParsedCard, ParseError


class TestParseBasic:
    def test_single_card_default_separators(self):
        raw = "What is 2+2?\t4"
        result = parse(raw)
        assert len(result.cards) == 1
        assert result.cards[0].question == "What is 2+2?"
        assert result.cards[0].answer == "4"
        assert not result.errors

    def test_multiple_cards_default_separators(self):
        raw = "Q1\tA1\n\nQ2\tA2"
        result = parse(raw)
        assert len(result.cards) == 2
        assert result.cards[0].question == "Q1"
        assert result.cards[1].question == "Q2"

    def test_card_indices_are_sequential_skipping_empty(self):
        raw = "Q1\tA1\n\n\n\nQ2\tA2"
        result = parse(raw)
        assert result.cards[0].index == 1
        assert result.cards[1].index == 2

    def test_empty_cards_skipped_silently(self):
        raw = "Q1\tA1\n\n\n\nQ2\tA2"
        result = parse(raw)
        assert len(result.cards) == 2
        assert not result.errors

    def test_answer_may_contain_qa_separator(self):
        # The tab in the answer is preserved as content (split on first tab only),
        # but normalize converts tabs→4 spaces, so the embedded tab becomes spaces.
        raw = "What is a tab?\tIt is\ta whitespace character"
        result = parse(raw)
        assert result.cards[0].answer == "It is    a whitespace character"

    def test_question_stripped_of_whitespace(self):
        raw = "  What is x?  \t42"
        result = parse(raw)
        assert result.cards[0].question == "What is x?"

    def test_answer_normalized(self):
        raw = "Prompt\t\tanswer with tab indent"
        result = parse(raw)
        assert result.cards[0].answer == "    answer with tab indent"

    def test_answer_trailing_blank_lines_removed(self):
        raw = "Q\tline1\n\n"
        result = parse(raw)
        assert result.cards[0].answer == "line1"


class TestCustomSeparators:
    def test_custom_card_separator(self):
        raw = "Q1\tA1\n---\nQ2\tA2"
        result = parse(raw, card_sep="\n---\n")
        assert len(result.cards) == 2

    def test_custom_qa_separator(self):
        raw = "Question :: Answer"
        result = parse(raw, qa_sep=" :: ")
        assert result.cards[0].question == "Question"
        assert result.cards[0].answer == "Answer"

    def test_custom_both_separators(self):
        raw = "Q1 :: A1\n---\nQ2 :: A2"
        result = parse(raw, card_sep="\n---\n", qa_sep=" :: ")
        assert len(result.cards) == 2
        assert result.cards[0].question == "Q1"
        assert result.cards[1].answer == "A2"


class TestErrorCollection:
    def test_missing_qa_separator_records_error(self):
        raw = "No separator here"
        result = parse(raw)
        assert len(result.errors) == 1
        assert result.errors[0].index == 1
        assert "separator" in result.errors[0].reason.lower()

    def test_empty_question_records_error(self):
        raw = "\tsome answer"
        result = parse(raw)
        assert len(result.errors) == 1
        assert "question" in result.errors[0].reason.lower()

    def test_empty_answer_records_error(self):
        raw = "Some question\t"
        result = parse(raw)
        assert len(result.errors) == 1
        assert "answer" in result.errors[0].reason.lower()

    def test_parse_errors_do_not_stop_processing(self):
        raw = "bad card\n\nQ2\tA2"
        result = parse(raw)
        assert len(result.errors) == 1
        assert len(result.cards) == 1
        assert result.cards[0].question == "Q2"

    def test_error_index_reflects_card_position(self):
        raw = "Q1\tA1\n\nbad card\n\nQ3\tA3"
        result = parse(raw)
        assert result.errors[0].index == 2
        assert result.cards[0].index == 1
        assert result.cards[1].index == 3

    def test_entirely_empty_input_returns_no_cards_no_errors(self):
        result = parse("")
        assert not result.cards
        assert not result.errors


class TestDuplicateDetection:
    def test_duplicate_within_paste_flagged(self):
        raw = "Same Q\tA1\n\nSame Q\tA2"
        result = parse(raw)
        assert 1 in result.duplicate_within_paste
        assert 2 in result.duplicate_within_paste

    def test_no_false_positive_within_paste(self):
        raw = "Q1\tA1\n\nQ2\tA2"
        result = parse(raw)
        assert not result.duplicate_within_paste

    def test_three_way_within_paste_duplicate_all_flagged(self):
        raw = "Same\tA1\n\nSame\tA2\n\nSame\tA3"
        result = parse(raw)
        assert sorted(result.duplicate_within_paste) == [1, 2, 3]

    def test_duplicate_against_db_flagged(self):
        raw = "Existing Q\tNew answer"
        result = parse(raw, existing_questions=["Existing Q"])
        assert 1 in result.duplicate_against_db

    def test_no_db_duplicate_when_question_is_new(self):
        raw = "Brand new Q\tA"
        result = parse(raw, existing_questions=["Other Q"])
        assert not result.duplicate_against_db

    def test_db_and_paste_duplicates_can_overlap(self):
        raw = "Same Q\tA1\n\nSame Q\tA2"
        result = parse(raw, existing_questions=["Same Q"])
        assert 1 in result.duplicate_within_paste
        assert 2 in result.duplicate_within_paste
        assert 1 in result.duplicate_against_db

    def test_empty_existing_questions_no_db_duplicates(self):
        raw = "Q\tA"
        result = parse(raw, existing_questions=[])
        assert not result.duplicate_against_db

    def test_duplicate_within_paste_does_not_create_error(self):
        raw = "Same Q\tA1\n\nSame Q\tA2"
        result = parse(raw)
        assert not result.errors
        assert len(result.cards) == 2
