"""Ten-pin bowling scorecard: notation parsing, frame grouping and scoring."""

from __future__ import annotations

from dataclasses import dataclass, field

FRAMES = 10
PINS = 10


def _check_pins(pins: int) -> int:
    if not 0 <= pins <= PINS:
        raise ValueError(f"a roll knocks down 0 to {PINS} pins, got {pins}")
    return pins


def parse_rolls(text: str) -> list[int]:
    """Turn score-sheet notation into a list of pin counts.

    "X" (any case) is a strike (10), "-" is a miss (0), a digit is that many
    pins and "/" is a spare, worth 10 minus the previous roll. Spaces and
    "|" separators are ignored, so "" gives []. Raises ValueError for any
    other character, or for "/" with no previous roll or right after a
    strike.
    """
    rolls: list[int] = []
    for char in text.upper():
        if char in " |":
            continue
        if char == "X":
            rolls.append(PINS)
        elif char == "-":
            rolls.append(0)
        elif char == "/":
            if not rolls or rolls[-1] == PINS:
                raise ValueError("a spare needs a non-strike roll before it")
            rolls.append(PINS - rolls[-1])
        elif char.isdigit():
            rolls.append(int(char))
        else:
            raise ValueError(f"unknown symbol {char!r}")
    return rolls


def _check_tenth(tenth: list[int]) -> None:
    if len(tenth) > 3:
        raise ValueError("too many rolls for a game")
    if len(tenth) >= 2 and tenth[0] < PINS and tenth[0] + tenth[1] > PINS:
        raise ValueError("tenth frame knocks down more than 10 pins")
    if len(tenth) == 3:
        marked = tenth[0] == PINS or tenth[0] + tenth[1] == PINS
        if not marked:
            raise ValueError("a fill ball needs a strike or spare first")
        if tenth[0] == PINS and tenth[1] < PINS and tenth[1] + tenth[2] > PINS:
            raise ValueError("tenth frame bonus balls exceed 10 pins")


def split_frames(rolls: list[int]) -> list[list[int]]:
    """Group a flat roll list into frames.

    Frames 1-9 hold [10] for a strike or two rolls; the tenth frame holds
    every remaining roll (at most three). The last frame may be incomplete,
    e.g. [7]. An empty list gives []. Raises ValueError when a roll is
    outside 0..10, two rolls of one frame exceed 10 pins, or the rolls do
    not fit in a legal game.
    """
    frames: list[list[int]] = []
    index = 0
    while index < len(rolls) and len(frames) < FRAMES - 1:
        first = _check_pins(rolls[index])
        if first == PINS:
            frames.append([first])
            index += 1
            continue
        if index + 1 < len(rolls):
            second = _check_pins(rolls[index + 1])
            if first + second > PINS:
                raise ValueError(f"frame {len(frames) + 1} has more than 10 pins")
            frames.append([first, second])
            index += 2
        else:
            frames.append([first])
            index += 1
    if index < len(rolls):
        tenth = [_check_pins(pins) for pins in rolls[index:]]
        _check_tenth(tenth)
        frames.append(tenth)
    return frames


def frame_scores(rolls: list[int]) -> list[int]:
    """Return the running (cumulative) score after each finished frame.

    A strike scores 10 plus the next two rolls and a spare 10 plus the next
    roll, so a frame whose bonus rolls have not happened yet is left out,
    as is an unfinished frame. [] gives []. Invalid rolls raise ValueError
    as in split_frames.
    """
    split_frames(rolls)
    scores: list[int] = []
    total = 0
    index = 0
    for _ in range(FRAMES):
        if index >= len(rolls):
            break
        if rolls[index] == PINS:
            if index + 2 >= len(rolls):
                break
            total += PINS + rolls[index + 1] + rolls[index + 2]
            index += 1
        elif index + 1 < len(rolls) and rolls[index] + rolls[index + 1] == PINS:
            if index + 2 >= len(rolls):
                break
            total += PINS + rolls[index + 2]
            index += 2
        else:
            if index + 1 >= len(rolls):
                break
            total += rolls[index] + rolls[index + 1]
            index += 2
        scores.append(total)
    return scores


def total_score(rolls: list[int]) -> int:
    """Return the score of the last finished frame, or 0 if there is none."""
    scores = frame_scores(rolls)
    return scores[-1] if scores else 0


@dataclass
class Scorecard:
    """One bowler's card, filled one roll at a time."""

    player: str
    rolls: list[int] = field(default_factory=list)

    def is_complete(self) -> bool:
        """Return True once the tenth frame is finished.

        The tenth frame is finished after two rolls with no mark, or after
        three rolls when its first two rolls contain a strike or spare.
        """
        frames = split_frames(self.rolls)
        if len(frames) < FRAMES:
            return False
        tenth = frames[-1]
        if len(tenth) < 2:
            return False
        if tenth[0] == PINS or tenth[0] + tenth[1] == PINS:
            return len(tenth) == 3
        return True

    def roll(self, pins: int) -> int:
        """Record a roll and return the number of rolls on the card.

        Raises ValueError when the game is already complete or the roll is
        illegal in the current frame; the card is unchanged in both cases.
        """
        if self.is_complete():
            raise ValueError("the game is over")
        split_frames(self.rolls + [pins])
        self.rolls.append(pins)
        return len(self.rolls)

    def current_frame(self) -> int | None:
        """Return the 1-based frame the next roll belongs to, None when complete."""
        if self.is_complete():
            return None
        frames = split_frames(self.rolls)
        if not frames:
            return 1
        if len(frames) == FRAMES:
            return FRAMES
        last = frames[-1]
        unfinished = len(last) == 1 and last[0] < PINS
        return len(frames) if unfinished else len(frames) + 1

    def score(self) -> int:
        """Return total_score of the rolls recorded so far."""
        return total_score(self.rolls)
