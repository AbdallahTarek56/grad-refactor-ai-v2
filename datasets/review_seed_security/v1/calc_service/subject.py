"""Formula calculator: users type arithmetic formulas, save them and run them with variables.

Formulas are parsed with the ast module and evaluated by walking the tree: only numbers,
variable names, + - * / // % **, unary minus/plus and the functions in ALLOWED_FUNCTIONS
are accepted; anything else (attributes, calls of other names, strings, subscripts,
lambdas, comprehensions) raises ValueError. Nothing is ever passed to eval. A formula is at
most MAX_FORMULA characters and MAX_NODES tree nodes, exponents are at most MAX_EXPONENT
in size and results above MAX_RESULT in size are refused. Variable values typed by users are
read with ast.literal_eval and must be plain numbers. Saved formulas belong to their owner:
only the owner can read, run, change or delete them.
"""

from __future__ import annotations

import ast
import math
import operator
import re
import sqlite3

MAX_FORMULA = 200
MAX_NODES = 60
MAX_EXPONENT = 100
MAX_RESULT = 1e15
MAX_SAVED = 25
NAME_RE = re.compile(r"[a-z_][a-z0-9_]{0,31}")

ALLOWED_NODES = (
    ast.Expression, ast.BinOp, ast.UnaryOp, ast.Constant, ast.Name, ast.Load, ast.Call,
    ast.Add, ast.Sub, ast.Mult, ast.Div, ast.FloorDiv, ast.Mod, ast.Pow, ast.USub, ast.UAdd,
)
ALLOWED_FUNCTIONS = {"abs": abs, "round": round, "min": min, "max": max, "sqrt": math.sqrt}
BINARY = {
    ast.Add: operator.add, ast.Sub: operator.sub, ast.Mult: operator.mul, ast.Div: operator.truediv,
    ast.FloorDiv: operator.floordiv, ast.Mod: operator.mod, ast.Pow: operator.pow,
}


def parse_formula(text: str) -> ast.Expression:
    """Parse a formula and return its tree after checking every node.

    Empty or too long text, a syntax error, more than MAX_NODES nodes, a node type outside
    ALLOWED_NODES, a non-number constant or a call of anything but ALLOWED_FUNCTIONS by
    plain name raises ValueError.
    """
    if not text.strip() or len(text) > MAX_FORMULA:
        raise ValueError(f"formula must be 1 to {MAX_FORMULA} characters")
    try:
        tree = ast.parse(text.strip(), mode="eval")
    except SyntaxError as error:
        raise ValueError(f"formula is not valid: {error.msg}") from error
    nodes = list(ast.walk(tree))
    if len(nodes) > MAX_NODES:
        raise ValueError("formula is too complex")
    for node in nodes:
        if not isinstance(node, ALLOWED_NODES):
            raise ValueError(f"{type(node).__name__} is not allowed in a formula")
        if isinstance(node, ast.Constant) and not _is_number(node.value):
            raise ValueError("only numbers can appear in a formula")
        if isinstance(node, ast.Call) and not (isinstance(node.func, ast.Name) and node.func.id in ALLOWED_FUNCTIONS):
            raise ValueError("unknown function")
    return tree


def parse_number(text: str) -> float | int:
    """Read a number typed by a user ("12", "-3.5", "1e3") with ast.literal_eval; anything else is ValueError."""
    try:
        value = ast.literal_eval(text.strip())
    except (ValueError, SyntaxError, TypeError, MemoryError, RecursionError) as error:
        raise ValueError(f"{text!r} is not a number") from error
    if not _is_number(value):
        raise ValueError(f"{text!r} is not a number")
    return value


def _is_number(value: object) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def _check_size(value: float | int) -> float | int:
    if abs(value) > MAX_RESULT:
        raise ValueError("result is too large")
    return value


