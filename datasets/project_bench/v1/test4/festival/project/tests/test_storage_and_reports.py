from datetime import datetime

import pytest

from festival.models import Film, Guest, Screening, Venue
from festival.reports import award_report, jury_gaps, press_availability
from festival.schedule import Schedule
from festival.storage import load_programme, save_programme
from festival.tickets import TicketOffice
from festival.voting import Award, Tally

HALL = Venue("v1", "Hall", 100)
ROOF = Venue("v2", "Rooftop", 40, changeover_minutes=30)
SALT = Film("f1", "Salt Road", "L. Haddad", 90)
KITES = Film("f2", "Kites", "R. Lin", 80, section="shorts")


def sample_programme() -> Schedule:
    programme = Schedule()
    programme.add(Screening("s1", SALT, HALL, datetime(2026, 5, 12, 8, 30)))
    programme.add(Screening("s2", SALT, ROOF, datetime(2026, 5, 12, 21)))
    programme.add(Screening("s3", KITES, HALL, datetime(2026, 5, 13, 14)))
    return programme


def test_programme_round_trip(tmp_path):
    path = tmp_path / "programme.json"
    save_programme(path, sample_programme())
    loaded = load_programme(path)
    assert [s.screening_id for s in loaded] == ["s1", "s2", "s3"]
    assert loaded.get("s2").venue == ROOF
    assert loaded.get("s3").film == KITES


def test_broken_file_raises(tmp_path):
    path = tmp_path / "programme.json"
    path.write_text("{not json", encoding="utf-8")
    with pytest.raises(ValueError):
        load_programme(path)


def test_press_availability_skips_early_and_full_screenings():
    programme = sample_programme()
    office = TicketOffice(programme)
    grid = press_availability(programme, office, {"competition", "shorts"})
    assert grid == {
        "2026-05-12": {"Rooftop": ["21:00 Salt Road (6)"]},
        "2026-05-13": {"Hall": ["14:00 Kites (15)"]},
    }
    office.request(Guest("p1", "Tom", "press"), "s2", seats=6)
    assert "2026-05-12" not in press_availability(programme, office, {"competition"})


def test_award_report_stars_final_winner():
    award = Award("gold", "Golden Reel", frozenset({"j1", "j2"}), ("f1", "f2"))
    tally = Tally(award)
    tally.submit(Guest("j1", "Ines", "jury"), ["f2", "f1"])
    tally.submit(Guest("j2", "Pavel", "jury"), ["f2"])
    tally.close()
    text = award_report([tally], {"f1": "Salt Road", "f2": "Kites"})
    assert text == "Golden Reel\n*1. Kites - 6 pts\n 2. Salt Road - 2 pts\n"


def test_jury_gaps_lists_missing_screenings():
    programme = sample_programme()
    office = TicketOffice(programme)
    juror = Guest("j1", "Ines", "jury")
    office.request(juror, "s1")
    assert jury_gaps(office, [juror], ["s1", "s3"]) == {"j1": ["s3"]}
