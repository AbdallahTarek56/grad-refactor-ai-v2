"""Semantic version parsing, comparison and simple range checks."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Version:
    """A MAJOR.MINOR.PATCH version with optional pre-release identifiers.

    Build metadata is kept for display but ignored when comparing.
    """

    major: int
    minor: int
    patch: int
    prerelease: tuple[str, ...] = ()
    build: str = ""

    def __str__(self) -> str:
        text = f"{self.major}.{self.minor}.{self.patch}"
        if self.prerelease:
            text += "-" + ".".join(self.prerelease)
        if self.build:
            text += "+" + self.build
        return text

    def __lt__(self, other: "Version") -> bool:
        return compare(self, other) < 0

    def __le__(self, other: "Version") -> bool:
        return compare(self, other) <= 0

    def bump(self, part: str) -> "Version":
        """Return the next version for `part` ("major", "minor" or "patch").

        Lower parts reset to 0 and pre-release and build are dropped, except
        that bumping "patch" on a pre-release just drops the pre-release
        (1.2.3-rc.1 -> 1.2.3). Raises ValueError for any other part name.
        """
        if part == "major":
            return Version(self.major + 1, 0, 0)
        if part == "minor":
            return Version(self.major, self.minor + 1, 0)
        if part == "patch":
            if self.prerelease:
                return Version(self.major, self.minor, self.patch)
            return Version(self.major, self.minor, self.patch + 1)
        raise ValueError(f"unknown part {part!r}")


def _number(text: str, label: str) -> int:
    if not text.isdigit():
        raise ValueError(f"{label} is not a number: {text!r}")
    if len(text) > 1 and text.startswith("0"):
        raise ValueError(f"{label} has a leading zero: {text!r}")
    return int(text)


def parse_version(text: str) -> Version:
    """Parse "1.2.3", "1.2.3-beta.2" or "1.2.3-rc.1+build.5".

    Surrounding spaces and one leading "v" or "V" are allowed. Each numeric
    part must be digits without a leading zero (except "0" itself). Empty
    pre-release identifiers ("1.0.0-a..b") are rejected. Raises ValueError for
    anything that does not fit.
    """
    raw = text.strip()
    if raw[:1] in ("v", "V"):
        raw = raw[1:]
    core, _, build = raw.partition("+")
    core, dash, pre = core.partition("-")
    parts = core.split(".")
    if len(parts) != 3:
        raise ValueError(f"expected three numbers in {text!r}")
    major, minor, patch = (_number(p, name) for p, name in zip(parts, ("major", "minor", "patch")))
    prerelease: tuple[str, ...] = ()
    if dash:
        prerelease = tuple(pre.split("."))
        if any(ident == "" for ident in prerelease):
            raise ValueError(f"empty pre-release identifier in {text!r}")
    return Version(major, minor, patch, prerelease, build)


def _compare_identifiers(left: str, right: str) -> int:
    left_num, right_num = left.isdigit(), right.isdigit()
    if left_num and right_num:
        a, b = int(left), int(right)
        return (a > b) - (a < b)
    if left_num != right_num:
        return -1 if left_num else 1
    return (left > right) - (left < right)


def compare(a: Version, b: Version) -> int:
    """Return -1, 0 or 1 as `a` sorts before, equal to or after `b`.

    Numbers compare numerically. A version with a pre-release sorts before
    the same version without one. Pre-release identifiers compare left to
    right: numeric ones numerically, numeric before alphanumeric, text by
    ASCII order (case-sensitive); a shorter list that is a prefix of a longer
    one sorts first. Build metadata is ignored.
    """
    left = (a.major, a.minor, a.patch)
    right = (b.major, b.minor, b.patch)
    if left != right:
        return -1 if left < right else 1
    if not a.prerelease or not b.prerelease:
        if a.prerelease == b.prerelease:
            return 0
        return -1 if a.prerelease else 1
    for x, y in zip(a.prerelease, b.prerelease):
        result = _compare_identifiers(x, y)
        if result:
            return result
    la, lb = len(a.prerelease), len(b.prerelease)
    return (la > lb) - (la < lb)


def _upper_bound(op: str, base: Version) -> Version:
    if op == "~":
        return Version(base.major, base.minor + 1, 0)
    if base.major > 0:
        return Version(base.major + 1, 0, 0)
    if base.minor > 0:
        return Version(0, base.minor + 1, 0)
    return Version(0, 0, base.patch + 1)


def satisfies(version: Version, constraint: str) -> bool:
    """Check `version` against one constraint.

    Supported forms: "=X", ">X", ">=X", "<X", "<=X", "~X" (same major.minor,
    at least X) and "^X" (at least X and below the next major; for 0.y.z
    below the next minor; for 0.0.z below the next patch). A bare version
    means "=X". Raises ValueError for an unparsable constraint.
    """
    text = constraint.strip()
    for op in (">=", "<=", ">", "<", "=", "~", "^"):
        if text.startswith(op):
            base = parse_version(text[len(op):])
            break
    else:
        op, base = "=", parse_version(text)
    order = compare(version, base)
    if op == "=":
        return order == 0
    if op == ">":
        return order > 0
    if op == ">=":
        return order >= 0
    if op == "<":
        return order < 0
    if op == "<=":
        return order <= 0
    return order >= 0 and compare(version, _upper_bound(op, base)) < 0


def latest(texts: list[str], constraint: str | None = None, include_prerelease: bool = False) -> str | None:
    """Return the original string of the highest version that passes the filters.

    Pre-releases are skipped unless include_prerelease is True. When
    `constraint` is given only matching versions count. Unparsable entries
    are skipped. Returns None when nothing qualifies (including []).
    """
    best: tuple[Version, str] | None = None
    for text in texts:
        try:
            version = parse_version(text)
        except ValueError:
            continue
        if version.prerelease and not include_prerelease:
            continue
        if constraint is not None and not satisfies(version, constraint):
            continue
        if best is None or compare(version, best[0]) > 0:
            best = (version, text)
    return None if best is None else best[1]
