import pytest

from subject import ListDiff, apply_script, diff_lists, edit_script, index_changes, lcs


def test_lcs_basic():
    assert lcs("ABCBDAB", "BDCABA") in (list("BCBA"), list("BDAB"), list("BCAB"))
    assert len(lcs("ABCBDAB", "BDCABA")) == 4


def test_lcs_exact_tie_break():
    assert lcs(["a", "b"], ["b", "a"]) == ["b"]
    assert lcs(["x", "a", "y"], ["a"]) == ["a"]


def test_lcs_empty():
    assert lcs([], [1, 2]) == []
    assert lcs([1, 2], []) == []
    assert lcs([1, 2, 3], [1, 2, 3]) == [1, 2, 3]


def test_diff_added_removed():
    result = diff_lists(["a", "b", "c"], ["a", "c", "d", "e"])
    assert result.added == ["d", "e"]
    assert result.removed == ["b"]
    assert result.moved == []
    assert result.unchanged == 2


def test_diff_moved_single_item():
    result = diff_lists([1, 2, 3, 4], [1, 4, 2, 3])
    assert result.moved == [4]
    assert result.unchanged == 3
    assert result.added == [] and result.removed == []


def test_diff_moved_in_new_order():
    result = diff_lists(["a", "b", "c", "d", "e"], ["e", "d", "a", "b", "c"])
    assert result.moved == ["e", "d"]
    assert result.unchanged == 3


def test_diff_identical_and_empty():
    assert diff_lists([1, 2], [1, 2]).is_empty() is True
    empty = diff_lists([], [])
    assert empty.is_empty() is True
    assert empty.unchanged == 0


def test_diff_argument_order_matters():
    forward = diff_lists(["a"], ["a", "b"])
    backward = diff_lists(["a", "b"], ["a"])
    assert forward.added == ["b"] and forward.removed == []
    assert backward.removed == ["b"] and backward.added == []


def test_diff_duplicates_raise():
    with pytest.raises(ValueError):
        diff_lists([1, 1], [1])
    with pytest.raises(ValueError):
        diff_lists([1], [2, 2])


def test_summary_and_is_empty():
    result = diff_lists(["a", "b", "c"], ["c", "a", "x"])
    assert result.summary() == "+1 -1 ~1 =1"
    assert result.is_empty() is False
    assert ListDiff().summary() == "+0 -0 ~0 =0"


def test_is_empty_with_only_moves():
    assert diff_lists([1, 2], [2, 1]).is_empty() is False


def test_listdiff_instances_do_not_share_lists():
    first = ListDiff()
    first.added.append(1)
    assert ListDiff().added == []


def test_index_changes():
    assert index_changes(["a", "b", "c"], ["c", "a", "b", "z"]) == [("c", 2, 0), ("a", 0, 1), ("b", 1, 2)]
    assert index_changes(["a", "b"], ["a", "x", "b"]) == [("b", 1, 2)]
    assert index_changes([], []) == []


def test_index_changes_ignores_first_position():
    assert index_changes(["a", "b"], ["a", "c"]) == []


def test_index_changes_duplicates():
    with pytest.raises(ValueError):
        index_changes(["a"], ["a", "a"])


def test_edit_script_shape():
    assert edit_script(["a", "b", "c"], ["a", "x", "c"]) == [
        ("keep", "a"),
        ("delete", "b"),
        ("insert", "x"),
        ("keep", "c"),
    ]


def test_edit_script_trailing_ops():
    assert edit_script([1, 2], [1, 3, 4]) == [("keep", 1), ("delete", 2), ("insert", 3), ("insert", 4)]
    assert edit_script([], ["n"]) == [("insert", "n")]
    assert edit_script(["o"], []) == [("delete", "o")]


@pytest.mark.parametrize("old,new", [("kitten", "sitting"), ("abc", "cba"), ("", "xyz"), ("same", "same")])
def test_script_round_trip(old, new):
    assert apply_script(list(old), edit_script(list(old), list(new))) == list(new)


def test_apply_script_errors():
    with pytest.raises(ValueError):
        apply_script(["a"], [("keep", "b")])
    with pytest.raises(ValueError):
        apply_script(["a", "b"], [("keep", "a")])
    with pytest.raises(ValueError):
        apply_script(["a"], [("move", "a")])
    with pytest.raises(ValueError):
        apply_script([], [("delete", "a")])


def test_apply_script_delete_drops_item():
    assert apply_script(["a", "b"], [("delete", "a"), ("keep", "b"), ("insert", "c")]) == ["b", "c"]
