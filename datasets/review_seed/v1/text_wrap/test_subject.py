import pytest

from subject import Wrapper, justify, raggedness, truncate, wrap_paragraphs


def test_wrap_greedy():
    assert Wrapper(10).wrap("the quick brown fox jumps") == ["the quick", "brown fox", "jumps"]


def test_wrap_exact_fit_allowed():
    assert Wrapper(9).wrap("the quick brown") == ["the quick", "brown"]
    assert Wrapper(8).wrap("the quick brown") == ["the", "quick", "brown"]


def test_wrap_collapses_whitespace():
    assert Wrapper(20).wrap("  a \t b\n\nc  ") == ["a b c"]


def test_wrap_empty():
    assert Wrapper(5).wrap("") == []
    assert Wrapper(5).wrap(" \n\t ") == []
    assert Wrapper(5).fill("") == ""


def test_wrap_breaks_long_word_without_hyphen():
    assert Wrapper(4).wrap("abcdefghij") == ["abcd", "efgh", "ij"]


def test_long_word_after_text_starts_new_line():
    assert Wrapper(5).wrap("hi abcdefgh x") == ["hi", "abcde", "fgh x"]


def test_long_word_exactly_width_not_broken():
    assert Wrapper(4).wrap("ab abcd") == ["ab", "abcd"]


def test_no_break_long_words():
    assert Wrapper(4, break_long_words=False).wrap("ab abcdefg c") == ["ab", "abcdefg", "c"]


def test_indents():
    wrapper = Wrapper(10, indent="  ", first_indent="* ")
    assert wrapper.wrap("one two three four") == ["* one two", "  three", "  four"]


def test_indent_only():
    assert Wrapper(8, indent="> ").wrap("aa bb cc dd") == ["> aa bb", "> cc dd"]


def test_indent_counts_when_breaking_words():
    assert Wrapper(5, indent="  ").wrap("abcdefg") == ["  abc", "  def", "  g"]


def test_wrapper_validation():
    with pytest.raises(ValueError):
        Wrapper(0)
    with pytest.raises(ValueError):
        Wrapper(3, indent="   ")
    with pytest.raises(ValueError):
        Wrapper(4, indent="", first_indent="1234")
    assert Wrapper(1).wrap("ab") == ["a", "b"]


def test_fill_joins_lines():
    assert Wrapper(7).fill("aaa bbb ccc") == "aaa bbb\nccc"


def test_wrap_paragraphs():
    text = "\n\nfirst para here\ncontinues\n\n  \n\nsecond one\n\n"
    assert wrap_paragraphs(text, 10) == "first para\nhere\ncontinues\n\nsecond one"
    assert wrap_paragraphs("", 10) == ""


def test_justify_even_and_leftover():
    assert justify("a b c", 9) == "a   b   c"
    assert justify("a b c", 8) == "a   b  c"
    assert justify("aa  bb", 6) == "aa  bb"


def test_justify_single_word_and_empty():
    assert justify("word", 7) == "word   "
    assert justify("", 3) == "   "


def test_justify_too_long():
    assert justify("ab cd", 5) == "ab cd"
    with pytest.raises(ValueError):
        justify("ab cd", 4)


def test_truncate():
    assert truncate("hello", 5) == "hello"
    assert truncate("hello!", 5) == "he..."
    assert truncate("ab cdef", 6) == "ab..."
    assert truncate("abcdef", 4, ellipsis="~") == "abc~"


def test_truncate_bad_width():
    assert truncate("abcdef", 3) == "..."
    with pytest.raises(ValueError):
        truncate("abcdef", 2)


def test_raggedness():
    assert raggedness(["abc", "a", "zz"], 4) == 1 + 9
    assert raggedness(["abcd"], 4) == 0
    assert raggedness([], 4) == 0
    with pytest.raises(ValueError):
        raggedness(["abcde", "a"], 4)
    with pytest.raises(ValueError):
        raggedness(["a", "abcde"], 4)
