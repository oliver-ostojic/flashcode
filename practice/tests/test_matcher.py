import pytest
from practice.matcher import normalize, is_correct


class TestNormalize:
    def test_tabs_replaced_with_four_spaces(self):
        assert normalize("\thello") == "    hello"

    def test_multiple_tabs_each_replaced(self):
        assert normalize("\t\tcode") == "        code"

    def test_trailing_whitespace_stripped_per_line(self):
        assert normalize("hello   \nworld  ") == "hello\nworld"

    def test_leading_blank_lines_removed(self):
        assert normalize("\n\nhello") == "hello"

    def test_trailing_blank_lines_removed(self):
        assert normalize("hello\n\n") == "hello"

    def test_leading_and_trailing_blank_lines_removed(self):
        assert normalize("\nhello\n") == "hello"

    def test_multiple_consecutive_blank_lines_collapsed_to_one(self):
        result = normalize("a\n\n\n\nb")
        assert result == "a\n\nb"

    def test_single_blank_line_preserved(self):
        assert normalize("a\n\nb") == "a\n\nb"

    def test_leading_indentation_preserved(self):
        code = "def foo():\n    return 1"
        assert normalize(code) == "def foo():\n    return 1"

    def test_tab_indent_converted_to_spaces_indent(self):
        code = "def foo():\n\treturn 1"
        assert normalize(code) == "def foo():\n    return 1"

    def test_mixed_tabs_and_spaces_on_same_line(self):
        assert normalize("\t  code") == "      code"

    def test_empty_string_returns_empty(self):
        assert normalize("") == ""

    def test_only_whitespace_returns_empty(self):
        assert normalize("   \n   \n") == ""

    def test_only_blank_lines_returns_empty(self):
        assert normalize("\n\n\n") == ""

    def test_multiline_with_trailing_spaces_and_blank_collapse(self):
        raw = "def foo():  \n\n\n    return 1  \n"
        assert normalize(raw) == "def foo():\n\n    return 1"

    def test_single_line_no_change_needed(self):
        assert normalize("hello world") == "hello world"

    def test_newline_only_between_non_blank_lines_kept(self):
        assert normalize("a\nb") == "a\nb"


class TestIsCorrect:
    def test_identical_strings_correct(self):
        assert is_correct("hello", "hello")

    def test_tab_vs_spaces_equivalent(self):
        assert is_correct("\treturn x", "    return x")

    def test_trailing_whitespace_difference_ignored(self):
        assert is_correct("hello   ", "hello")

    def test_leading_blank_line_difference_ignored(self):
        assert is_correct("\nhello", "hello")

    def test_trailing_blank_line_difference_ignored(self):
        assert is_correct("hello\n", "hello")

    def test_collapsed_blank_lines_equivalent(self):
        assert is_correct("a\n\n\nb", "a\n\nb")

    def test_different_content_incorrect(self):
        assert not is_correct("return x", "return y")

    def test_indentation_spaces_ignored(self):
        assert is_correct("return x", "    return x")

    def test_extra_line_not_ignored(self):
        assert not is_correct("a\nb\nc", "a\nb")

    def test_both_empty_correct(self):
        assert is_correct("", "")

    def test_one_empty_incorrect(self):
        assert not is_correct("hello", "")

    def test_multiline_code_match(self):
        user = "def foo():\n\treturn 1\n"
        stored = "def foo():\n    return 1"
        assert is_correct(user, stored)

    def test_multiline_code_mismatch(self):
        user = "def foo():\n    return 2"
        stored = "def foo():\n    return 1"
        assert not is_correct(user, stored)

    def test_spaces_around_operators_ignored(self):
        assert is_correct("8+1", "8 + 1")

    def test_spaces_ignored_everywhere(self):
        assert is_correct("x=1", "x = 1")

    def test_newline_difference_still_matters(self):
        assert not is_correct("a\nb", "ab")

    def test_case_difference_ignored(self):
        assert is_correct("Hello World", "hello world")

    def test_uppercase_answer_correct(self):
        assert is_correct("RETURN X", "return x")

    def test_mixed_case_multiline_correct(self):
        assert is_correct("def Foo():\n    Return 1", "def foo():\n    return 1")
