import pytest

from subject import (
    QueryParams,
    build_query,
    decode_component,
    encode_component,
    parse_query,
    with_query,
)


def test_encode_unreserved_kept():
    assert encode_component("Az09-_.~") == "Az09-_.~"


def test_encode_space_modes():
    assert encode_component("a b") == "a+b"
    assert encode_component("a b", plus_for_space=False) == "a%20b"


def test_encode_reserved_and_unicode():
    assert encode_component("a&b=c/d?") == "a%26b%3Dc%2Fd%3F"
    assert encode_component("é") == "%C3%A9"
    assert encode_component("+") == "%2B"
    assert encode_component("") == ""


def test_decode_basic():
    assert decode_component("a+b%2Bc") == "a b+c"
    assert decode_component("%c3%a9") == "é"
    assert decode_component("plain") == "plain"


@pytest.mark.parametrize("bad", ["%", "%4", "abc%zz", "%FF"])
def test_decode_rejects(bad):
    with pytest.raises(ValueError):
        decode_component(bad)


def test_round_trip():
    text = "q=10% off & more/é"
    assert decode_component(encode_component(text)) == text


def test_build_query_sorted_and_types():
    params = {"page": 2, "q": "red shoes", "active": True, "draft": False, "skip": None}
    assert build_query(params) == "active=true&draft=false&page=2&q=red+shoes"


def test_build_query_keep_order_and_lists():
    params = {"z": 1, "tag": ["a", None, "b c"], "a": 0}
    assert build_query(params, sort_keys=False) == "z=1&tag=a&tag=b+c&a=0"


def test_build_query_empty():
    assert build_query({}) == ""
    assert build_query({"x": None}) == ""


def test_parse_query_basic():
    assert parse_query("?a=1&b=two+words&a=3") == {"a": ["1", "3"], "b": ["two words"]}


def test_parse_query_edge_pieces():
    assert parse_query("a=1&&flag&c=x=y&=v") == {"a": ["1"], "flag": [""], "c": ["x=y"], "": ["v"]}
    assert parse_query("") == {}
    assert parse_query("?") == {}


def test_parse_query_only_one_question_mark_removed():
    assert parse_query("??a=1") == {"?a": ["1"]}


def test_query_params_get():
    params = QueryParams("a=1&a=2&b=")
    assert params.get("a") == "1"
    assert params.get("b") == ""
    assert params.get("c") is None
    assert params.get("c", "d") == "d"


def test_get_int_and_minimum_boundary():
    params = QueryParams("page=3&size=x&low=0")
    assert params.get_int("page", 1) == 3
    assert params.get_int("missing", 7) == 7
    assert params.get_int("page", 1, minimum=3) == 3
    with pytest.raises(ValueError):
        params.get_int("page", 1, minimum=4)
    with pytest.raises(ValueError):
        params.get_int("size", 1)
    assert params.get_int("low", 5, minimum=0) == 0


def test_add_set_remove():
    params = QueryParams("a=1")
    params.add("a", 2)
    params.add("b", True)
    assert params.to_string() == "a=1&a=2&b=true"
    params.set("a", "x")
    assert params.to_string() == "a=x&b=true"
    assert params.remove("b") == 1
    assert params.remove("b") == 0
    assert params.to_string() == "a=x"


def test_query_params_instances_independent():
    first = QueryParams()
    second = QueryParams()
    first.add("a", 1)
    assert second.to_string() == ""


def test_with_query_replaces_and_appends():
    url = "https://x.test/s?q=old&page=2#top"
    assert with_query(url, {"q": "new one", "sort": "asc"}) == "https://x.test/s?page=2&q=new+one&sort=asc#top"


def test_with_query_none_removes_and_no_question_mark():
    assert with_query("/p?a=1", {"a": None}) == "/p"
    assert with_query("/p", {}) == "/p"
    assert with_query("/p", {"t": ["x", "y"]}) == "/p?t=x&t=y"
