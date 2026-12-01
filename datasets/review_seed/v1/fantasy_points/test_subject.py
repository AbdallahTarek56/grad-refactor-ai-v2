import pytest

from subject import Roster, best_lineup, parse_stat_line, rank_teams, score_stats


def test_parse_stat_line():
    assert parse_stat_line("Pass_Yds = 310, pass_td=2") == {"pass_yds": 310, "pass_td": 2}
    assert parse_stat_line("rush_yds=-3,") == {"rush_yds": -3}


def test_parse_stat_line_empty():
    assert parse_stat_line("") == {}
    assert parse_stat_line(" , ") == {}


def test_parse_stat_line_errors():
    for text in ("foo=1", "pass_td=1,pass_td=2", "pass_td", "pass_td=x"):
        with pytest.raises(ValueError):
            parse_stat_line(text)


def test_score_passing_bonus_boundary():
    assert score_stats({"pass_yds": 299, "pass_td": 2, "interception": 1}) == 17.96
    assert score_stats({"pass_yds": 300, "pass_td": 2, "interception": 1}) == 21.0


def test_score_rushing_bonus_boundary():
    line = {"rush_yds": 100, "rush_td": 1, "receptions": 4, "rec_yds": 30}
    assert score_stats(line) == 26.0
    line["rush_yds"] = 99
    assert score_stats(line) == 22.9


def test_score_ppr_setting():
    line = {"receptions": 4, "rec_yds": 30}
    assert score_stats(line) == 7.0
    assert score_stats(line, ppr=0.5) == 5.0
    assert score_stats(line, ppr=0.0) == 3.0


def test_score_receiving_bonus_and_misc():
    assert score_stats({"rec_yds": 100}) == 13.0
    assert score_stats({"rec_yds": 99}) == 9.9
    assert score_stats({"fumble_lost": 1, "two_pt": 2}) == 2.0
    assert score_stats({"rec_td": 1}) == 6.0


def test_score_empty():
    assert score_stats({}) == 0.0


def test_best_lineup():
    projections = {
        "QB1": ("QB", 20.0), "QB2": ("QB", 18.0),
        "RB1": ("RB", 15.0), "RB2": ("RB", 14.0), "RB3": ("RB", 13.0),
        "WR1": ("WR", 12.0), "WR2": ("WR", 11.0), "WR3": ("WR", 10.0),
        "TE1": ("TE", 9.0), "TE2": ("TE", 9.5), "K1": ("K", 8.0),
    }
    assert best_lineup(projections) == {
        "QB1": "QB", "RB1": "RB", "RB2": "RB", "WR1": "WR", "WR2": "WR",
        "TE2": "TE", "K1": "K", "RB3": "FLEX",
    }


def test_best_lineup_ties_by_name():
    projections = {"c": ("RB", 10.0), "b": ("RB", 10.0), "a": ("RB", 10.0)}
    assert best_lineup(projections) == {"a": "RB", "b": "RB", "c": "FLEX"}


def test_best_lineup_qb_never_flex():
    projections = {"q1": ("QB", 30.0), "q2": ("QB", 25.0), "w": ("WR", 1.0)}
    assert best_lineup(projections) == {"q1": "QB", "w": "WR"}


def test_best_lineup_sparse():
    assert best_lineup({"K1": ("K", 7.0)}) == {"K1": "K"}
    assert best_lineup({}) == {}


def test_rank_teams_shared_ranks():
    totals = {"b": 100.0, "a": 100.0, "c": 120.0, "d": 90.0}
    assert rank_teams(totals) == [(1, "c", 120.0), (2, "a", 100.0), (2, "b", 100.0), (4, "d", 90.0)]
    assert rank_teams({}) == []


def test_rank_teams_three_way_tie():
    assert rank_teams({"x": 5.0, "y": 5.0, "z": 5.0, "w": 6.0}) == [
        (1, "w", 6.0), (2, "x", 5.0), (2, "y", 5.0), (2, "z", 5.0)
    ]


def test_add_player_normalizes_and_validates():
    roster = Roster("me")
    roster.add_player("Back", " rb ")
    assert roster.players == {"Back": "RB"}
    with pytest.raises(ValueError):
        roster.add_player("Back", "WR")
    with pytest.raises(ValueError):
        roster.add_player("D", "DEF")


def test_roster_limit():
    roster = Roster("me")
    for n in range(15):
        roster.add_player(f"p{n}", "WR")
    with pytest.raises(ValueError):
        roster.add_player("extra", "WR")
    assert len(roster.players) == 15


def test_start_slots_and_flex():
    roster = Roster("me")
    roster.add_player("W", "WR")
    roster.add_player("Q", "QB")
    roster.start("W", "flex")
    assert roster.starters == {"W": "FLEX"}
    with pytest.raises(ValueError):
        roster.start("Q", "FLEX")
    with pytest.raises(ValueError):
        roster.start("Q", "WR")
    with pytest.raises(ValueError):
        roster.start("W", "WR")


def test_start_slot_capacity():
    roster = Roster("me")
    for name in ("r1", "r2", "r3"):
        roster.add_player(name, "RB")
    roster.start("r1", "RB")
    roster.start("r2", "RB")
    with pytest.raises(ValueError):
        roster.start("r3", "RB")
    roster.start("r3", "FLEX")
    assert roster.starters["r3"] == "FLEX"


def test_start_unknown_player_or_slot():
    roster = Roster("me")
    roster.add_player("K1", "K")
    with pytest.raises(KeyError):
        roster.start("nobody", "K")
    with pytest.raises(KeyError):
        roster.start("K1", "BN")


def test_bench():
    roster = Roster("me")
    roster.add_player("K1", "K")
    roster.start("K1", "K")
    assert roster.bench("K1") is True
    assert roster.bench("K1") is False
    assert roster.starters == {}


def test_week_total():
    roster = Roster("me")
    for name, pos in (("Q", "QB"), ("R", "RB"), ("W", "WR")):
        roster.add_player(name, pos)
    roster.start("Q", "QB")
    roster.start("R", "RB")
    assert roster.week_total({"Q": 21.04, "R": 10.1, "W": 7.5}) == (31.14, 7.5)
    assert roster.week_total({}) == (0.0, 0.0)


def test_rosters_do_not_share_players():
    first = Roster("a")
    second = Roster("b")
    first.add_player("X", "QB")
    assert second.players == {}
