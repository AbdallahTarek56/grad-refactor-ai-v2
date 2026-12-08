from datetime import datetime, timedelta

import pytest

from subject import Auction, bidder_key, min_increment

ENDS = datetime(2026, 12, 10, 12, 0, 0)
T = datetime(2026, 12, 5, 9, 0, 0)


def make(reserve=5000):
    return Auction("lamp", 1000, ENDS, reserve)


def test_min_increment_bands():
    assert min_increment(0) == 5
    assert min_increment(99) == 5
    assert min_increment(100) == 25
    assert min_increment(499) == 25
    assert min_increment(500) == 50
    assert min_increment(2499) == 50
    assert min_increment(2500) == 100
    assert min_increment(9999) == 100
    assert min_increment(10000) == 250
    with pytest.raises(ValueError):
        min_increment(-1)


def test_bidder_key():
    assert bidder_key("  Ann ") == "ann"
    with pytest.raises(ValueError):
        bidder_key("   ")


def test_constructor():
    with pytest.raises(ValueError):
        Auction("x", 0, ENDS)
    auction = make()
    assert auction.next_minimum() == 1000
    assert auction.leader is None


def test_first_bid_opens_at_start_price():
    auction = make()
    with pytest.raises(ValueError):
        auction.place_bid("ann", 999, T)
    assert auction.place_bid("Ann", 3000, T) == 1000
    assert auction.leader == "ann"
    assert auction.leader_max == 3000


def test_lower_challenger_raises_price():
    auction = make()
    auction.place_bid("ann", 3000, T)
    assert auction.next_minimum() == 1050
    assert auction.place_bid("bob", 1500, T) == 1550
    assert auction.leader == "ann"


def test_minimum_bid_boundary():
    auction = make()
    auction.place_bid("ann", 3000, T)
    auction.place_bid("bob", 1500, T)
    with pytest.raises(ValueError):
        auction.place_bid("bob", 1599, T)
    assert auction.place_bid("bob", 1600, T) == 1650


def test_tie_keeps_earlier_leader():
    auction = make()
    auction.place_bid("ann", 3000, T)
    assert auction.place_bid("bob", 3000, T) == 3000
    assert auction.leader == "ann"


def test_higher_challenger_takes_lead_with_increment():
    auction = make(reserve=None)
    auction.place_bid("ann", 1000, T)
    assert auction.place_bid("bob", 1060, T) == 1050
    assert auction.leader == "bob"
    with pytest.raises(ValueError):
        auction.place_bid("ann", 1099, T)
    assert auction.place_bid("ann", 1100, T) == 1100
    assert auction.leader == "ann"


def test_new_leader_price_capped_by_own_max():
    auction = make(reserve=None)
    auction.place_bid("ann", 3000, T)
    assert auction.place_bid("cy", 3050, T) == 3050
    assert auction.leader == "cy"


def test_reserve_lifts_price():
    auction = make()
    auction.place_bid("ann", 3000, T)
    assert auction.place_bid("cy", 6000, T) == 5000
    assert auction.reserve_met() is True


def test_reserve_exactly_reached_by_leader():
    auction = make()
    assert auction.place_bid("ann", 5000, T) == 5000
    other = make()
    assert other.place_bid("ann", 4999, T) == 1000
    assert other.reserve_met() is False


def test_leader_raises_own_max():
    auction = make()
    auction.place_bid("ann", 3000, T)
    assert auction.place_bid(" ANN ", 4000, T) == 1000
    assert auction.leader_max == 4000
    with pytest.raises(ValueError):
        auction.place_bid("ann", 4000, T)
    with pytest.raises(ValueError):
        auction.place_bid("ann", 3500, T)
    assert len(auction.bids) == 2


def test_bid_time_must_be_before_end():
    auction = make()
    assert auction.place_bid("ann", 3000, ENDS - timedelta(seconds=1)) == 1000
    with pytest.raises(RuntimeError):
        auction.place_bid("bob", 4000, ENDS)


def test_close_with_winner():
    auction = make()
    auction.place_bid("ann", 3000, T)
    auction.place_bid("bob", 1500, T)
    auction.place_bid("cy", 6000, T)
    with pytest.raises(RuntimeError):
        auction.close(ENDS - timedelta(seconds=1))
    assert auction.close(ENDS) == ("cy", 5000)
    with pytest.raises(RuntimeError):
        auction.close(ENDS)
    with pytest.raises(RuntimeError):
        auction.place_bid("dan", 9000, T)


def test_close_reserve_not_met_or_no_bids():
    auction = make()
    auction.place_bid("ann", 3000, T)
    assert auction.close(ENDS) == (None, None)
    assert make().close(ENDS) == (None, None)
    no_reserve = make(reserve=None)
    no_reserve.place_bid("ann", 1200, T)
    assert no_reserve.close(ENDS + timedelta(days=1)) == ("ann", 1000)


def test_bidder_summary():
    auction = make()
    auction.place_bid("bob", 2000, T)
    auction.place_bid("ann", 3000, T)
    auction.place_bid("Bob", 3000, T)
    auction.place_bid("cy", 1100 + 2000, T)
    assert auction.bidder_summary() == [("cy", 3100), ("ann", 3000), ("bob", 3000)]
    assert make().bidder_summary() == []


def test_bids_history_records_normalized_names():
    auction = make()
    auction.place_bid(" Ann ", 3000, T)
    assert auction.bids == [("ann", 3000, T)]


def test_auctions_do_not_share_bids():
    a = make()
    b = make()
    a.place_bid("ann", 3000, T)
    assert b.bids == []
    assert b.leader is None
