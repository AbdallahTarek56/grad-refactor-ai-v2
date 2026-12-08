"""Sudoku grid parsing, validation and a small editable board.

A grid is a 9x9 list of lists of ints, 0 meaning an empty cell. Rows and
columns are 0-based.
"""

from __future__ import annotations

SIZE = 9
BOX = 3
EMPTY_CHARS = ".0"

Grid = list[list[int]]


def parse_grid(text: str) -> Grid:
    """Parse 81 cell characters, read row by row, into a grid.

    All whitespace is ignored. "." and "0" are empty cells, "1"-"9" are
    digits. Raises ValueError for any other character or when the count of
    cells is not exactly 81.
    """
    cells = [char for char in text if not char.isspace()]
    if len(cells) != SIZE * SIZE:
        raise ValueError(f"expected 81 cells, got {len(cells)}")
    values = []
    for char in cells:
        if char in EMPTY_CHARS:
            values.append(0)
        elif char in "123456789":
            values.append(int(char))
        else:
            raise ValueError(f"bad cell {char!r}")
    return [values[row * SIZE:(row + 1) * SIZE] for row in range(SIZE)]


def format_grid(grid: Grid) -> str:
    """Render a grid as 9 lines of 9 characters, "." for empty cells."""
    lines = []
    for row in grid:
        lines.append("".join(str(v) if v else "." for v in row))
    return "\n".join(lines)


def box_index(row: int, col: int) -> int:
    """Return the 0-8 box number of a cell, counting boxes left to right
    then top to bottom. Raises ValueError if row or col is outside 0..8.
    """
    if not (0 <= row < SIZE and 0 <= col < SIZE):
        raise ValueError("cell outside the grid")
    return (row // BOX) * BOX + col // BOX


def find_conflicts(grid: Grid) -> list[tuple[int, int]]:
    """Return every filled cell that repeats a digit in its row, column or box.

    Both cells of a clashing pair are reported. The result is sorted by
    (row, col) and holds each cell once; an empty or valid grid gives [].
    """
    seen: dict[tuple[str, int, int], list[tuple[int, int]]] = {}
    for row in range(SIZE):
        for col in range(SIZE):
            digit = grid[row][col]
            if digit == 0:
                continue
            for unit in (("r", row), ("c", col), ("b", box_index(row, col))):
                seen.setdefault((unit[0], unit[1], digit), []).append((row, col))
    clashing: set[tuple[int, int]] = set()
    for cells in seen.values():
        if len(cells) > 1:
            clashing.update(cells)
    return sorted(clashing)


def is_solved(grid: Grid) -> bool:
    """Return True when no cell is empty and there are no conflicts."""
    if any(0 in row for row in grid):
        return False
    return not find_conflicts(grid)


def candidates(grid: Grid, row: int, col: int) -> list[int]:
    """Return the digits (ascending) that can go in an empty cell.

    A digit is allowed when it is not already in the cell's row, column or
    box. A filled cell returns []. Raises ValueError for a cell outside the
    grid.
    """
    box = box_index(row, col)
    if grid[row][col]:
        return []
    used = set(grid[row])
    used.update(grid[r][col] for r in range(SIZE))
    top, left = (box // BOX) * BOX, (box % BOX) * BOX
    for r in range(top, top + BOX):
        used.update(grid[r][left:left + BOX])
    return [digit for digit in range(1, SIZE + 1) if digit not in used]


class Board:
    """A puzzle being solved. Given cells cannot be changed."""

    def __init__(self, puzzle: Grid) -> None:
        self.grid = [list(row) for row in puzzle]
        self.givens = {(r, c) for r in range(SIZE) for c in range(SIZE) if puzzle[r][c]}
        self.history: list[tuple[int, int, int]] = []

    def place(self, row: int, col: int, digit: int) -> bool:
        """Write `digit` (1-9, or 0 to clear) and return whether it is clash-free.

        The move is kept even when it clashes, and the previous value is
        pushed onto `history`. Raises ValueError for a given cell, a cell
        outside the grid or a digit outside 0..9.
        """
        box_index(row, col)
        if (row, col) in self.givens:
            raise ValueError("cannot change a given cell")
        if not 0 <= digit <= SIZE:
            raise ValueError("digit must be 0-9")
        self.history.append((row, col, self.grid[row][col]))
        self.grid[row][col] = digit
        return (row, col) not in find_conflicts(self.grid)

    def undo(self) -> bool:
        """Revert the most recent place(); return False if there is nothing to undo."""
        if not self.history:
            return False
        row, col, previous = self.history.pop()
        self.grid[row][col] = previous
        return True

    def filled(self) -> int:
        """Return how many cells (givens included) hold a digit."""
        return sum(1 for row in self.grid for value in row if value)

    def progress(self) -> float:
        """Return the percentage of non-given cells filled, rounded to 1 decimal.

        A puzzle with no free cells reports 100.0.
        """
        free = SIZE * SIZE - len(self.givens)
        if free == 0:
            return 100.0
        return round(100 * (self.filled() - len(self.givens)) / free, 1)
