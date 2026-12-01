from datetime import date

import pytest

from subject import (
    Apiary,
    Inspection,
    needs_mite_treatment,
    next_inspection,
    parse_notes,
    swarm_risk,
)

MAY1 = date(2026, 5, 1)


def insp(hive="Hive A", on=MAY1, brood=6, honey=3, queen=True, eggs=True, mites=None):
    return Inspection(hive, on, brood, honey, queen, eggs, mites)


def test_parse_notes_full():
    got = parse_notes("Hive A", MAY1, "brood=6 honey=3 queen=y eggs=n mites=2.5 temper=4")
    assert got == Inspection("Hive A", MAY1, 6, 3, True, False, 2.5, 4)


def test_parse_notes_defaults_and_case():
    got = parse_notes("H", MAY1, "EGGS=Yes Queen=no Honey=0 BROOD=20")
    assert got == Inspection("H", MAY1, 20, 0, False, True, None, 3)


def test_parse_notes_missing_and_unknown_keys():
    for notes in ("brood=6 honey=3 queen=y", "brood=6 honey=3 queen=y eggs=y weight=40"):
        with pytest.raises(ValueError):
            parse_notes("H", MAY1, notes)


def test_parse_notes_bad_values():
    bad = (
        "brood=six honey=3 queen=y eggs=y",
        "brood=6 honey=3 queen=maybe eggs=y",
        "brood=6 honey=3 queen=y eggs=y temper=",
        "brood=6 honey=3 queen y eggs=y",
    )
    for notes in bad:
        with pytest.raises(ValueError):
            parse_notes("H", MAY1, notes)


def test_parse_notes_ranges_inclusive():
    assert parse_notes("H", MAY1, "brood=0 honey=20 queen=y eggs=y temper=1").temper == 1
    assert parse_notes("H", MAY1, "brood=0 honey=0 queen=y eggs=y temper=5").temper == 5
    for notes in (
        "brood=21 honey=3 queen=y eggs=y",
        "brood=-1 honey=3 queen=y eggs=y",
        "brood=6 honey=3 queen=y eggs=y temper=0",
        "brood=6 honey=3 queen=y eggs=y temper=6",
    ):
        with pytest.raises(ValueError):
            parse_notes("H", MAY1, notes)


def test_mite_threshold_inclusive():
    assert needs_mite_treatment(insp(mites=3.0)) is True
    assert needs_mite_treatment(insp(mites=2.99)) is False
    assert needs_mite_treatment(insp(mites=None)) is False
    assert needs_mite_treatment(insp(mites=2.0), threshold=2.0) is True


def test_swarm_risk_thresholds():
    assert swarm_risk(insp(brood=8, honey=4)) is True
    assert swarm_risk(insp(brood=7, honey=4)) is False
    assert swarm_risk(insp(brood=8, honey=3)) is False


def test_swarm_risk_season():
    assert swarm_risk(insp(on=date(2026, 4, 1), brood=9, honey=5)) is True
    assert swarm_risk(insp(on=date(2026, 6, 30), brood=9, honey=5)) is True
    assert swarm_risk(insp(on=date(2026, 3, 31), brood=9, honey=5)) is False
    assert swarm_risk(insp(on=date(2026, 7, 1), brood=9, honey=5)) is False


def test_next_inspection_interval():
    assert next_inspection(MAY1) == date(2026, 5, 8)
    assert next_inspection(date(2026, 6, 30)) == date(2026, 7, 7)
    assert next_inspection(date(2026, 7, 1)) == date(2026, 7, 15)
    assert next_inspection(date(2026, 3, 31)) == date(2026, 4, 14)


def test_add_counts_and_sorts():
    a = Apiary()
    assert a.add(insp(on=date(2026, 5, 15))) == 1
    assert a.add(insp(hive="hive a", on=MAY1)) == 2
    assert [e.on for e in a.log["hive a"]] == [MAY1, date(2026, 5, 15)]


def test_add_same_day_rejected():
    a = Apiary()
    a.add(insp())
    with pytest.raises(ValueError):
        a.add(insp(hive="HIVE A", brood=2))
    assert len(a.log["hive a"]) == 1


def test_latest():
    a = Apiary()
    a.add(insp(on=date(2026, 5, 15), brood=9))
    a.add(insp(on=MAY1, brood=4))
    assert a.latest("Hive A").brood_frames == 9
    with pytest.raises(KeyError):
        a.latest("Hive B")


def test_possibly_queenless_needs_consecutive_checks():
    a = Apiary()
    a.add(insp(on=MAY1, queen=False, eggs=False))
    assert a.possibly_queenless("Hive A") is False
    a.add(insp(on=date(2026, 5, 8), queen=False, eggs=False))
    assert a.possibly_queenless("Hive A") is True
    a.add(insp(on=date(2026, 5, 15), queen=False, eggs=True))
    assert a.possibly_queenless("Hive A") is False


def test_possibly_queenless_queen_only_or_custom_checks():
    a = Apiary()
    a.add(insp(on=MAY1, queen=True, eggs=False))
    a.add(insp(on=date(2026, 5, 8), queen=False, eggs=False))
    assert a.possibly_queenless("Hive A") is False
    assert a.possibly_queenless("Hive A", checks=1) is True
    assert a.possibly_queenless("Unknown") is False


def test_overdue_strictly_after_due_date():
    a = Apiary()
    a.add(insp(hive="Alpha", on=MAY1))
    a.add(insp(hive="Beta", on=date(2026, 7, 1)))
    assert a.overdue(date(2026, 5, 8)) == []
    assert a.overdue(date(2026, 5, 9)) == ["alpha"]
    assert a.overdue(date(2026, 7, 16)) == ["alpha", "beta"]
    assert a.overdue(date(2026, 7, 15)) == ["alpha"]


def test_strength_ranking():
    a = Apiary()
    a.add(insp(hive="Zulu", brood=6, honey=4))
    a.add(insp(hive="Alpha", brood=5, honey=5))
    a.add(insp(hive="Mid", brood=9, honey=3))
    a.add(insp(hive="Alpha", on=date(2026, 4, 20), brood=12, honey=8))
    assert a.strength_ranking() == [("mid", 12), ("alpha", 10), ("zulu", 10)]


def test_empty_apiary():
    a = Apiary()
    assert a.strength_ranking() == []
    assert a.overdue(MAY1) == []


def test_apiaries_do_not_share_logs():
    a, b = Apiary(), Apiary()
    a.add(insp())
    assert b.log == {}
