import pytest

from festival.models import Guest
from festival.voting import Award, BallotError, Tally

JURORS = [Guest("j1", "Ines", "jury"), Guest("j2", "Pavel", "jury"), Guest("j3", "Noor", "jury")]
AWARD = Award("gold", "Golden Reel", frozenset({"j1", "j2", "j3"}), ("f1", "f2", "f3", "f4"))


def test_scores_use_three_two_one():
    tally = Tally(AWARD)
    tally.submit(JURORS[0], ["f1", "f2", "f3"])
    tally.submit(JURORS[1], ["f2", "f1"])
    assert tally.scores() == {"f1": 5, "f2": 5, "f3": 1, "f4": 0}


def test_tie_on_points_goes_to_more_first_places():
    tally = Tally(AWARD)
    tally.submit(JURORS[0], ["f4"])
    tally.submit(JURORS[1], ["f1", "f3"])
    tally.submit(JURORS[2], ["f2", "f1", "f3"])
    assert tally.standings() == [("f1", 5), ("f2", 3), ("f4", 3), ("f3", 3)]


def test_revote_replaces_earlier_ballot():
    tally = Tally(AWARD)
    tally.submit(JURORS[0], ["f1"])
    tally.submit(JURORS[0], ["f4"])
    assert tally.scores()["f1"] == 0
    assert tally.scores()["f4"] == 3


def test_invalid_ballots_are_refused():
    tally = Tally(AWARD)
    with pytest.raises(BallotError):
        tally.submit(Guest("p1", "Tom", "press"), ["f1"])
    with pytest.raises(BallotError):
        tally.submit(JURORS[0], ["f1", "f1"])
    with pytest.raises(BallotError):
        tally.submit(JURORS[0], ["f9"])
    with pytest.raises(BallotError):
        tally.submit(JURORS[0], [])


def test_winner_needs_closed_voting_and_quorum():
    tally = Tally(AWARD)
    tally.submit(JURORS[0], ["f2"])
    assert not tally.has_quorum()
    tally.submit(JURORS[1], ["f2", "f1"])
    with pytest.raises(BallotError):
        tally.winner()
    tally.close()
    assert tally.has_quorum()
    assert tally.winner() == "f2"
    with pytest.raises(BallotError):
        tally.submit(JURORS[2], ["f1"])
