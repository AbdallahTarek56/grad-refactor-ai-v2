"""Fantasy football scoring, lineups and league standings."""

from __future__ import annotations

RULES = {
    "pass_yds": 0.04,
    "pass_td": 4.0,
    "interception": -2.0,
    "rush_yds": 0.1,
    "rush_td": 6.0,
    "receptions": 1.0,
    "rec_yds": 0.1,
    "rec_td": 6.0,
    "fumble_lost": -2.0,
    "two_pt": 2.0,
}
# stat, threshold (inclusive), bonus points
BONUSES = [("pass_yds", 300, 3.0), ("rush_yds", 100, 3.0), ("rec_yds", 100, 3.0)]
SLOTS = {"QB": 1, "RB": 2, "WR": 2, "TE": 1, "FLEX": 1, "K": 1}
POSITIONS = {"QB", "RB", "WR", "TE", "K"}
FLEX_ELIGIBLE = {"RB", "WR", "TE"}
ROSTER_LIMIT = 15


def parse_stat_line(text: str) -> dict[str, int]:
    """Parse "pass_yds=310, pass_td=2" into {"pass_yds": 310, "pass_td": 2}.

    Keys are lower-cased and stripped; values are integers and may be
    negative. Empty items are skipped, so "" gives {}. Raises ValueError for
    an unknown stat, a repeated stat, a missing "=" or a non-integer value.
    """
    stats: dict[str, int] = {}
    for item in text.split(","):
        if not item.strip():
            continue
        if "=" not in item:
            raise ValueError(f"bad item {item!r}")
        key, value = (part.strip() for part in item.split("=", 1))
        key = key.lower()
        if key not in RULES:
            raise ValueError(f"unknown stat {key!r}")
        if key in stats:
            raise ValueError(f"{key} given twice")
        stats[key] = int(value)
    return stats


def score_stats(stats: dict[str, int], ppr: float = 1.0) -> float:
    """Fantasy points for one player's game, rounded to 2 decimals.

    Each stat is multiplied by its RULES weight, except receptions which
    are worth `ppr` each. A bonus is added for each BONUSES stat that
    reaches its threshold (the threshold itself counts). Missing stats are
    0; {} scores 0.0.
    """
    total = 0.0
    for key, value in stats.items():
        weight = ppr if key == "receptions" else RULES[key]
        total += weight * value
    for key, threshold, bonus in BONUSES:
        if stats.get(key, 0) >= threshold:
            total += bonus
    return round(total, 2)


def best_lineup(projections: dict[str, tuple[str, float]]) -> dict[str, str]:
    """Pick starters {name: slot} from {name: (position, projected points)}.

    Dedicated slots are filled first with the highest projections of that
    position (ties: name ascending), then FLEX with the best remaining RB,
    WR or TE. Slots that cannot be filled stay empty.
    """
    ranked = sorted(projections.items(), key=lambda item: (-item[1][1], item[0]))
    lineup: dict[str, str] = {}
    for slot, size in SLOTS.items():
        if slot == "FLEX":
            continue
        chosen = [name for name, (pos, _) in ranked if pos == slot][:size]
        for name in chosen:
            lineup[name] = slot
    for name, (pos, _) in ranked:
        if name not in lineup and pos in FLEX_ELIGIBLE:
            lineup[name] = "FLEX"
            break
    return lineup


def rank_teams(totals: dict[str, float]) -> list[tuple[int, str, float]]:
    """Standings as (rank, team, points), highest points first.

    Equal points share a rank and the next rank skips ahead (1, 2, 2, 4).
    Teams with equal points are listed by name ascending.
    """
    ordered = sorted(totals.items(), key=lambda item: (-item[1], item[0]))
    table = []
    for position, (team, points) in enumerate(ordered, start=1):
        if table and table[-1][2] == points:
            rank = table[-1][0]
        else:
            rank = position
        table.append((rank, team, points))
    return table


class Roster:
    """A fantasy team: up to 15 players, starters assigned to SLOTS."""

    def __init__(self, owner: str) -> None:
        self.owner = owner
        self.players: dict[str, str] = {}
        self.starters: dict[str, str] = {}

    def add_player(self, name: str, position: str) -> None:
        """Add a player; the position is upper-cased.

        Raises ValueError for an unknown position, a name already on the
        roster or a full (15-player) roster.
        """
        pos = position.strip().upper()
        if pos not in POSITIONS:
            raise ValueError(f"unknown position {position!r}")
        if name in self.players:
            raise ValueError(f"{name} is already on the roster")
        if len(self.players) >= ROSTER_LIMIT:
            raise ValueError("roster is full")
        self.players[name] = pos

    def start(self, name: str, slot: str) -> None:
        """Put a rostered player into a starting slot (upper-cased).

        A player fits his own position's slot, and RB/WR/TE also fit FLEX.
        Raises KeyError for an unknown player or slot, ValueError when the
        player is already starting, does not fit, or the slot is full.
        """
        key = slot.strip().upper()
        position = self.players[name]
        capacity = SLOTS[key]
        if name in self.starters:
            raise ValueError(f"{name} is already starting")
        fits = key == position or (key == "FLEX" and position in FLEX_ELIGIBLE)
        if not fits:
            raise ValueError(f"{position} cannot play {key}")
        used = sum(1 for s in self.starters.values() if s == key)
        if used >= capacity:
            raise ValueError(f"{key} is full")
        self.starters[name] = key

    def bench(self, name: str) -> bool:
        """Move a starter to the bench; False if he was not starting."""
        return self.starters.pop(name, None) is not None

    def week_total(self, points: dict[str, float]) -> tuple[float, float]:
        """Return (starter points, bench points), each rounded to 2 decimals.

        Players missing from `points` score 0.
        """
        starting = bench = 0.0
        for name in self.players:
            value = points.get(name, 0.0)
            if name in self.starters:
                starting += value
            else:
                bench += value
        return round(starting, 2), round(bench, 2)
