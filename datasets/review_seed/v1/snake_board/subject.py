"""Snake game board state: movement, growth, collisions and rendering.

Cells are (row, col) with (0, 0) at the top-left. The snake body is a list
with the head first. Food placement is chosen by the caller.
"""

from __future__ import annotations

DELTAS = {"U": (-1, 0), "D": (1, 0), "L": (0, -1), "R": (0, 1)}
OPPOSITE = {"U": "D", "D": "U", "L": "R", "R": "L"}
NAMES = {"UP": "U", "DOWN": "D", "LEFT": "L", "RIGHT": "R"}
FOOD_POINTS = 10

Cell = tuple[int, int]


def parse_direction(text: str) -> str:
    """Return "U", "D", "L" or "R" for a direction letter or word.

    Accepts U/D/L/R and UP/DOWN/LEFT/RIGHT in any case with surrounding
    whitespace. Raises ValueError for anything else.
    """
    key = text.strip().upper()
    if key in DELTAS:
        return key
    if key in NAMES:
        return NAMES[key]
    raise ValueError(f"unknown direction {text!r}")


class SnakeGame:
    """One snake on a width x height board."""

    def __init__(self, width: int, height: int, body: list[Cell], direction: str = "R") -> None:
        if width < 3 or height < 3:
            raise ValueError("board must be at least 3x3")
        self.width = width
        self.height = height
        if not body or len(set(body)) != len(body):
            raise ValueError("body must be non-empty without repeated cells")
        for cell in body:
            if not self.in_bounds(cell):
                raise ValueError(f"{cell} is off the board")
        for (r1, c1), (r2, c2) in zip(body, body[1:]):
            if abs(r1 - r2) + abs(c1 - c2) != 1:
                raise ValueError("body cells must touch")
        self.body = list(body)
        self.direction = parse_direction(direction)
        self.food: Cell | None = None
        self.score = 0
        self.alive = True
        self.steps = 0

    def in_bounds(self, cell: Cell) -> bool:
        """True when 0 <= row < height and 0 <= col < width."""
        row, col = cell
        return 0 <= row < self.height and 0 <= col < self.width

    def place_food(self, cell: Cell) -> None:
        """Put the food on an empty in-bounds cell, replacing any old food.

        Raises ValueError if the cell is off the board or under the snake.
        """
        if not self.in_bounds(cell):
            raise ValueError("food must be on the board")
        if cell in self.body:
            raise ValueError("food cannot be placed on the snake")
        self.food = cell

    def turn(self, direction: str) -> bool:
        """Change direction; returns False (and ignores the turn) when it would
        reverse straight into the neck. A one-cell snake may reverse."""
        new = parse_direction(direction)
        if len(self.body) > 1 and new == OPPOSITE[self.direction]:
            return False
        self.direction = new
        return True

    def step(self) -> str:
        """Advance the snake one cell and report what happened.

        Returns "wall" or "self" when the move kills the snake (the body
        does not change), "ate" when the head lands on the food (the snake
        grows by one, scores 10 and the food is removed) and "moved"
        otherwise. The tail cell is vacated during a normal move, so moving
        into it is allowed, but not while eating. Raises RuntimeError once
        the snake is dead.
        """
        if not self.alive:
            raise RuntimeError("the snake is dead")
        d_row, d_col = DELTAS[self.direction]
        head_row, head_col = self.body[0]
        new_head = (head_row + d_row, head_col + d_col)
        if not self.in_bounds(new_head):
            self.alive = False
            return "wall"
        growing = new_head == self.food
        blocking = self.body if growing else self.body[:-1]
        if new_head in blocking:
            self.alive = False
            return "self"
        self.body.insert(0, new_head)
        self.steps += 1
        if growing:
            self.score += FOOD_POINTS
            self.food = None
            return "ate"
        self.body.pop()
        return "moved"

    def free_cells(self) -> list[Cell]:
        """Cells with neither snake nor food, in row-major order."""
        taken = set(self.body)
        if self.food is not None:
            taken.add(self.food)
        return [
            (row, col)
            for row in range(self.height)
            for col in range(self.width)
            if (row, col) not in taken
        ]

    def render(self) -> list[str]:
        """One string per row: "H" head, "o" body, "*" food, "." empty."""
        rows = [["."] * self.width for _ in range(self.height)]
        if self.food is not None:
            rows[self.food[0]][self.food[1]] = "*"
        for row, col in self.body[1:]:
            rows[row][col] = "o"
        head_row, head_col = self.body[0]
        rows[head_row][head_col] = "H"
        return ["".join(row) for row in rows]


def run_moves(game: SnakeGame, moves: str) -> list[str]:
    """Apply a string of direction letters, one step per letter.

    Each letter is passed to turn() (ignored reversals still step forward)
    and then step() is called. Stops after the first fatal result. Returns
    the step results in order; an empty string gives [].
    """
    results = []
    for letter in moves:
        game.turn(letter)
        outcome = game.step()
        results.append(outcome)
        if outcome in ("wall", "self"):
            break
    return results
