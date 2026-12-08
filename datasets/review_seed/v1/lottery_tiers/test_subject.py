import pytest

from subject import DrawResult, Ticket, match_counts, parse_ticket, prize_tier

DRAW = Ticket((1, 2, 3, 4, 5), 6)


def t(text):
    return parse_ticket(text)


def test_ticket_sorts_main_numbers():
    assert Ticket((45, 12, 5, 34, 23), 7).main == (5, 12, 23, 34, 45)


def test_ticket_boundaries_accepted():
    ticket = Ticket((1, 2, 3, 4, 50), 10)
    assert ticket.main[-1] == 50
    assert Ticket((1, 2, 3, 4, 5), 1).bonus == 1


def test_ticket_validation():
    bad = [((1, 2, 3, 4), 1), ((1, 1, 2, 3, 4), 1), ((0, 2, 3, 4, 5), 1),
           ((1, 2, 3, 4, 51), 1), ((1, 2, 3, 4, 5), 0), ((1, 2, 3, 4, 5), 11),
           ((1, 2, 3, 4, 5, 6), 1)]
    for main, bonus in bad:
        with pytest.raises(ValueError):
            Ticket(main, bonus)


def test_parse_ticket():
    assert t("45 12, 5 34 23 + 7") == Ticket((5, 12, 23, 34, 45), 7)
    assert t("1,2,3,4,5+6") == DRAW


def test_parse_ticket_errors():
    for text in ("1 2 3 4 5 6", "1 2 3 4 5 + 6 + 7", "1 2 3 4 a + 6", "+", "1 2 3 4 5 + "):
        with pytest.raises(ValueError):
            parse_ticket(text)


def test_match_counts():
    assert match_counts(t("1 2 3 40 41 + 6"), DRAW) == (3, True)
    assert match_counts(t("1 2 3 4 5 + 9"), DRAW) == (5, False)
    assert match_counts(t("10 11 12 13 14 + 5"), DRAW) == (0, False)


def test_prize_tier_table():
    expected = {
        (5, True): 1, (5, False): 2, (4, True): 3, (4, False): 4, (3, True): 5,
        (3, False): 6, (2, True): 7, (2, False): 8, (1, True): 9,
    }
    for (main, bonus), tier in expected.items():
        assert prize_tier(main, bonus) == tier, (main, bonus)


def test_prize_tier_no_prize():
    assert prize_tier(1, False) is None
    assert prize_tier(0, True) is None
    assert prize_tier(0, False) is None


def test_tier_fund():
    result = DrawResult(DRAW, 1000, rollover_in=100)
    assert result.tier_fund(1) == 600
    assert result.tier_fund(2) == 150
    assert result.tier_fund(3) == 100
    assert result.tier_fund(4) == 50
    assert result.tier_fund(5) == 0


def test_tier_fund_rounds_down():
    result = DrawResult(DRAW, 1001)
    assert result.tier_fund(1) == 500
    assert result.tier_fund(2) == 150
    assert result.tier_fund(4) == 50


def test_settle_mixed_tickets():
    tickets = [t("1 2 3 4 5 + 6"), t("1 2 3 4 5 + 7"), t("1 2 3 4 5 + 8"),
               t("1 2 3 40 41 + 6"), t("10 11 12 13 14 + 1")]
    result = DrawResult(DRAW, 1_000_000)
    assert result.settle(tickets) == [500_000, 75_000, 75_000, 5_000, 0]
    assert result.winners == {1: 1, 2: 2, 5: 1}
    assert result.rollover_out == 150_000


def test_settle_leftover_cents_roll_over():
    tickets = [t("1 2 3 4 5 + 6")] * 3
    result = DrawResult(DRAW, 1000)
    assert result.settle(tickets) == [166, 166, 166]
    assert result.rollover_out == 2 + 150 + 100 + 50


def test_settle_no_jackpot_rolls_over_with_incoming():
    result = DrawResult(DRAW, 1000, rollover_in=250)
    assert result.settle([t("1 2 3 4 9 + 6")]) == [100]
    assert result.winners == {3: 1}
    assert result.rollover_out == 750 + 150 + 50


def test_fixed_tiers_pay_each_winner():
    tickets = [t("1 2 3 40 41 + 9"), t("1 2 3 40 42 + 9"), t("1 2 30 40 41 + 6"),
               t("1 2 30 40 41 + 9"), t("1 20 30 40 41 + 6")]
    result = DrawResult(DRAW, 0)
    assert result.settle(tickets) == [1500, 1500, 1000, 500, 300]
    assert result.winners == {6: 2, 7: 1, 8: 1, 9: 1}


def test_settle_empty():
    result = DrawResult(DRAW, 1000)
    assert result.settle([]) == []
    assert result.winners == {}
    assert result.rollover_out == 800


def test_settle_twice_resets_state():
    result = DrawResult(DRAW, 1000)
    result.settle([t("1 2 3 4 5 + 6")])
    result.settle([t("1 2 30 40 41 + 9")])
    assert result.winners == {8: 1}
    assert result.rollover_out == 800


def test_total_paid():
    tickets = [t("1 2 3 4 5 + 6"), t("1 20 30 40 41 + 6")]
    assert DrawResult(DRAW, 1000).total_paid(tickets) == 800


def test_negative_amounts_rejected():
    with pytest.raises(ValueError):
        DrawResult(DRAW, -1)
    with pytest.raises(ValueError):
        DrawResult(DRAW, 10, rollover_in=-5)


def test_results_do_not_share_winners():
    first = DrawResult(DRAW, 1000)
    second = DrawResult(DRAW, 1000)
    first.settle([DRAW])
    assert second.winners == {}
    assert second.rollover_out == 0
