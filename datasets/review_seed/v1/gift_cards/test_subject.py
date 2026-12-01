from datetime import date

import pytest

from subject import (
    GiftCard,
    GiftCardRegistry,
    clean_code,
    format_code,
    is_valid_code,
    luhn_check_digit,
)

TODAY = date(2026, 12, 1)
FIRST = "6000000000000015"
SECOND = "6000000000000023"


@pytest.fixture
def reg():
    r = GiftCardRegistry()
    r.issue(2500, TODAY)
    return r


def test_luhn_check_digit():
    assert luhn_check_digit("7992739871") == 3
    assert luhn_check_digit("600000000000001") == 5
    assert luhn_check_digit("0") == 0
    with pytest.raises(ValueError):
        luhn_check_digit("")
    with pytest.raises(ValueError):
        luhn_check_digit("12a4")


def test_clean_and_format_code():
    assert clean_code("6000-0000 0000-0015") == FIRST
    assert format_code(FIRST) == "6000-0000-0000-0015"
    assert format_code("6000 0000 0000 0015") == "6000-0000-0000-0015"


def test_is_valid_code():
    assert is_valid_code(FIRST) is True
    assert is_valid_code("6000-0000-0000-0015") is True
    assert is_valid_code("6000000000000016") is False
    assert is_valid_code("600000000000015") is False
    assert is_valid_code("60000000000000150") is False
    assert is_valid_code("600000000000001x") is False


def test_registry_prefix_validation():
    with pytest.raises(ValueError):
        GiftCardRegistry("600")
    with pytest.raises(ValueError):
        GiftCardRegistry("60a0")


def test_issue_codes_are_sequential(reg):
    assert list(reg.cards) == [FIRST]
    assert reg.issue(500, TODAY) == SECOND
    assert GiftCardRegistry("1234").issue(500, TODAY) == "1234000000000014"


def test_issue_limits():
    r = GiftCardRegistry()
    with pytest.raises(ValueError):
        r.issue(499, TODAY)
    with pytest.raises(ValueError):
        r.issue(50001, TODAY)
    assert r.issue(50000, TODAY) == FIRST
    assert r.cards[FIRST].balance == 50000


def test_issue_sets_expiry_and_history(reg):
    card = reg.cards[FIRST]
    assert card.expires_on == date(2027, 12, 1)
    assert card.history == [(TODAY, "issue", 2500, 2500)]


def test_get_errors(reg):
    assert reg.get("6000-0000-0000-0015").balance == 2500
    with pytest.raises(ValueError):
        reg.get("6000000000000016")
    with pytest.raises(KeyError):
        reg.get("6000000000000031")


def test_balance_expiry_inclusive(reg):
    assert reg.balance(FIRST, date(2027, 12, 1)) == 2500
    assert reg.balance(FIRST, date(2027, 12, 2)) == 0


def test_redeem_partial_and_split_tender(reg):
    assert reg.redeem(FIRST, 1000, TODAY) == 1000
    assert reg.balance(FIRST, TODAY) == 1500
    assert reg.redeem(FIRST, 2000, date(2026, 12, 5)) == 1500
    assert reg.balance(FIRST, TODAY) == 0
    assert reg.redeem(FIRST, 100, date(2026, 12, 6)) == 0
    assert reg.cards[FIRST].history[1:] == [
        (TODAY, "redeem", 1000, 1500),
        (date(2026, 12, 5), "redeem", 1500, 0),
    ]


def test_redeem_errors(reg):
    with pytest.raises(ValueError):
        reg.redeem(FIRST, 0, TODAY)
    with pytest.raises(ValueError):
        reg.redeem(FIRST, 100, date(2027, 12, 2))
    assert reg.redeem(FIRST, 100, date(2027, 12, 1)) == 100


def test_reload_limits(reg):
    with pytest.raises(ValueError):
        reg.reload(FIRST, 499, TODAY)
    with pytest.raises(ValueError):
        reg.reload(FIRST, 47501, TODAY)
    assert reg.reload(FIRST, 47500, TODAY) == 50000
    assert reg.cards[FIRST].history[-1] == (TODAY, "reload", 47500, 50000)


def test_reload_extends_expiry(reg):
    reg.reload(FIRST, 500, date(2027, 6, 1))
    assert reg.cards[FIRST].expires_on == date(2028, 5, 31)
    reg.reload(FIRST, 500, date(2027, 1, 1))
    assert reg.cards[FIRST].expires_on == date(2028, 5, 31)


def test_reload_expired_card(reg):
    with pytest.raises(ValueError):
        reg.reload(FIRST, 1000, date(2027, 12, 2))


def test_frozen_card(reg):
    reg.set_frozen("6000-0000-0000-0015", True)
    with pytest.raises(PermissionError):
        reg.redeem(FIRST, 100, TODAY)
    with pytest.raises(PermissionError):
        reg.reload(FIRST, 1000, TODAY)
    assert reg.balance(FIRST, TODAY) == 2500
    reg.set_frozen(FIRST, False)
    assert reg.redeem(FIRST, 100, TODAY) == 100


def test_liability(reg):
    reg.issue(1000, date(2026, 12, 10))
    reg.set_frozen(SECOND, True)
    assert reg.liability(TODAY) == 3500
    assert reg.liability(date(2027, 12, 2)) == 1000
    assert reg.liability(date(2027, 12, 11)) == 0
    assert GiftCardRegistry().liability(TODAY) == 0


def test_card_is_expired():
    card = GiftCard("x", 1, date(2026, 1, 1))
    assert card.is_expired(date(2026, 1, 1)) is False
    assert card.is_expired(date(2026, 1, 2)) is True


def test_registries_do_not_share_cards():
    a = GiftCardRegistry()
    b = GiftCardRegistry()
    a.issue(500, TODAY)
    assert b.cards == {}
    assert b.issue(500, TODAY) == FIRST
