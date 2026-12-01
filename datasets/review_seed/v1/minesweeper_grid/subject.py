"""Minesweeper: neighbour counts, flood-fill reveal, flags and chording.

Cells are (row, col), 0-based. Mine positions are fixed by the caller.
"""

from __future__ import annotations

from collections import deque

PLAYING = "playing"
WON = "won"
LOST = "lost"

Cell = tuple[int, int]


def parse_layout(lines: list[str]) -> tuple[int, int, set[Cell]]:
    """Read a layout of "*" (mine) and "." (safe) into (rows, cols, mines).

    Raises ValueError for no lines, ragged or empty lines, or other characters.
    """
    if not lines or not lines[0]:
        raise ValueError("layout is empty")
    cols = len(lines[0])
    mines: set[Cell] = set()
    for row, line in enumerate(lines):
        if len(line) != cols:
            raise ValueError("lines must have equal length")
        for col, char in enumerate(line):
            if char == "*":
                mines.add((row, col))
            elif char != ".":
                raise ValueError(f"bad character {char!r}")
    return len(lines), cols, mines


def neighbours(cell: Cell, rows: int, cols: int) -> list[Cell]:
    """The up-to-8 in-bounds cells touching `cell`, in row-major order."""
    row, col = cell
    found = []
    for d_row in (-1, 0, 1):
        for d_col in (-1, 0, 1):
            if d_row == 0 and d_col == 0:
                continue
            r, c = row + d_row, col + d_col
            if 0 <= r < rows and 0 <= c < cols:
                found.append((r, c))
    return found


def count_grid(rows: int, cols: int, mines: set[Cell]) -> list[list[int]]:
    """Grid of adjacent-mine counts, with -1 in mine cells."""
    grid = [[0] * cols for _ in range(rows)]
    for row in range(rows):
        for col in range(cols):
            if (row, col) in mines:
                grid[row][col] = -1
            else:
                grid[row][col] = sum(1 for n in neighbours((row, col), rows, cols) if n in mines)
    return grid


class Minefield:
    """A game in progress."""

    def __init__(self, rows: int, cols: int, mines: set[Cell]) -> None:
        if rows < 1 or cols < 1:
            raise ValueError("board must have at least one cell")
        for row, col in mines:
            if not (0 <= row < rows and 0 <= col < cols):
                raise ValueError(f"mine {(row, col)} is off the board")
        if len(mines) >= rows * cols:
            raise ValueError("at least one cell must be safe")
        self.rows, self.cols = rows, cols
        self.mines = set(mines)
        self.counts = count_grid(rows, cols, self.mines)
        self.revealed: set[Cell] = set()
        self.flags: set[Cell] = set()
        self.state = PLAYING

    def _check(self, cell: Cell) -> None:
        row, col = cell
        if not (0 <= row < self.rows and 0 <= col < self.cols):
            raise IndexError(f"{cell} is off the board")
        if self.state != PLAYING:
            raise ValueError("the game is over")

    def reveal(self, cell: Cell) -> int:
        """Uncover a cell and return how many safe cells became visible.

        Flagged or already revealed cells are left alone (returns 0). A mine
        is revealed, the state becomes "lost" and 0 is returned. A cell with
        no adjacent mines also uncovers its neighbours, spreading through
        connected zero cells; numbered cells stop the spread and flagged
        cells are skipped. When every safe cell is visible the state
        becomes "won". Raises IndexError off the board, ValueError once
        the game is over.
        """
        self._check(cell)
        if cell in self.flags or cell in self.revealed:
            return 0
        if cell in self.mines:
            self.revealed.add(cell)
            self.state = LOST
            return 0
        opened = 0
        queue = deque([cell])
        while queue:
            current = queue.popleft()
            if current in self.revealed or current in self.flags:
                continue
            self.revealed.add(current)
            opened += 1
            if self.counts[current[0]][current[1]] == 0:
                queue.extend(neighbours(current, self.rows, self.cols))
        if len(self.revealed) == self.rows * self.cols - len(self.mines):
            self.state = WON
        return opened

    def toggle_flag(self, cell: Cell) -> bool:
        """Flag or unflag a hidden cell and return whether it is now flagged.

        Raises ValueError for a revealed cell or after the game ended, and
        IndexError off the board.
        """
        self._check(cell)
        if cell in self.revealed:
            raise ValueError("cannot flag a revealed cell")
        if cell in self.flags:
            self.flags.discard(cell)
            return False
        self.flags.add(cell)
        return True

    def chord(self, cell: Cell) -> int:
        """Reveal all unflagged hidden neighbours of a revealed number cell.

        Only acts when the number of flags around the cell equals its
        count; otherwise returns 0. Returns the total newly revealed safe
        cells; a wrongly placed flag means a mine gets revealed and the game
        is lost. Raises like reveal().
        """
        self._check(cell)
        count = self.counts[cell[0]][cell[1]]
        if cell not in self.revealed or count <= 0:
            return 0
        around = neighbours(cell, self.rows, self.cols)
        if sum(1 for n in around if n in self.flags) != count:
            return 0
        opened = 0
        for n in around:
            if self.state != PLAYING:
                break
            if n not in self.flags and n not in self.revealed:
                opened += self.reveal(n)
        return opened

    def mines_left(self) -> int:
        """Mines minus flags placed; negative when over-flagged."""
        return len(self.mines) - len(self.flags)

    def render(self, show_mines: bool = False) -> list[str]:
        """Rows of "#" hidden, "F" flag, "*" mine, "." empty or a digit.

        Mines are drawn once revealed, or everywhere when show_mines is set
        (flags still win over hidden mines unless show_mines is set).
        """
        lines = []
        for row in range(self.rows):
            chars = []
            for col in range(self.cols):
                cell = (row, col)
                if cell in self.mines and (show_mines or cell in self.revealed):
                    chars.append("*")
                elif cell in self.flags:
                    chars.append("F")
                elif cell not in self.revealed:
                    chars.append("#")
                else:
                    value = self.counts[row][col]
                    chars.append(str(value) if value else ".")
            lines.append("".join(chars))
        return lines
