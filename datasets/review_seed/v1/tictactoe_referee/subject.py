"""Tic-tac-toe referee: board parsing, legality, win detection and move tracking.

A board is a list of 9 cells ("X", "O" or "."), index 0 top-left, read row by
row. Public move positions are 1-9 in the same order.
"""

from __future__ import annotations

EMPTY = "."
LINES = (
    (0, 1, 2), (3, 4, 5), (6, 7, 8),
    (0, 3, 6), (1, 4, 7), (2, 5, 8),
    (0, 4, 8), (2, 4, 6),
)


def parse_board(text: str) -> list[str]:
    """Parse a board such as "XO.|.X.|..O" into 9 cells.

    "x"/"o" in any case become "X"/"O"; "." and "-" are empty. Spaces,
    newlines and "|" are ignored. Raises ValueError for other characters
    or when there are not exactly 9 cells.
    """
    cells = []
    for char in text:
        if char.isspace() or char == "|":
            continue
        upper = char.upper()
        if upper in ("X", "O"):
            cells.append(upper)
        elif char in (".", "-"):
            cells.append(EMPTY)
        else:
            raise ValueError(f"bad cell {char!r}")
    if len(cells) != 9:
        raise ValueError(f"expected 9 cells, got {len(cells)}")
    return cells


def winning_line(board: list[str]) -> tuple[int, int, int] | None:
    """The first completed line in LINES order (rows, columns, diagonals), or None."""
    for line in LINES:
        a, b, c = line
        if board[a] != EMPTY and board[a] == board[b] == board[c]:
            return line
    return None


def winner(board: list[str]) -> str | None:
    """"X" or "O" if that player owns a completed line, else None.

    Raises ValueError when both players have a completed line.
    """
    owners = {board[a] for a, b, c in LINES if board[a] != EMPTY and board[a] == board[b] == board[c]}
    if len(owners) > 1:
        raise ValueError("both players cannot have won")
    return owners.pop() if owners else None


def is_valid_state(board: list[str]) -> bool:
    """True if the position can arise in a game where X moves first.

    X must have as many marks as O or exactly one more; if X has won X
    must have exactly one more, if O has won the counts must be equal, and
    both players cannot have won.
    """
    x_count, o_count = board.count("X"), board.count("O")
    if x_count not in (o_count, o_count + 1):
        return False
    try:
        won = winner(board)
    except ValueError:
        return False
    if won == "X":
        return x_count == o_count + 1
    if won == "O":
        return x_count == o_count
    return True


def legal_moves(board: list[str]) -> list[int]:
    """Empty positions (1-9, ascending); [] once somebody has won."""
    if winner(board) is not None:
        return []
    return [index + 1 for index, cell in enumerate(board) if cell == EMPTY]


def immediate_wins(board: list[str], player: str) -> list[int]:
    """Positions (1-9, ascending) where `player` would complete a line at once.

    Raises ValueError unless player is "X" or "O".
    """
    if player not in ("X", "O"):
        raise ValueError("player must be X or O")
    wins = []
    for position in legal_moves(board):
        trial = list(board)
        trial[position - 1] = player
        if winner(trial) == player:
            wins.append(position)
    return wins


class Referee:
    """Runs one game; X always starts."""

    def __init__(self) -> None:
        self.board = [EMPTY] * 9
        self.history: list[int] = []

    @property
    def to_move(self) -> str:
        return "X" if len(self.history) % 2 == 0 else "O"

    def status(self) -> str:
        """"X wins", "O wins", "draw" (full board, no winner) or "in progress"."""
        won = winner(self.board)
        if won is not None:
            return f"{won} wins"
        if EMPTY not in self.board:
            return "draw"
        return "in progress"

    def play(self, position: int) -> str:
        """Place the mark of the player to move at 1-9 and return status().

        Raises ValueError for a position outside 1-9, an occupied cell or
        a finished game; the board is unchanged in those cases.
        """
        if self.status() != "in progress":
            raise ValueError("the game is over")
        if not 1 <= position <= 9:
            raise ValueError("position must be 1-9")
        if self.board[position - 1] != EMPTY:
            raise ValueError("cell is taken")
        self.board[position - 1] = self.to_move
        self.history.append(position)
        return self.status()

    def undo(self) -> int | None:
        """Take back the last move and return its position; None if no moves."""
        if not self.history:
            return None
        position = self.history.pop()
        self.board[position - 1] = EMPTY
        return position

    def render(self) -> str:
        """Three rows of three cells joined by newlines."""
        return "\n".join("".join(self.board[r * 3:r * 3 + 3]) for r in range(3))