def _evaluate(node: ast.AST, variables: dict[str, float | int]) -> float | int:
    if isinstance(node, ast.Expression):
        return _evaluate(node.body, variables)
    if isinstance(node, ast.Constant):
        return node.value
    if isinstance(node, ast.Name):
        if node.id not in variables:
            raise ValueError(f"unknown variable {node.id!r}")
        return variables[node.id]
    if isinstance(node, ast.UnaryOp):
        operand = _evaluate(node.operand, variables)
        return -operand if isinstance(node.op, ast.USub) else +operand
    if isinstance(node, ast.Call):
        args = [_evaluate(arg, variables) for arg in node.args]
        return _check_size(ALLOWED_FUNCTIONS[node.func.id](*args))
    left, right = _evaluate(node.left, variables), _evaluate(node.right, variables)
    if isinstance(node.op, ast.Pow) and abs(right) > MAX_EXPONENT:
        raise ValueError("exponent is too large")
    return _check_size(BINARY[type(node.op)](left, right))


def calculate(text: str, variables: dict[str, float | int] | None = None) -> float | int:
    """Parse and evaluate a formula with the given variables and return the result.

    Parse errors as in parse_formula; unknown variables, division by zero, bad function
    arguments, too large exponents or results raise ValueError.
    """
    tree = parse_formula(text)
    try:
        return _evaluate(tree, dict(variables or {}))
    except (ZeroDivisionError, OverflowError, TypeError) as error:
        raise ValueError(f"cannot calculate: {error}") from error


class FormulaBook:
    """Saved formulas in SQLite, each owned by one user."""

    def __init__(self, db: str = ":memory:") -> None:
        self.conn = sqlite3.connect(db)
        self.conn.execute("CREATE TABLE IF NOT EXISTS formulas (id INTEGER PRIMARY KEY, owner TEXT, name TEXT, body TEXT)")

    def _owned(self, formula_id: int, user: str) -> tuple[str, str]:
        row = self.conn.execute("SELECT owner, name, body FROM formulas WHERE id = ?", (formula_id,)).fetchone()
        if row is None:
            raise KeyError(f"no formula {formula_id}")
        if row[0] != user:
            raise PermissionError("this formula belongs to another user")
        return row[1], row[2]

    def save(self, owner: str, name: str, body: str) -> int:
        """Check and store a formula under a lower-case name, returning its id.

        A bad name (NAME_RE), a formula rejected by parse_formula or more than MAX_SAVED
        formulas for the owner raise ValueError.
        """
        if not NAME_RE.fullmatch(name):
            raise ValueError("formula names are lower-case letters, digits and _")
        parse_formula(body)
        count = self.conn.execute("SELECT COUNT(*) FROM formulas WHERE owner = ?", (owner,)).fetchone()[0]
        if count >= MAX_SAVED:
            raise ValueError("too many saved formulas")
        cursor = self.conn.execute("INSERT INTO formulas (owner, name, body) VALUES (?, ?, ?)", (owner, name, body))
        return int(cursor.lastrowid)

    def list_for(self, owner: str) -> list[tuple[int, str, str]]:
        """Return (id, name, formula) of the owner's formulas in id order."""
        rows = self.conn.execute("SELECT id, name, body FROM formulas WHERE owner = ? ORDER BY id", (owner,))
        return rows.fetchall()

    def run(self, formula_id: int, user: str, raw_values: dict[str, str]) -> float | int:
        """Run a saved formula with variable values given as text (read by parse_number); owner only."""
        _, body = self._owned(formula_id, user)
        values = {name: parse_number(text) for name, text in raw_values.items()}
        return calculate(body, values)

    def update(self, formula_id: int, user: str, body: str) -> None:
        """Replace a saved formula's text after checking it; owner only (PermissionError)."""
        self._owned(formula_id, user)
        parse_formula(body)
        self.conn.execute("UPDATE formulas SET body = ? WHERE id = ?", (body, formula_id))

    def delete(self, formula_id: int, user: str) -> None:
        """Delete a saved formula; owner only (PermissionError), KeyError if unknown."""
        self._owned(formula_id, user)
        self.conn.execute("DELETE FROM formulas WHERE id = ?", (formula_id,))
