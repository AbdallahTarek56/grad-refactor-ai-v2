"""Team invitations: signed invite links, expiry, and a safe redirect after accepting.

Team members are "owner", "admin" or "member". Owners and admins may invite;
only owners may invite someone as admin. An invite is for one email and one
role. Its link token is "<invite id>.<signature>": the id comes from
secrets.token_urlsafe and the signature is an HMAC-SHA256 of the id, team
and email under the server key. Invites expire INVITE_TTL after creation
(still valid at that moment), can be used once, and a team has at most
MAX_PENDING open invites. Only the invited email can accept. After accepting
the user goes to the requested next URL when it is a relative path or an
https URL on ALLOWED_HOSTS, otherwise to DEFAULT_REDIRECT.
"""

from __future__ import annotations

import hashlib
import hmac
import secrets
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from urllib.parse import urlsplit

INVITE_ID_BYTES = 12
SIGNATURE_CHARS = 32
INVITE_TTL = timedelta(hours=72)
MAX_PENDING = 20
MIN_KEY_BYTES = 16
INVITE_ROLES = ("member", "admin")
DEFAULT_REDIRECT = "/teams"
ALLOWED_HOSTS = frozenset({"app.example.com", "teams.example.com"})
ALLOWED_SCHEMES = frozenset({"https"})


def safe_redirect(url: str) -> str:
    """Return url when it is a same-site path or an https URL on ALLOWED_HOSTS, else DEFAULT_REDIRECT.

    Protocol-relative URLs ("//host"), backslashes and other schemes such as
    javascript: are never kept.
    """
    if not url or "\\" in url:
        return DEFAULT_REDIRECT
    parts = urlsplit(url)
    if parts.scheme and parts.scheme not in ALLOWED_SCHEMES:
        return DEFAULT_REDIRECT
    if parts.netloc and parts.netloc not in ALLOWED_HOSTS:
        return DEFAULT_REDIRECT
    if not parts.netloc and (not url.startswith("/") or url.startswith("//")):
        return DEFAULT_REDIRECT
    return url


def normalize_email(email: str) -> str:
    """Return email stripped and lower-cased; ValueError when it has no '@' with text on both sides."""
    cleaned = email.strip().lower()
    local, _, domain = cleaned.partition("@")
    if not local or not domain:
        raise ValueError(f"invalid email {email!r}")
    return cleaned


@dataclass
class Invite:
    invite_id: str
    team: str
    email: str
    role: str
    expires_at: datetime
    used: bool = False


@dataclass
class Team:
    name: str
    members: dict[str, str] = field(default_factory=dict)


class InviteService:
    """Teams, their members and pending invites, signed with one server key."""

    def __init__(self, secret_key: bytes) -> None:
        if len(secret_key) < MIN_KEY_BYTES:
            raise ValueError(f"secret key needs at least {MIN_KEY_BYTES} bytes")
        self.secret_key = secret_key
        self.teams: dict[str, Team] = {}
        self.invites: dict[str, Invite] = {}

    def create_team(self, name: str, owner_email: str) -> Team:
        """Create a team with owner_email as its owner; ValueError if the name is taken or empty."""
        if not name.strip() or name in self.teams:
            raise ValueError(f"team name {name!r} is empty or taken")
        team = Team(name, {normalize_email(owner_email): "owner"})
        self.teams[name] = team
        return team

    def _sign(self, invite: Invite) -> str:
        message = f"{invite.invite_id}|{invite.team}|{invite.email}".encode()
        return hmac.new(self.secret_key, message, hashlib.sha256).hexdigest()[:SIGNATURE_CHARS]

    def _manager_of(self, team_name: str, user: str) -> Team:
        team = self.teams[team_name]
        if team.members.get(normalize_email(user)) not in ("owner", "admin"):
            raise PermissionError("only team owners and admins manage invites")
        return team

    def pending(self, team_name: str, now: datetime) -> list[Invite]:
        """Return the unused, unexpired invites of a team, oldest expiry first."""
        live = [i for i in self.invites.values() if i.team == team_name and not i.used]
        return sorted((i for i in live if now <= i.expires_at), key=lambda i: i.expires_at)

    def invite(self, team_name: str, inviter: str, email: str, role: str, now: datetime) -> str:
        """Create an invite and return its link token "<id>.<signature>".

        Raises KeyError for an unknown team, PermissionError when inviter is
        not an owner or admin of it or a non-owner invites an admin, and
        ValueError for an unknown role, an invalid email, someone already in
        the team, or when MAX_PENDING invites are open.
        """
        team = self._manager_of(team_name, inviter)
        if role not in INVITE_ROLES:
            raise ValueError(f"cannot invite as {role!r}")
        if role == "admin" and team.members[normalize_email(inviter)] != "owner":
            raise PermissionError("only owners can invite admins")
        address = normalize_email(email)
        if address in team.members:
            raise ValueError(f"{address} is already in the team")
        if len(self.pending(team_name, now)) >= MAX_PENDING:
            raise ValueError("too many open invites")
        invite_id = secrets.token_urlsafe(INVITE_ID_BYTES)
        invite = Invite(invite_id, team_name, address, role, now + INVITE_TTL)
        self.invites[invite_id] = invite
        return f"{invite_id}.{self._sign(invite)}"

    def accept(self, token: str, email: str, now: datetime, next_url: str = "") -> str:
        """Add email to the invite's team and return where to send the user next.

        Raises ValueError for a malformed or forged token, an unknown, used or
        expired invite, and PermissionError when email is not the invited one.
        The returned URL is safe_redirect(next_url).
        """
        invite_id, _, signature = token.partition(".")
        invite = self.invites.get(invite_id)
        if invite is None or not hmac.compare_digest(self._sign(invite), signature):
            raise ValueError("invalid invite link")
        if invite.used or now > invite.expires_at:
            raise ValueError("invite was already used or has expired")
        if normalize_email(email) != invite.email:
            raise PermissionError("this invite was sent to another email")
        invite.used = True
        self.teams[invite.team].members[invite.email] = invite.role
        return safe_redirect(next_url)

    def revoke(self, team_name: str, user: str, invite_id: str) -> None:
        """Delete a pending invite of a team.

        Raises KeyError for an unknown team or invite (or one of another team)
        and PermissionError when user is not an owner or admin of the team.
        """
        self._manager_of(team_name, user)
        invite = self.invites.get(invite_id)
        if invite is None or invite.team != team_name:
            raise KeyError(invite_id)
        del self.invites[invite_id]
