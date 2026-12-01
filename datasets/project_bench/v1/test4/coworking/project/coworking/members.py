"""Members of the space and the directory that holds them."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date

from coworking.invoices import InvoiceBook, InvoiceLine
from coworking.plans import first_month_charge, get_plan


@dataclass
class Member:
    """A person with a membership plan."""

    id: str
    name: str
    email: str
    plan_code: str
    joined: date
    active: bool = True


class MemberDirectory:
    """Every member, active or not, keyed by member id."""

    def __init__(self) -> None:
        self._members: dict[str, Member] = {}

    def join(self, member: Member, invoices: InvoiceBook) -> None:
        """Add a new member and bill the first, prorated month of their plan."""
        if member.id in self._members:
            raise ValueError(f"member {member.id} already exists")
        if "@" not in member.email:
            raise ValueError(f"invalid email address {member.email!r}")
        plan = get_plan(member.plan_code)
        self._members[member.id] = member
        line = InvoiceLine(f"{plan.name} membership", first_month_charge(plan, member.joined))
        invoices.create(member.id, member.joined, [line])

    def get(self, member_id: str) -> Member:
        """Return the member with this id."""
        try:
            return self._members[member_id]
        except KeyError:
            raise KeyError(f"unknown member {member_id}") from None

    def change_plan(self, member_id: str, plan_code: str) -> None:
        """Move a member to another plan from their next billing month."""
        get_plan(plan_code)
        self.get(member_id).plan_code = plan_code

    def deactivate(self, member_id: str) -> None:
        """End a membership; the member keeps their history but loses access."""
        self.get(member_id).active = False

    def active(self) -> list[Member]:
        """Active members, sorted by name."""
        return sorted((m for m in self._members.values() if m.active), key=lambda m: m.name)

    def in_good_standing(self, member_id: str, invoices: InvoiceBook, today: date) -> bool:
        """A member may book rooms only while active and with no overdue invoice."""
        member = self.get(member_id)
        return member.active and not invoices.overdue(member_id, today)
