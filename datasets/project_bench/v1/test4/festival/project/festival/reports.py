"""Printable reports for the festival office."""

from __future__ import annotations

from collections.abc import Sequence

from festival.models import Guest
from festival.schedule import Schedule
from festival.tickets import TicketOffice
from festival.voting import Tally

#: The press office opens at this hour; earlier screenings are not offered.
PRESS_OFFICE_OPENS = 9


def press_availability(
    programme: Schedule, office: TicketOffice, sections: set[str]
) -> dict[str, dict[str, list[str]]]:
    """Screenings that still have press seats, grouped by day and then venue.

    Only films from the given sections are listed, and only screenings that
    start once the press office is open. Each entry reads ``"HH:MM Title (n)"``
    where n is the number of press seats left.
    """
    grid: dict[str, dict[str, list[str]]] = {}
    for day in programme.days():
        for screening in programme.for_day(day):
            if screening.film.section in sections:
                if screening.start.hour >= PRESS_OFFICE_OPENS:
                    free = office.free_in_quota(screening.screening_id, "press")
                    if free > 0:
                        rows = grid.setdefault(day, {}).setdefault(screening.venue.name, [])
                        rows.append(f"{screening.start:%H:%M} {screening.film.title} ({free})")
    return grid


def award_report(tallies: Sequence[Tally], titles: dict[str, str]) -> str:
    """Standings of every award as text; the winner is starred once final."""
    lines: list[str] = []
    for tally in tallies:
        lines.append(tally.award.name)
        final = tally.closed and tally.has_quorum()
        for place, (film_id, points) in enumerate(tally.standings(), start=1):
            marker = "*" if final and place == 1 else " "
            lines.append(f"{marker}{place}. {titles.get(film_id, film_id)} - {points} pts")
        lines.append("")
    return "\n".join(lines).rstrip() + "\n"


def jury_gaps(
    office: TicketOffice, jurors: Sequence[Guest], screening_ids: Sequence[str]
) -> dict[str, list[str]]:
    """For each juror, the listed screenings they do not hold a seat for yet."""
    gaps: dict[str, list[str]] = {}
    for juror in jurors:
        missing = [sid for sid in screening_ids if juror.guest_id not in office.holders(sid)]
        if missing:
            gaps[juror.guest_id] = missing
    return gaps
