"""Reserved tickets for juries, press and invited guests."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass

from festival import schedule
from festival.models import Guest, Screening

#: Share of every screening's seats held back for each kind of accredited holder.
QUOTAS = {"jury": 0.10, "press": 0.15, "guest": 0.20}


class AllocationError(ValueError):
    """Raised for a ticket request that can never be met."""


@dataclass(frozen=True)
class Ticket:
    """Seats issued to one holder for one screening."""

    screening_id: str
    guest_id: str
    role: str
    seats: int


def quota_for(screening: Screening, role: str) -> int:
    """Seats of a screening reserved for one role, rounded down."""
    if role not in QUOTAS:
        raise AllocationError(f"no quota for role {role!r}")
    return int(screening.venue.capacity * QUOTAS[role])


class TicketOffice:
    """Issues reserved seats and keeps a waiting list per screening."""

    def __init__(self, programme: schedule.Schedule | None = None) -> None:
        self.programme = programme if programme is not None else schedule.Schedule()
        self.tickets: list[Ticket] = []
        self.waitlist: dict[str, list[tuple[Guest, int]]] = {}

    def issued(self, screening_id: str, role: str | None = None) -> int:
        """Seats already issued for a screening, for one role or for all roles."""
        return sum(
            t.seats
            for t in self.tickets
            if t.screening_id == screening_id and (role is None or t.role == role)
        )

    def free_in_quota(self, screening_id: str, role: str) -> int:
        """Reserved seats of one role that have not been issued yet."""
        screening = self.programme.get(screening_id)
        return quota_for(screening, role) - self.issued(screening_id, role)

    def public_seats(self, screening_id: str) -> int:
        """Seats on public sale: the capacity less every reserved quota."""
        screening = self.programme.get(screening_id)
        reserved = sum(quota_for(screening, role) for role in QUOTAS)
        return screening.venue.capacity - reserved

    def request(self, guest: Guest, screening_id: str, seats: int = 1) -> Ticket | None:
        """Issue seats from the quota of the guest's role.

        Jurors always receive exactly one seat. When the quota cannot cover
        the request, the guest joins the end of the screening's waiting list
        and None is returned.
        """
        if guest.role == "jury":
            seats = 1
        if seats < 1:
            raise AllocationError("at least one seat must be requested")
        if seats > self.free_in_quota(screening_id, guest.role):
            self.waitlist.setdefault(screening_id, []).append((guest, seats))
            return None
        ticket = Ticket(screening_id, guest.guest_id, guest.role, seats)
        self.tickets.append(ticket)
        return ticket

    def cancel(self, screening_id: str, guest_id: str) -> int:
        """Give back a holder's seats and pass them on to the waiting list.

        Returns the number of seats given back.
        """
        kept: list[Ticket] = []
        returned = 0
        for ticket in self.tickets:
            if ticket.screening_id == screening_id and ticket.guest_id == guest_id:
                returned += ticket.seats
            else:
                kept.append(ticket)
        self.tickets = kept
        if returned:
            self._serve_waitlist(screening_id)
        return returned

    def _serve_waitlist(self, screening_id: str) -> None:
        """Offer free seats to waiting guests in the order they asked.

        A guest whose request still does not fit stays on the list; a later
        guest with a smaller request may be served before them.
        """
        waiting = self.waitlist.get(screening_id, [])
        for entry in list(waiting):
            guest, seats = entry
            if seats <= self.free_in_quota(screening_id, guest.role):
                self.tickets.append(Ticket(screening_id, guest.guest_id, guest.role, seats))
                waiting.remove(entry)

    def holders(self, screening_id: str) -> list[str]:
        """Ids of the guests holding seats for a screening, in issue order."""
        return [t.guest_id for t in self.tickets if t.screening_id == screening_id]


def book_jury(
    office: TicketOffice,
    jurors: Sequence[Guest],
    screening_ids: Sequence[str],
    waitlisted: list[str] | None = None,
) -> list[str]:
    """Book every juror into each of the given screenings.

    Returns ``"<guest_id>@<screening_id>"`` for every booking that ended on a
    waiting list. Pass ``waitlisted`` to add to a list you already keep.
    """
    if waitlisted is None:
        waitlisted = []
    for screening_id in screening_ids:
        for juror in jurors:
            ticket = office.request(juror, screening_id)
            if ticket is None:
                waitlisted.append(f"{juror.guest_id}@{screening_id}")
    return waitlisted
