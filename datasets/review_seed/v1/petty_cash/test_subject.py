import pytest

from subject import PettyCash, Voucher, count_cash, make_change


@pytest.fixture
def box():
    b = PettyCash(20000, " Mona ")
    b.pay("v1", 1250, "Postage", " stamps ")
    b.pay("v2", 4999, "office")
    b.pay("v3", 5000, " Office ")
    return b


def test_count_cash():
    assert count_cash({5000: 1, 20: 3, 1: 4}) == 5064
    assert count_cash({}) == 0
    assert count_cash({100: 0}) == 0


def test_count_cash_errors():
    with pytest.raises(ValueError):
        count_cash({300: 1})
    with pytest.raises(ValueError):
        count_cash({100: -1})


def test_make_change_greedy():
    assert make_change(5064) == {5000: 1, 50: 1, 10: 1, 1: 4}
    assert list(make_change(5064)) == [5000, 50, 10, 1]
    assert make_change(0) == {}
    assert make_change(7) == {5: 1, 1: 2}


def test_make_change_limited():
    assert make_change(4000, {2000: 1, 1000: 5}) == {2000: 1, 1000: 2}
    assert make_change(4000, {2000: 2, 1000: 5}) == {2000: 2}
    with pytest.raises(ValueError):
        make_change(4000, {2000: 1, 500: 1})
    with pytest.raises(ValueError):
        make_change(-1)


def test_constructor():
    b = PettyCash(10000, "  Sam ")
    assert b.custodian == "Sam"
    assert b.cash_on_hand == 10000
    with pytest.raises(ValueError):
        PettyCash(0, "Sam")


def test_pay_updates_cash_and_vouchers(box):
    assert box.cash_on_hand == 8751
    assert box.vouchers[0] == Voucher("V1", 1250, "postage", "stamps")
    assert [v.category for v in box.vouchers] == ["postage", "office", "office"]


def test_pay_single_limit(box):
    with pytest.raises(ValueError):
        box.pay("v4", 5001, "taxi")
    with pytest.raises(ValueError):
        box.pay("v4", 0, "taxi")
    assert box.pay("v4", 1, "taxi") == 8750


def test_pay_cannot_exceed_cash():
    b = PettyCash(1000, "Sam")
    with pytest.raises(ValueError):
        b.pay("a", 1001, "misc")
    assert b.cash_on_hand == 1000
    assert b.pay("a", 1000, "misc") == 0


def test_duplicate_voucher_numbers(box):
    with pytest.raises(ValueError):
        box.pay(" V1 ", 10, "misc")
    box.replenish()
    with pytest.raises(ValueError):
        box.pay("v2", 10, "misc")
    assert box.pay("v9", 10, "misc") == 19990


def test_spent_by_category(box):
    assert box.spent_by_category() == [("office", 9999), ("postage", 1250)]


def test_spent_by_category_ties_and_empty():
    b = PettyCash(20000, "Sam")
    assert b.spent_by_category() == []
    b.pay("1", 300, "tea")
    b.pay("2", 300, "milk")
    b.pay("3", 500, "cab")
    assert b.spent_by_category() == [("cab", 500), ("milk", 300), ("tea", 300)]


def test_top_up_amount(box):
    assert box.top_up_amount() == 11249


def test_needs_top_up_strict(box):
    assert box.needs_top_up() is False
    box.pay("v4", 3751, "taxi")
    assert box.cash_on_hand == 5000
    assert box.needs_top_up() is False
    box.pay("v5", 1, "taxi")
    assert box.needs_top_up() is True
    assert box.needs_top_up(20) is False


def test_reconcile(box):
    assert box.reconcile(8751) == 0
    assert box.reconcile(8750) == -1
    assert box.reconcile(8800) == 49


def test_replenish(box):
    assert box.replenish() == 11249
    assert box.cash_on_hand == 20000
    assert box.vouchers == []
    assert [v.number for v in box.archived] == ["V1", "V2", "V3"]
    assert box.replenish_count == 1
    assert box.replenish() == 0
    assert box.replenish_count == 2
    assert len(box.archived) == 3


def test_boxes_do_not_share_vouchers():
    a = PettyCash(1000, "A")
    b = PettyCash(1000, "B")
    a.pay("x", 10, "misc")
    assert b.vouchers == []
    assert b.cash_on_hand == 1000


def test_count_then_reconcile(box):
    counted = count_cash({5000: 1, 2000: 1, 1000: 1, 500: 1, 200: 1, 50: 1, 1: 1})
    assert counted == 8751
    assert box.reconcile(counted) == 0


def test_needs_top_up_custom_threshold():
    b = PettyCash(1000, "Sam")
    b.pay("a", 500, "misc")
    assert b.needs_top_up(50) is False
    b.pay("b", 1, "misc")
    assert b.needs_top_up(50) is True
    assert b.needs_top_up(49) is False
