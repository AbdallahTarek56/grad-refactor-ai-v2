"""Darts 501: dart notation, double-out busting rules and checkout suggestions."""

from __future__ import annotations

BOGEY_NUMBERS = frozenset({159, 162, 163, 165, 166, 168, 169})
MAX_CHECKOUT = 170
_KIND_ORDER = {3: 0, 1: 1, 2: 2}


def parse_dart(text: str) -> tuple[int, int]:
    """Parse a dart such as "T20", "d16", "S5", "5", "BULL" or "MISS".

    Returns (multiplier, segment). Case and surrounding whitespace are
    ignored. "BULL" and "D25" are (2, 25); "25", "S25" and "OUTER" are
    (1, 25); "MISS" and "0" are (0, 0). Plain numbers and "S" mean single,
    "D" double and "T" treble on segments 1-20. Raises ValueError for
    anything else, including "T25".
    """
    code = text.strip().upper()
    if code in ("BULL", "D25"):
        return 2, 25
    if code in ("25", "S25", "OUTER"):
        return 1, 25
    if code in ("MISS", "0"):
        return 0, 0
    multiplier = 1
    if code[:1] in ("S", "D", "T"):
        multiplier = {"S": 1, "D": 2, "T": 3}[code[0]]
        code = code[1:]
    if not code.isdigit() or not 1 <= int(code) <= 20:
        raise ValueError(f"not a dart: {text!r}")
    return multiplier, int(code)


def dart_score(text: str) -> int:
    """Return the points of one dart (multiplier times segment)."""
    multiplier, segment = parse_dart(text)
    return multiplier * segment


def can_checkout(remaining: int) -> bool:
    """True if `remaining` can be finished in one visit of 3 darts, ending on a double.

    That is 2 to 170 inclusive, except the bogey numbers 159, 162, 163,
    165, 166, 168 and 169.
    """
    return 2 <= remaining <= MAX_CHECKOUT and remaining not in BOGEY_NUMBERS


def _code(multiplier: int, segment: int) -> str:
    if segment == 25:
        return "BULL" if multiplier == 2 else "25"
    return {1: "S", 2: "D", 3: "T"}[multiplier] + str(segment)


def _setups() -> list[tuple[int, str]]:
    darts = [(m, s) for s in range(1, 21) for m in (1, 2, 3)] + [(1, 25), (2, 25)]
    darts.sort(key=lambda d: (-d[0] * d[1], _KIND_ORDER[d[0]], -d[1]))
    return [(m * s, _code(m, s)) for m, s in darts]


def _finishes() -> list[tuple[int, str]]:
    return [(2 * s, f"D{s}") for s in range(20, 0, -1)] + [(50, "BULL")]


def suggest_checkout(remaining: int) -> list[str] | None:
    """Suggest the darts for a finish in as few darts as possible.

    A one-dart finish is tried first, then two darts, then three. Finishing
    doubles are tried in the order D20, D19, ..., D1, BULL; for each, the
    setup darts are the highest scoring that fit, preferring treble over
    single over double for equal points. Returns None when can_checkout()
    is False.
    """
    if not can_checkout(remaining):
        return None
    setups = _setups()
    best_for_value: dict[int, str] = {}
    for value, code in setups:
        best_for_value.setdefault(value, code)
    for value, code in _finishes():
        if value == remaining:
            return [code]
    for value, code in _finishes():
        setup = best_for_value.get(remaining - value)
        if setup is not None:
            return [setup, code]
    for value, code in _finishes():
        need = remaining - value
        for first_value, first_code in setups:
            second = best_for_value.get(need - first_value)
            if second is not None:
                return [first_code, second, code]
    return None


class Leg:
    """One leg counting down from `start`; double-out unless disabled."""

    def __init__(self, start: int = 501, double_out: bool = True) -> None:
        if start < 2:
            raise ValueError("start must be at least 2")
        self.start = start
        self.double_out = double_out
        self.remaining = start
        self.visits: list[int] = []
        self.darts_thrown = 0
        self.finished = False

    def throw_visit(self, darts: list[str]) -> int:
        """Score a visit of 1 to 3 darts and return the remaining score.

        Darts are applied in order. With double-out, a dart busts when it
        takes the score below 0, to exactly 1, or to 0 with a non-double
        (without double-out only below 0 busts). On a bust the score goes
        back to its value before the visit, the visit is recorded as 0
        points, darts up to and including the busting one are counted and
        later darts are ignored. Reaching 0 legally finishes the leg.
        Raises ValueError (changing nothing) for 0 or more than 3 darts, a
        dart after the finishing dart, or a visit after the leg finished.
        """
        if self.finished:
            raise ValueError("leg is already finished")
        if not 1 <= len(darts) <= 3:
            raise ValueError("a visit is 1 to 3 darts")
        score = self.remaining
        for number, dart in enumerate(darts, start=1):
            multiplier, segment = parse_dart(dart)
            score -= multiplier * segment
            bust = score < 0
            if self.double_out:
                bust = bust or score == 1 or (score == 0 and multiplier != 2)
            if bust:
                self.visits.append(0)
                self.darts_thrown += number
                return self.remaining
            if score == 0:
                if number != len(darts):
                    raise ValueError("darts thrown after the finish")
                self.finished = True
                break
        self.visits.append(self.remaining - score)
        self.darts_thrown += len(darts)
        self.remaining = score
        return score

    def three_dart_average(self) -> float:
        """Points scored per three darts, rounded to 2 decimals; 0.0 before any dart."""
        if self.darts_thrown == 0:
            return 0.0
        return round((self.start - self.remaining) / self.darts_thrown * 3, 2)
