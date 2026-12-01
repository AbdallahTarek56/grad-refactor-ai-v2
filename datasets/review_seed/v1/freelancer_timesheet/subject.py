"""Freelancer timesheet: clocked entries, quarter-hour rounding and weekly overtime.

Time is kept in whole minutes. Weeks are ISO weeks (Monday to Sunday),
identified by (ISO year, ISO week number). Minutes above the weekly
threshold in one week are paid at the overtime multiplier.
"""

from __future__ import annotations

from datetime import date
from decimal import ROUND_HALF_UP, Decimal

WEEKLY_THRESHOLD_MINUTES = 40 * 60
DEFAULT_OVERTIME_MULTIPLIER = Decimal("1.5")


def parse_hhmm(text: str) -> int:
    """Return minutes after midnight for 'H:MM' or 'HH:MM' (00:00 to 23:59).

    Surrounding spaces are ignored. Anything else, including '24:00' and
    minutes above 59, raises ValueError.
    """
    parts = text.strip().split(":")
    if len(parts) != 2 or not all(p.isdigit() for p in parts) or len(parts[1]) != 2:
        raise ValueError(f"bad time {text!r}")
    hours, minutes = int(parts[0]), int(parts[1])
    if hours > 23 or minutes > 59:
        raise ValueError(f"bad time {text!r}")
    return hours * 60 + minutes


def round_to_quarter(minutes: int) -> int:
    """Round minutes to the nearest multiple of 15.

    A remainder of 0-7 rounds down and 8-14 rounds up (so 7 -> 0, 8 -> 15).
    """
    remainder = minutes % 15
    if remainder >= 8:
        return minutes + 15 - remainder
    return minutes - remainder


def week_key(day: date) -> tuple[int, int]:
    """Return (ISO year, ISO week) of day; 2027-01-01 belongs to (2026, 53)."""
    iso = day.isocalendar()
    return iso[0], iso[1]


def split_week(minutes: int, threshold: int = WEEKLY_THRESHOLD_MINUTES) -> tuple[int, int]:
    """Return (regular, overtime) minutes; regular is at most threshold.

    Exactly threshold minutes has no overtime. Negative minutes raise ValueError.
    """
    if minutes < 0:
        raise ValueError("minutes cannot be negative")
    regular = min(minutes, threshold)
    return regular, minutes - regular


class Timesheet:
    """Logged work for one freelancer at a fixed hourly rate."""

    def __init__(self, hourly_rate: Decimal, overtime_multiplier: Decimal | None = None) -> None:
        if hourly_rate <= 0:
            raise ValueError("rate must be positive")
        self.hourly_rate = hourly_rate
        self.overtime_multiplier = (
            DEFAULT_OVERTIME_MULTIPLIER if overtime_multiplier is None else overtime_multiplier
        )
        self.entries: list[tuple[date, int]] = []

    def log(self, day: date, start: str, end: str, break_minutes: int = 0) -> int:
        """Record work on day from start to end (same day) and return the minutes counted.

        end must be later than start; break_minutes must be >= 0 and shorter
        than the span, otherwise ValueError. The worked minutes (span minus
        break) are rounded with round_to_quarter before being stored.
        """
        first, last = parse_hhmm(start), parse_hhmm(end)
        if last <= first:
            raise ValueError("end must be after start")
        span = last - first
        if break_minutes < 0 or break_minutes >= span:
            raise ValueError("break must be between 0 and the span")
        worked = round_to_quarter(span - break_minutes)
        self.entries.append((day, worked))
        return worked

    def minutes_by_week(self) -> dict[tuple[int, int], int]:
        """Return total minutes per week_key, sorted by week; {} when nothing is logged."""
        weeks: dict[tuple[int, int], int] = {}
        for day, minutes in self.entries:
            key = week_key(day)
            weeks[key] = weeks.get(key, 0) + minutes
        return dict(sorted(weeks.items()))

    def pay_for_week(self, key: tuple[int, int]) -> Decimal:
        """Return the pay for one week, rounded half up to cents.

        Regular hours are paid at the hourly rate and overtime hours at rate
        times the overtime multiplier. A week without entries pays 0.00.
        """
        minutes = self.minutes_by_week().get(key, 0)
        regular, overtime = split_week(minutes)
        weighted_minutes = regular + overtime * self.overtime_multiplier
        amount = weighted_minutes * self.hourly_rate / 60
        return amount.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)

    def total_pay(self) -> Decimal:
        """Return the sum of pay_for_week over every week with entries."""
        total = Decimal("0.00")
        for key in self.minutes_by_week():
            total += self.pay_for_week(key)
        return total

    def overtime_weeks(self) -> list[tuple[int, int]]:
        """Return the week keys (sorted) whose total is strictly above the threshold."""
        return [key for key, minutes in self.minutes_by_week().items() if minutes > WEEKLY_THRESHOLD_MINUTES]

    def longest_day(self) -> tuple[date, int] | None:
        """Return (day, total minutes) of the day with the most minutes.

        Entries on the same day are added together. The earliest day wins a
        tie. Returns None when nothing is logged.
        """
        per_day: dict[date, int] = {}
        for day, minutes in self.entries:
            per_day[day] = per_day.get(day, 0) + minutes
        best: tuple[date, int] | None = None
        for day in sorted(per_day):
            if best is None or per_day[day] > best[1]:
                best = (day, per_day[day])
        return best
