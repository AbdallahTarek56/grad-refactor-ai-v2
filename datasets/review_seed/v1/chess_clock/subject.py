"""Chess clock with a Fischer increment or a simple (US) delay.

All times are integer milliseconds. The caller drives the clock: every
press() receives how long the player thought, so no wall clock is read.
"""

from __future__ import annotations

from dataclasses import dataclass, field

WHITE = "white"
BLACK = "black"
COLOURS = (WHITE, BLACK)


class ClockError(Exception):
    """Raised when the clock is used after a flag has fallen."""


def other(colour: str) -> str:
    """Return the opposing colour.

    Only the exact lowercase strings "white" and "black" are accepted;
    anything else raises ValueError.
    """
    if colour == WHITE:
        return BLACK
    if colour == BLACK:
        return WHITE
    raise ValueError(f"unknown colour: {colour!r}")


def parse_time_control(text: str) -> tuple[int, int]:
    """Parse a time control such as "5+3" into (base_ms, increment_ms).

    The part before "+" is whole minutes, the part after it whole seconds.
    Whitespace around either part is ignored. Without a "+" the increment
    is zero ("10" -> (600000, 0)). Raises ValueError when a part is not an
    integer, when the base is not at least 1 minute, or when the increment
    is negative.
    """
    cleaned = text.strip()
    if "+" in cleaned:
        base_text, increment_text = cleaned.split("+", 1)
    else:
        base_text, increment_text = cleaned, "0"
    try:
        minutes = int(base_text)
        seconds = int(increment_text)
    except ValueError:
        raise ValueError(f"bad time control: {text!r}") from None
    if minutes < 1:
        raise ValueError("base time must be at least one minute")
    if seconds < 0:
        raise ValueError("increment cannot be negative")
    return minutes * 60_000, seconds * 1000


def format_clock(ms: int) -> str:
    """Format remaining time for the display.

    From 10 seconds (10_000 ms) upward the form is "M:SS" with whole
    seconds truncated and minutes not capped (75 minutes -> "75:00").
    Below 10 seconds the form is "S.t" with tenths truncated, e.g.
    9_999 -> "9.9". Zero or negative values show "0.0".
    """
    if ms <= 0:
        return "0.0"
    if ms < 10_000:
        return f"{ms // 1000}.{(ms % 1000) // 100}"
    total_seconds = ms // 1000
    return f"{total_seconds // 60}:{total_seconds % 60:02d}"


@dataclass
class ChessClock:
    """Two-sided clock. White moves first.

    Use either increment_ms (added after every completed move) or delay_ms
    (time at the start of each move that is not charged), never both.
    """

    base_ms: int
    increment_ms: int = 0
    delay_ms: int = 0
    to_move: str = WHITE
    flagged: str | None = None
    remaining: dict[str, int] = field(default_factory=dict)
    moves: dict[str, int] = field(default_factory=dict)
    used: dict[str, int] = field(default_factory=dict)

    def __post_init__(self) -> None:
        if self.base_ms <= 0:
            raise ValueError("base time must be positive")
        if self.increment_ms < 0 or self.delay_ms < 0:
            raise ValueError("increment and delay cannot be negative")
        if self.increment_ms and self.delay_ms:
            raise ValueError("use an increment or a delay, not both")
        self.remaining = {colour: self.base_ms for colour in COLOURS}
        self.moves = {colour: 0 for colour in COLOURS}
        self.used = {colour: 0 for colour in COLOURS}

    def charge_for(self, elapsed_ms: int) -> int:
        """Return how much of elapsed_ms comes off the clock.

        The first delay_ms of a move are free, so the charge is
        max(0, elapsed_ms - delay_ms); with no delay the full time is
        charged. Raises ValueError if elapsed_ms is negative.
        """
        if elapsed_ms < 0:
            raise ValueError("elapsed time cannot be negative")
        return max(0, elapsed_ms - self.delay_ms)

    def press(self, elapsed_ms: int) -> int:
        """Finish the move of the side to move after elapsed_ms of thought.

        The charge (see charge_for) is taken off that side's time. If the
        charge is greater than or equal to the time left, the side flags:
        its time becomes 0, `flagged` is set to its colour, no increment is
        added, the move is not counted, the turn does not pass and 0 is
        returned. Otherwise the increment is added, the move is counted,
        the turn passes and the side's new remaining time is returned.
        Raises ClockError if a flag has already fallen.
        """
        if self.flagged is not None:
            raise ClockError(f"{self.flagged} has already flagged")
        player = self.to_move
        charge = self.charge_for(elapsed_ms)
        if charge >= self.remaining[player]:
            self.used[player] += self.remaining[player]
            self.remaining[player] = 0
            self.flagged = player
            return 0
        self.used[player] += charge
        self.remaining[player] = self.remaining[player] - charge + self.increment_ms
        self.moves[player] += 1
        self.to_move = other(player)
        return self.remaining[player]

    def add_time(self, colour: str, ms: int) -> int:
        """Give `colour` ms extra milliseconds (an arbiter's time bonus).

        Returns that side's new remaining time. Raises ValueError when ms is
        not positive or the colour is unknown, ClockError after a flag fall.
        """
        other(colour)
        if ms <= 0:
            raise ValueError("bonus must be positive")
        if self.flagged is not None:
            raise ClockError("cannot add time after a flag fall")
        self.remaining[colour] += ms
        return self.remaining[colour]

    def leader(self) -> str | None:
        """Return the colour with strictly more time left, or None on a tie."""
        white, black = self.remaining[WHITE], self.remaining[BLACK]
        if white > black:
            return WHITE
        if black > white:
            return BLACK
        return None

    def move_number(self) -> int:
        """Return the full-move number as written in chess notation.

        It starts at 1 and increases after each completed black move.
        """
        return self.moves[BLACK] + 1

    def average_move_ms(self, colour: str) -> int:
        """Return the charged time of `colour` divided by its completed moves.

        The result is floored to whole milliseconds. Time charged on a move
        that flagged is included in the total but that move is not counted.
        Returns 0 when the side has no completed moves.
        """
        count = self.moves[colour]
        if count == 0:
            return 0
        return self.used[colour] // count
