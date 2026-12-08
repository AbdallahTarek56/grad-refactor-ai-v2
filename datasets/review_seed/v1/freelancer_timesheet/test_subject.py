from datetime import date, timedelta
from decimal import Decimal

import pytest

from subject import Timesheet, parse_hhmm, round_to_quarter, split_week, week_key

MON = date(2026, 11, 30)


def D(text):
    return Decimal(text)


def full_week(sheet, monday=MON, start="08:00", end="17:00", brk=30):
    for offset in range(5):
        sheet.log(monday + timedelta(days=offset), start, end, brk)


def test_parse_hhmm_valid():
    assert parse_hhmm("09:00") == 540
    assert parse_hhmm("9:05") == 545
    assert parse_hhmm(" 23:59 ") == 1439
    assert parse_hhmm("0:00") == 0


def test_parse_hhmm_invalid():
    for bad in ("24:00", "12:60", "noon", "12", "12:5", "-1:00", "1:2:3", "12:-5"):
        with pytest.raises(ValueError):
            parse_hhmm(bad)


def test_round_to_quarter():
    assert round_to_quarter(0) == 0
    assert round_to_quarter(7) == 0
    assert round_to_quarter(8) == 15
    assert round_to_quarter(22) == 15
    assert round_to_quarter(23) == 30
    assert round_to_quarter(30) == 30
    assert round_to_quarter(487) == 480
    assert round_to_quarter(488) == 495


def test_week_key():
    assert week_key(MON) == (2026, 49)
    assert week_key(date(2026, 12, 6)) == (2026, 49)
    assert week_key(date(2026, 12, 7)) == (2026, 50)
    assert week_key(date(2027, 1, 1)) == (2026, 53)


def test_split_week():
    assert split_week(2400) == (2400, 0)
    assert split_week(2401) == (2400, 1)
    assert split_week(2399) == (2399, 0)
    assert split_week(0) == (0, 0)
    assert split_week(100, 60) == (60, 40)
    with pytest.raises(ValueError):
        split_week(-1)


def test_rate_must_be_positive():
    with pytest.raises(ValueError):
        Timesheet(D("0"))
    with pytest.raises(ValueError):
        Timesheet(D("-1"))


def test_log_returns_rounded_minutes():
    sheet = Timesheet(D("40"))
    assert sheet.log(MON, "08:00", "17:00", 30) == 510
    assert sheet.log(MON, "09:00", "09:07") == 0
    assert sheet.log(MON, "09:00", "09:08") == 15
    assert sheet.entries == [(MON, 510), (MON, 0), (MON, 15)]


def test_log_errors_leave_no_entry():
    sheet = Timesheet(D("40"))
    with pytest.raises(ValueError):
        sheet.log(MON, "09:00", "09:00")
    with pytest.raises(ValueError):
        sheet.log(MON, "10:00", "09:00")
    with pytest.raises(ValueError):
        sheet.log(MON, "09:00", "10:00", 60)
    with pytest.raises(ValueError):
        sheet.log(MON, "09:00", "10:00", -1)
    assert sheet.entries == []
    assert sheet.log(MON, "09:00", "10:00", 59) == 0


def test_week_with_overtime():
    sheet = Timesheet(D("40"))
    full_week(sheet)
    assert sheet.minutes_by_week() == {(2026, 49): 2550}
    assert sheet.pay_for_week((2026, 49)) == D("1750.00")


def test_threshold_exact_and_one_quarter_over():
    sheet = Timesheet(D("40"))
    full_week(sheet, end="16:00", brk=0)
    assert sheet.pay_for_week((2026, 49)) == D("1600.00")
    assert sheet.overtime_weeks() == []
    sheet.log(date(2026, 12, 5), "10:00", "10:15")
    assert sheet.pay_for_week((2026, 49)) == D("1615.00")
    assert sheet.overtime_weeks() == [(2026, 49)]


def test_pay_rounds_half_up():
    sheet = Timesheet(D("25.30"))
    sheet.log(MON, "09:00", "09:15")
    assert sheet.pay_for_week((2026, 49)) == D("6.33")


def test_custom_overtime_multiplier():
    sheet = Timesheet(D("40"), D("2"))
    full_week(sheet)
    assert sheet.pay_for_week((2026, 49)) == D("1800.00")


def test_unknown_week_pays_zero():
    sheet = Timesheet(D("40"))
    assert sheet.pay_for_week((2026, 1)) == D("0.00")
    assert sheet.total_pay() == D("0.00")
    assert sheet.minutes_by_week() == {}


def test_weeks_sorted_and_overtime_not_carried():
    sheet = Timesheet(D("40"))
    sheet.log(date(2026, 12, 7), "08:00", "18:00")
    full_week(sheet)
    assert list(sheet.minutes_by_week()) == [(2026, 49), (2026, 50)]
    assert sheet.minutes_by_week()[(2026, 50)] == 600
    assert sheet.pay_for_week((2026, 50)) == D("400.00")
    assert sheet.total_pay() == D("2150.00")
    assert sheet.overtime_weeks() == [(2026, 49)]


def test_sunday_and_monday_in_different_weeks():
    sheet = Timesheet(D("10"))
    sheet.log(date(2026, 12, 6), "08:00", "10:00")
    sheet.log(date(2026, 12, 7), "08:00", "09:00")
    assert sheet.minutes_by_week() == {(2026, 49): 120, (2026, 50): 60}


def test_longest_day():
    sheet = Timesheet(D("40"))
    assert sheet.longest_day() is None
    sheet.log(date(2026, 12, 2), "08:00", "12:00")
    sheet.log(MON, "08:00", "11:00")
    sheet.log(MON, "13:00", "14:00")
    assert sheet.longest_day() == (MON, 240)
    sheet.log(date(2026, 12, 3), "08:00", "13:00")
    assert sheet.longest_day() == (date(2026, 12, 3), 300)


def test_timesheets_do_not_share_entries():
    a = Timesheet(D("40"))
    b = Timesheet(D("40"))
    a.log(MON, "08:00", "09:00")
    assert b.entries == []
    assert b.overtime_multiplier == D("1.5")


def test_overtime_fraction_paid_at_multiplier():
    sheet = Timesheet(D("10"))
    full_week(sheet, end="16:00", brk=0)
    sheet.log(date(2026, 12, 5), "09:00", "09:30")
    assert sheet.minutes_by_week() == {(2026, 49): 2430}
    assert sheet.pay_for_week((2026, 49)) == D("407.50")
