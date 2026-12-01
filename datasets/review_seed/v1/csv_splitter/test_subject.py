import pytest

from subject import CsvTable, join_fields, needs_quotes, sniff_delimiter, split_line


def test_split_plain():
    assert split_line("a,b,c") == ["a", "b", "c"]


def test_split_keeps_spaces_in_unquoted():
    assert split_line(" a , b") == [" a ", " b"]


def test_split_empty_and_trailing():
    assert split_line("") == [""]
    assert split_line("a,") == ["a", ""]
    assert split_line(",") == ["", ""]
    assert split_line("a,,b") == ["a", "", "b"]


def test_split_quoted_with_delimiter_and_doubled_quote():
    assert split_line('"x, y","say ""hi""",z') == ["x, y", 'say "hi"', "z"]


def test_split_empty_quoted_field():
    assert split_line('"",a') == ["", "a"]
    assert split_line('a,""') == ["a", ""]


def test_split_quote_inside_unquoted_is_literal():
    assert split_line('ab"c,d') == ['ab"c', "d"]


def test_split_custom_delimiter_and_quote():
    assert split_line("'a;b';c", delimiter=";", quote="'") == ["a;b", "c"]


def test_split_errors():
    with pytest.raises(ValueError):
        split_line('"open,b')
    with pytest.raises(ValueError):
        split_line('"a"b,c')
    with pytest.raises(ValueError):
        split_line("a,b", delimiter=",,")
    with pytest.raises(ValueError):
        split_line("a,b", delimiter='"')


def test_needs_quotes():
    assert needs_quotes("") is False
    assert needs_quotes("plain") is False
    assert needs_quotes("a,b") is True
    assert needs_quotes('a"b') is True
    assert needs_quotes("a\nb") is True
    assert needs_quotes("a\rb") is True
    assert needs_quotes(" a") is True
    assert needs_quotes("a ") is True
    assert needs_quotes("a b") is False
    assert needs_quotes("a;b") is False
    assert needs_quotes("a;b", delimiter=";") is True


def test_join_fields():
    assert join_fields(["a", "b,c", 'q"t', None, 3]) == 'a,"b,c","q""t",,3'
    assert join_fields([]) == ""
    assert join_fields(["x", "y"], delimiter="|") == "x|y"


def test_round_trip():
    fields = ["a", "b, c", ' "quoted" ', "", "multi\nline"]
    assert split_line(join_fields(fields)) == fields


def test_sniff_delimiter():
    assert sniff_delimiter("a;b;c,d") == ";"
    assert sniff_delimiter("a\tb\tc") == "\t"
    assert sniff_delimiter("plain") == ","
    assert sniff_delimiter('"a;b;c",d') == ","


def test_sniff_tie_goes_to_first_candidate():
    assert sniff_delimiter("a;b|c") == ";"
    assert sniff_delimiter("a;b|c", candidates="|;") == "|"


def test_table_basic():
    table = CsvTable(["name, city", "Ann,Cairo", "", "Bob,Giza", "   "])
    assert table.header == ["name", "city"]
    assert table.rows == [{"name": "Ann", "city": "Cairo"}, {"name": "Bob", "city": "Giza"}]
    assert table.blank_lines == 2


def test_table_leading_blank_lines():
    table = CsvTable(["", "a,b", "1,2"])
    assert table.header == ["a", "b"]
    assert table.blank_lines == 1


def test_table_wrong_field_count_reports_line():
    with pytest.raises(ValueError, match="line 3"):
        CsvTable(["a,b", "1,2", "1,2,3"])


def test_table_duplicate_header():
    with pytest.raises(ValueError):
        CsvTable(["a, a"])


def test_table_empty():
    table = CsvTable([])
    assert table.header == []
    assert table.rows == []


def test_column_and_where():
    table = CsvTable(["id;tag", "1;Red", "2;red", "3;blue"], delimiter=";")
    assert table.column("tag") == ["Red", "red", "blue"]
    assert table.where("tag", "red") == [{"id": "2", "tag": "red"}]
    assert [r["id"] for r in table.where("tag", "RED", ignore_case=True)] == ["1", "2"]
    with pytest.raises(KeyError):
        table.column("nope")
    with pytest.raises(KeyError):
        table.where("nope", "x")


def test_tables_do_not_share_rows():
    first = CsvTable(["a", "1"])
    second = CsvTable(["a"])
    assert second.rows == []
    assert first.rows == [{"a": "1"}]
