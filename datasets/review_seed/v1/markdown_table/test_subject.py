import pytest

from subject import cell_text, format_table, pad, parse_alignment, parse_table, separator


def test_cell_text_types():
    assert cell_text(None) == ""
    assert cell_text(True) == "yes"
    assert cell_text(False) == "no"
    assert cell_text(2.5) == "2.50"
    assert cell_text(2.0, precision=0) == "2"
    assert cell_text(7) == "7"


def test_cell_text_escapes():
    assert cell_text("a|b") == "a\\|b"
    assert cell_text("a\r\nb\nc\rd") == "a b c d"


def test_pad_modes():
    assert pad("ab", 5, "left") == "ab   "
    assert pad("ab", 5, None) == "ab   "
    assert pad("ab", 5, "right") == "   ab"
    assert pad("ab", 5, "center") == " ab  "
    assert pad("ab", 6, "center") == "  ab  "


def test_pad_no_shrink():
    assert pad("abcdef", 4, "right") == "abcdef"
    assert pad("abcd", 4, "center") == "abcd"


def test_separator_cells():
    assert separator(4, "left") == ":---"
    assert separator(4, "right") == "---:"
    assert separator(4, "center") == ":--:"
    assert separator(3, None) == "---"


def test_format_table_basic():
    table = format_table(["Name", "Qty"], [["apple", 3], ["fig", 12]], ["left", "right"])
    assert table == (
        "| Name  | Qty |\n"
        "| :---- | --: |\n"
        "| apple |   3 |\n"
        "| fig   |  12 |"
    )


def test_format_table_min_width_and_center():
    table = format_table(["a", "b"], [["x", "yz"]], [None, "center"])
    assert table == "| a   |  b  |\n| --- | :-: |\n| x   | yz  |"


def test_format_table_short_row_filled():
    table = format_table(["k", "v"], [["one"]])
    assert table.splitlines()[2] == "| one |     |"


def test_format_table_long_row_raises():
    with pytest.raises(ValueError):
        format_table(["a"], [["1", "2"]])


def test_format_table_alignment_errors():
    with pytest.raises(ValueError):
        format_table(["a", "b"], [], ["left"])
    with pytest.raises(ValueError):
        format_table(["a"], [], ["middle"])
    with pytest.raises(ValueError):
        format_table([], [])


def test_format_table_no_rows_and_floats():
    assert format_table(["price"], []) == "| price |\n| ----- |"
    assert format_table(["p"], [[1.005], [10.0]], ["right"], precision=1).splitlines()[2:] == [
        "|  1.0 |",
        "| 10.0 |",
    ]


def test_format_table_width_counts_escape():
    table = format_table(["c"], [["a|b"]])
    assert table.splitlines() == ["| c    |", "| ---- |", "| a\\|b |"]


def test_parse_alignment():
    assert parse_alignment(" :--- ") == "left"
    assert parse_alignment("---:") == "right"
    assert parse_alignment(":-:") == "center"
    assert parse_alignment("-") is None


@pytest.mark.parametrize("bad", ["", ":", "::", "-x-", "::-", "abc"])
def test_parse_alignment_rejects(bad):
    with pytest.raises(ValueError):
        parse_alignment(bad)


def test_parse_table_round_trip():
    text = format_table(["Name", "Note"], [["a", "x|y"], ["bb", None]], ["right", None])
    headers, aligns, rows = parse_table(text)
    assert headers == ["Name", "Note"]
    assert aligns == ["right", None]
    assert rows == [["a", "x|y"], ["bb", ""]]


def test_parse_table_without_outer_pipes_and_blank_lines():
    headers, aligns, rows = parse_table("a | b\n\n:-|-:\n1 | 2\n")
    assert headers == ["a", "b"]
    assert aligns == ["left", "right"]
    assert rows == [["1", "2"]]


def test_parse_table_errors():
    with pytest.raises(ValueError):
        parse_table("| a |")
    with pytest.raises(ValueError):
        parse_table("| a | b |\n| --- |")
    with pytest.raises(ValueError):
        parse_table("| a | b |\n| - | - |\n| 1 |")


def test_format_table_does_not_modify_inputs():
    headers = ["a", "b"]
    rows = [["x"]]
    aligns = ["left", None]
    format_table(headers, rows, aligns)
    assert headers == ["a", "b"]
    assert rows == [["x"]]
    assert aligns == ["left", None]


def test_format_table_header_escaped_and_bool_cells():
    table = format_table(["a|b", "ok"], [[1, True], [2, False]], ["right", "center"])
    assert table == (
        "| a\\|b | ok  |\n"
        "| ---: | :-: |\n"
        "|    1 | yes |\n"
        "|    2 | no  |"
    )
