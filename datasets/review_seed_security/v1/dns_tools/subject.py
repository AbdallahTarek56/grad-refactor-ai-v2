"""Network diagnostics desk: dig, ping and traceroute for the support team.

Rules of the application:
- Only the tools in ALLOWED_TOOLS can be run and only record types in
  ALLOWED_RECORD_TYPES can be queried with dig.
- Every target must be a valid hostname (labels of letters, digits and inner dashes,
  at most MAX_HOSTNAME characters) or an IP address. A leading dash is never accepted,
  so a target can not turn into a command-line option.
- Commands are argument lists handed to an injected runner (subprocess.run in
  production) with a TIMEOUT_SECONDS timeout; no shell is involved. The audit log keeps
  each command as a shell-quoted line (shlex.join) for copy and paste.
- traceroute is noisy and slow, so only members of the netops group may run it.
- A batch of checks can be posted as JSON: a list of at most MAX_BATCH objects
  {"tool": ..., "host": ...}; it is parsed with json.loads only.
"""

from __future__ import annotations

import ipaddress
import json
import re
import shlex
import subprocess
from dataclasses import dataclass
from typing import Any, Callable

ALLOWED_TOOLS = ("dig", "ping", "traceroute")
ALLOWED_RECORD_TYPES = frozenset({"A", "AAAA", "CNAME", "MX", "NS", "SOA", "TXT"})
MAX_HOSTNAME = 253
MAX_PING_COUNT = 10
MAX_HOPS = 30
MAX_BATCH = 20
TIMEOUT_SECONDS = 30
LABEL = re.compile(r"^[a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?$")


def validate_host(host: str) -> str:
    """Return the target in canonical form: an IP address as str(ip_address), a hostname
    lower-cased without a trailing dot.

    Raises ValueError for an empty target, one longer than MAX_HOSTNAME, or a label that
    is not 1-63 letters, digits and inner dashes.
    """
    if not host or len(host) > MAX_HOSTNAME:
        raise ValueError("target must be 1 to 253 characters")
    try:
        return str(ipaddress.ip_address(host))
    except ValueError:
        pass
    name = host.lower().removesuffix(".")
    if not all(LABEL.match(label) for label in name.split(".")):
        raise ValueError(f"{host!r} is not a valid hostname")
    return name


def command_line(args: list[str]) -> str:
    """Return the argument list as one shell-quoted line, as stored in the audit log."""
    return shlex.join(args)


@dataclass
class Check:
    user: str
    tool: str
    target: str
    output: str


class Diagnostics:
    """Runs diagnostics for support staff and keeps an audit log."""

    def __init__(self, netops: tuple[str, ...] = (), runner: Callable[..., Any] = subprocess.run) -> None:
        self.netops = set(netops)
        self.runner = runner
        self.audit: list[tuple[str, str]] = []

    def _record(self, user: str, tool: str, target: str, result: Any) -> Check:
        self.audit.append((user, command_line(result.args)))
        return Check(user, tool, target, result.stdout)

    def dig(self, user: str, host: str, record_type: str = "A") -> Check:
        """Look up DNS records with `dig +short <host> <type>`.

        Raises ValueError for a record type outside ALLOWED_RECORD_TYPES or an invalid host.
        """
        record_type = record_type.upper()
        if record_type not in ALLOWED_RECORD_TYPES:
            raise ValueError(f"record type {record_type!r} is not allowed")
        target = validate_host(host)
        result = self.runner(["dig", "+short", target, record_type], capture_output=True, text=True, timeout=TIMEOUT_SECONDS)
        return self._record(user, "dig", target, result)

    def ping(self, user: str, host: str, count: int = 4) -> Check:
        """Ping a host count times with `ping -c <count> <host>`.

        Raises ValueError when count is outside 1..MAX_PING_COUNT or the host is invalid.
        """
        if not 1 <= count <= MAX_PING_COUNT:
            raise ValueError(f"count must be between 1 and {MAX_PING_COUNT}")
        target = validate_host(host)
        result = self.runner(["ping", "-c", str(count), target], capture_output=True, text=True, timeout=TIMEOUT_SECONDS)
        return self._record(user, "ping", target, result)

    def traceroute(self, user: str, host: str, max_hops: int = MAX_HOPS) -> Check:
        """Trace the route with `traceroute -m <hops> <host>`; netops members only.

        Raises PermissionError for other users and ValueError for hops outside 1..MAX_HOPS
        or an invalid host.
        """
        if user not in self.netops:
            raise PermissionError("only netops can run traceroute")
        if not 1 <= max_hops <= MAX_HOPS:
            raise ValueError(f"max_hops must be between 1 and {MAX_HOPS}")
        target = validate_host(host)
        result = self.runner(["traceroute", "-m", str(max_hops), target], capture_output=True, text=True, timeout=TIMEOUT_SECONDS)
        return self._record(user, "traceroute", target, result)

    def run(self, user: str, tool: str, host: str) -> Check:
        """Run one tool from ALLOWED_TOOLS with its default options (ValueError otherwise)."""
        if tool not in ALLOWED_TOOLS:
            raise ValueError(f"tool {tool!r} is not allowed")
        return getattr(self, tool)(user, host)

    def run_batch(self, user: str, payload: str) -> list[Check]:
        """Parse a JSON list of {"tool", "host"} objects and run them in order.

        Raises ValueError for text that is not JSON, a value that is not a list of
        objects with string "tool" and "host", or more than MAX_BATCH entries, and
        PermissionError for traceroute by a non-netops user. Every entry is checked
        before anything runs.
        """
        try:
            entries = json.loads(payload)
        except json.JSONDecodeError as error:
            raise ValueError("batch is not valid JSON") from error
        if not isinstance(entries, list) or len(entries) > MAX_BATCH:
            raise ValueError(f"batch must be a list of at most {MAX_BATCH} checks")
        jobs = []
        for entry in entries:
            if not isinstance(entry, dict) or not isinstance(entry.get("tool"), str) or not isinstance(entry.get("host"), str):
                raise ValueError("each check needs a string tool and host")
            if entry["tool"] not in ALLOWED_TOOLS:
                raise ValueError(f"tool {entry['tool']!r} is not allowed")
            jobs.append((entry["tool"], validate_host(entry["host"])))
        if any(tool == "traceroute" for tool, _ in jobs) and user not in self.netops:
            raise PermissionError("only netops can run traceroute")
        return [self.run(user, tool, host) for tool, host in jobs]
