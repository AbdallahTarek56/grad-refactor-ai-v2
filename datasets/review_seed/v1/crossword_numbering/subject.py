"""Crossword grid numbering, entry listing and filling.

Grid rows are strings: "#" is a block, "." an empty white cell and a
letter a filled white cell. Rows and columns are 0-based.
"""

from __future__ import annotations

from dataclasses import dataclass

BLOCK = "#"
EMPTY = "."
ACROSS = "across"
DOWN = "down"


def parse_grid(rows: list[str]) -> list[list[str]]:
    """Turn row strings into a mutable grid of upper-case cells.

    Letters are upper-cased. Raises ValueError for no rows, an empty or
    ragged row, or any character other than a letter, "." or "#".
    """
    if not rows:
        raise ValueError("grid has no rows")
    width = len(rows[0])
    grid = []
    for row in rows:
        if len(row) != width or width == 0:
            raise ValueError("rows must be non-empty and equally long")
        cells = []
        for char in row:
            if char not in (BLOCK, EMPTY) and not char.isalpha():
                raise ValueError(f"bad cell {char!r}")
            cells.append(char.upper())
        grid.append(cells)
    return grid


def is_white(grid: list[list[str]], row: int, col: int) -> bool:
    """True for an in-bounds cell that is not a block; False outside the grid."""
    if not (0 <= row < len(grid) and 0 <= col < len(grid[0])):
        return False
    return grid[row][col] != BLOCK


def _run_length(grid, row, col, d_row, d_col) -> int:
    length = 0
    while is_white(grid, row + length * d_row, col + length * d_col):
        length += 1
    return length


@dataclass(frozen=True)
class Entry:
    number: int
    direction: str
    row: int
    col: int
    length: int


def entries(grid: list[list[str]]) -> list[Entry]:
    """List every entry, ordered by number with across before down.

    A white cell starts an across entry when the cell to its left is a
    block or the edge and the run to the right is at least 2 cells long;
    down entries likewise with the cell above. Starting cells are numbered
    1, 2, 3... in reading order (row by row, left to right), one number
    per cell even when it starts both an across and a down entry.
    """
    found: list[Entry] = []
    number = 0
    for row in range(len(grid)):
        for col in range(len(grid[0])):
            if not is_white(grid, row, col):
                continue
            across = _run_length(grid, row, col, 0, 1)
            down = _run_length(grid, row, col, 1, 0)
            starts_across = not is_white(grid, row, col - 1) and across >= 2
            starts_down = not is_white(grid, row - 1, col) and down >= 2
            if not (starts_across or starts_down):
                continue
            number += 1
            if starts_across:
                found.append(Entry(number, ACROSS, row, col, across))
            if starts_down:
                found.append(Entry(number, DOWN, row, col, down))
    return found


def numbering(grid: list[list[str]]) -> dict[tuple[int, int], int]:
    """Map each numbered cell (row, col) to its clue number."""
    return {(e.row, e.col): e.number for e in entries(grid)}


def is_symmetric(grid: list[list[str]]) -> bool:
    """True when the block pattern looks the same after a 180-degree turn."""
    height, width = len(grid), len(grid[0])
    for row in range(height):
        for col in range(width):
            mirrored = grid[height - 1 - row][width - 1 - col]
            if (grid[row][col] == BLOCK) != (mirrored == BLOCK):
                return False
    return True


def short_entries(grid: list[list[str]], min_length: int = 3) -> list[Entry]:
    """Entries shorter than min_length (strictly), in entries() order."""
    return [e for e in entries(grid) if e.length < min_length]


class Crossword:
    """A grid being filled in."""

    def __init__(self, rows: list[str]) -> None:
        self.grid = parse_grid(rows)
        self.index = {(e.number, e.direction): e for e in entries(self.grid)}

    def _entry(self, number: int, direction: str) -> Entry:
        key = (number, direction.strip().lower())
        if key[1] not in (ACROSS, DOWN):
            raise ValueError(f"bad direction {direction!r}")
        return self.index[key]

    def _cells(self, entry: Entry) -> list[tuple[int, int]]:
        d_row, d_col = (0, 1) if entry.direction == ACROSS else (1, 0)
        return [(entry.row + i * d_row, entry.col + i * d_col) for i in range(entry.length)]

    def word_at(self, number: int, direction: str) -> str:
        """Current letters of an entry, "." for empty cells.

        Direction is case-insensitive. Raises ValueError for a direction
        other than across/down and KeyError for a missing entry.
        """
        entry = self._entry(number, direction)
        return "".join(self.grid[r][c] for r, c in self._cells(entry))

    def fill(self, number: int, direction: str, word: str) -> int:
        """Write a word into an entry; return how many empty cells it filled.

        The word is stripped and upper-cased and must match the entry
        length. A letter already in a crossing cell must agree with the
        word. On any ValueError (bad length, letter clash, non-letters)
        the grid is left unchanged.
        """
        entry = self._entry(number, direction)
        letters = word.strip().upper()
        if len(letters) != entry.length or not letters.isalpha():
            raise ValueError("word does not fit")
        cells = self._cells(entry)
        for (r, c), letter in zip(cells, letters):
            if self.grid[r][c] not in (EMPTY, letter):
                raise ValueError(f"clash at {(r, c)}")
        new = 0
        for (r, c), letter in zip(cells, letters):
            if self.grid[r][c] == EMPTY:
                new += 1
            self.grid[r][c] = letter
        return new

    def completion(self) -> float:
        """Percent of white cells holding a letter, rounded to 1 decimal."""
        white = [cell for row in self.grid for cell in row if cell != BLOCK]
        if not white:
            return 0.0
        filled = sum(1 for cell in white if cell != EMPTY)
        return round(100 * filled / len(white), 1)
