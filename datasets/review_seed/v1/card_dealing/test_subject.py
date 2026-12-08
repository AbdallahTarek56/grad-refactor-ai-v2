import pytest

from subject import Card, Shoe, build_deck, cut, deal, parse_card, shuffle_by_indices, sort_hand


def cards(text):
    return [parse_card(code) for code in text.split()]


def test_parse_card_case_and_ten():
    assert parse_card("As") == Card("A", "S")
    assert parse_card("10h") == Card("T", "H")
    assert parse_card(" td ") == Card("T", "D")
    assert str(parse_card("9c")) == "9C"


def test_parse_card_errors():
    for text in ("1S", "AX", "10", "", "ASS"):
        with pytest.raises(ValueError):
            parse_card(text)


def test_build_deck_order():
    deck = build_deck()
    assert len(deck) == 52
    assert str(deck[0]) == "2C"
    assert str(deck[12]) == "AC"
    assert str(deck[13]) == "2D"
    assert str(deck[51]) == "AS"
    assert len(set(deck)) == 52


def test_build_multiple_decks():
    deck = build_deck(2)
    assert len(deck) == 104
    assert str(deck[52]) == "2C"
    with pytest.raises(ValueError):
        build_deck(0)


def test_shuffle_by_indices():
    deck = cards("2C 3C 4C")
    assert shuffle_by_indices(deck, [2, 0, 1]) == cards("4C 2C 3C")
    assert deck == cards("2C 3C 4C")


def test_shuffle_rejects_non_permutation():
    deck = cards("2C 3C 4C")
    for indices in ([0, 0, 1], [0, 1], [1, 2, 3]):
        with pytest.raises(ValueError):
            shuffle_by_indices(deck, indices)


def test_shuffle_empty():
    assert shuffle_by_indices([], []) == []


def test_cut():
    deck = cards("2C 3C 4C 5C 6C")
    assert cut(deck, 2) == cards("4C 5C 6C 2C 3C")
    assert cut(deck, 1) == cards("3C 4C 5C 6C 2C")
    assert cut(deck, 4) == cards("6C 2C 3C 4C 5C")


def test_cut_bounds():
    deck = cards("2C 3C 4C 5C 6C")
    with pytest.raises(ValueError):
        cut(deck, 0)
    with pytest.raises(ValueError):
        cut(deck, 5)


def test_deal_round_robin():
    deck = build_deck()[:7]
    hands, stock = deal(deck, 3, 2)
    assert hands == [cards("2C 5C"), cards("3C 6C"), cards("4C 7C")]
    assert stock == cards("8C")


def test_deal_exact_fit_and_too_few():
    deck = build_deck()[:6]
    hands, stock = deal(deck, 2, 3)
    assert hands == [cards("2C 4C 6C"), cards("3C 5C 7C")]
    assert stock == []
    with pytest.raises(ValueError):
        deal(deck, 7, 1)


def test_deal_argument_order():
    deck = build_deck()[:6]
    hands, _ = deal(deck, 3, 2)
    assert len(hands) == 3
    assert all(len(hand) == 2 for hand in hands)


def test_deal_errors():
    with pytest.raises(ValueError):
        deal(build_deck(), 0, 5)
    with pytest.raises(ValueError):
        deal(build_deck(), 4, 0)


def test_sort_hand_no_trump():
    hand = cards("2C AS KD TC 3S")
    assert sort_hand(hand) == cards("TC 2C KD AS 3S")
    assert hand == cards("2C AS KD TC 3S")


def test_sort_hand_trump_first():
    hand = cards("2C AS KD TC 3S")
    assert sort_hand(hand, "s") == cards("AS 3S TC 2C KD")
    assert sort_hand(hand, "D") == cards("KD TC 2C AS 3S")


def test_shoe_draw_and_dealt():
    shoe = Shoe(2, list(range(103, -1, -1)))
    assert shoe.total == 104
    assert shoe.draw(2) == cards("AS KS")
    assert shoe.draw() == cards("QS")
    assert shoe.dealt == cards("AS KS QS")
    assert len(shoe.cards) == 101


def test_shoe_draw_errors():
    shoe = Shoe(1, list(range(52)))
    with pytest.raises(ValueError):
        shoe.draw(0)
    with pytest.raises(ValueError):
        shoe.draw(53)
    assert shoe.draw(52)[0] == Card("2", "C")
    assert shoe.cards == []


def test_shoe_needs_shuffle_boundary():
    shoe = Shoe(2, list(range(104)))
    shoe.draw(78)
    assert len(shoe.cards) == 26
    assert shoe.needs_shuffle() is False
    shoe.draw(1)
    assert shoe.needs_shuffle() is True
    assert shoe.needs_shuffle(0.2) is False


def test_shoe_rejects_bad_indices():
    with pytest.raises(ValueError):
        Shoe(1, list(range(51)))


def test_shoes_do_not_share_dealt():
    first = Shoe(1, list(range(52)))
    second = Shoe(1, list(range(52)))
    first.draw(3)
    assert second.dealt == []
    assert len(second.cards) == 52
