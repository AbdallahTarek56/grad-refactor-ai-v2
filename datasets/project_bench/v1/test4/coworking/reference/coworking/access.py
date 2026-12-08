"""Door passes and the check the door reader makes when a pass is scanned."""

from __future__ import annotations

import secrets
import string
from dataclasses import dataclass
from datetime import date, datetime, time

from coworking.members import MemberDirectory
from coworking.plans import get_plan

CODE_ALPHABET = string.ascii_uppercase + string.digits
CODE_LENGTH = 10


@dataclass(frozen=True)
class AccessPass:
    """A door pass, valid from ``valid_from`` to ``valid_until`` inclusive."""

    code: str
    member_id: str
    valid_from: date
    valid_until: date


class PassOffice:
    """Issues and revokes door passes and answers the door reader."""

    def __init__(self, members: MemberDirectory) -> None:
        self._members = members
        self._passes: dict[str, AccessPass] = {}

    def issue(self, member_id: str, valid_from: date, valid_until: date) -> AccessPass:
        """Issue a pass for an active member.

        The code is what the reader scans; it is printed on the member's key fob.
        """
        if not self._members.get(member_id).active:
            raise ValueError(f"member {member_id} is not active")
        if valid_until < valid_from:
            raise ValueError("a pass cannot end before it starts")
        code = "".join(secrets.choice(CODE_ALPHABET) for _ in range(CODE_LENGTH))
        access_pass = AccessPass(code, member_id, valid_from, valid_until)
        self._passes[code] = access_pass
        return access_pass

    def revoke(self, code: str) -> None:
        """Withdraw a pass, for example when a fob is lost."""
        self._passes.pop(code, None)

    def passes_of(self, member_id: str) -> list[AccessPass]:
        """Passes issued to a member that have not been revoked."""
        return [p for p in self._passes.values() if p.member_id == member_id]

    def admits(self, code: str, at: datetime) -> bool:
        """Return True when the door should open for this code at ``at``.

        The pass must exist and cover the day and its member must be active. Inside
        opening hours, 07:00 to 22:00, that is enough; outside them only members on
        a round-the-clock plan get in.
        """
        access_pass = self._passes.get(code)
        if access_pass is None:
            return False
        if not access_pass.valid_from <= at.date() <= access_pass.valid_until:
            return False
        member = self._members.get(access_pass.member_id)
        if not member.active:
            return False
        if time(7, 0) <= at.time() < time(22, 0):
            return True
        return get_plan(member.plan_code).round_the_clock
