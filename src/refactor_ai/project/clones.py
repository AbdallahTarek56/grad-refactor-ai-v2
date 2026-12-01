"""Copy-pasted code: the same statement sequence in two functions, or twice in one.

Each function becomes a sequence of units in source order: one per simple statement, one
for the header of each compound statement (`if x > 0:`, `for row in rows:`) and markers for
`else` and the end of a block, so a match follows the code's structure. A unit's key is its
syntax tree with local names renamed in order of appearance and literals replaced by their
type, so copies that differ only in variable names, messages or numbers still match
(type-2 clones). Equal runs of units are found from shared seeds of a few units, extended
as far as they stay equal, and runs between the same two functions separated by at most
`MAX_GAP` differing units are joined (a copy with one line changed is still a copy).

A clone is reported when it holds at least `MIN_STATEMENTS` statements and `MIN_TOKENS`
tokens; two whole function bodies that match need only `WHOLE_MIN_STATEMENTS` and
`WHOLE_MIN_TOKENS`, since a duplicated helper is a clone even when it is short. Test files
are not checked: tests repeat setup on purpose.
"""

from __future__ import annotations

import ast
import copy
import hashlib
import io
import tokenize
from collections import defaultdict
from collections.abc import Iterable, Mapping
from dataclasses import dataclass

MIN_STATEMENTS = 6
MIN_TOKENS = 50
WHOLE_MIN_STATEMENTS = 2
WHOLE_MIN_TOKENS = 30
SEED_UNITS = 3
MAX_GAP = 2
MAX_SEED_PLACES = 25  # a seed found in more places than this is boilerplate, not a clone

_SKIPPED_TOKENS = {
    tokenize.NL,
    tokenize.NEWLINE,
    tokenize.INDENT,
    tokenize.DEDENT,
    tokenize.ENDMARKER,
    tokenize.COMMENT,
}


@dataclass(frozen=True)
class Place:
    file: str
    symbol: str
    line_start: int
    line_end: int


@dataclass(frozen=True)
class Clone:
    first: Place
    second: Place
    statements: int
    tokens: int
    whole: bool  # both places are a whole function body


@dataclass(frozen=True)
class _Unit:
    key: str
    line: int
    end_line: int
    statement: bool
    tokens: int


@dataclass
class _Function:
    file: str
    qualname: str
    units: list[_Unit]
    is_async: bool


class _Normalizer(ast.NodeTransformer):
    """Rename the function's local names in order of appearance and literals by type."""

    def __init__(self, local: set[str]) -> None:
        self.local = local
        self.names: dict[str, str] = {}

    def _rename(self, name: str) -> str:
        if name not in self.local:
            return name
        return self.names.setdefault(name, f"_v{len(self.names)}")

    def visit_Name(self, node: ast.Name) -> ast.AST:
        return ast.copy_location(ast.Name(id=self._rename(node.id), ctx=node.ctx), node)

    def visit_arg(self, node: ast.arg) -> ast.AST:
        node.arg = self._rename(node.arg)
        node.annotation = None
        return node

    def visit_Constant(self, node: ast.Constant) -> ast.AST:
        value = node.value
        if value is None or isinstance(value, bool) or value is Ellipsis:
            return node
        return ast.copy_location(ast.Constant(value=type(value).__name__), node)


def _local_names(function: ast.FunctionDef | ast.AsyncFunctionDef) -> set[str]:
    names = {a.arg for a in ast.walk(function.args) if isinstance(a, ast.arg)}
    for node in ast.walk(function):
        if isinstance(node, ast.Name) and isinstance(node.ctx, (ast.Store, ast.Del)):
            names.add(node.id)
        elif isinstance(node, ast.ExceptHandler) and node.name:
            names.add(node.name)
        elif isinstance(node, ast.arg):
            names.add(node.arg)
        elif isinstance(node, (ast.MatchAs, ast.MatchStar)) and node.name:
            names.add(node.name)
    return names


def _key(parts: Iterable[ast.AST | str], local: set[str]) -> str:
    normalizer = _Normalizer(local)
    text = []
    for part in parts:
        if isinstance(part, str):
            text.append(part)
        else:
            text.append(ast.dump(normalizer.visit(copy.deepcopy(part)), include_attributes=False))
    return hashlib.sha1("|".join(text).encode("utf-8"), usedforsecurity=False).hexdigest()[:16]


def _tokens(text: str | None) -> int:
    if not text:
        return 0
    try:
        return sum(
            1
            for token in tokenize.generate_tokens(io.StringIO(text).readline)
            if token.type not in _SKIPPED_TOKENS
        )
    except (tokenize.TokenError, IndentationError, SyntaxError):
        return len(text.split())


_BLOCKS = ("body", "orelse", "finalbody")


def _units(statements: list[ast.stmt], source: str, local: set[str]) -> list[_Unit]:
    units: list[_Unit] = []
    for statement in statements:
        children = [name for name in _BLOCKS if getattr(statement, name, None)]
        handlers = getattr(statement, "handlers", None) or []
        cases = getattr(statement, "cases", None) or []
        nested_scope = isinstance(statement, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef))
        if nested_scope or not (children or handlers or cases):
            text = ast.get_source_segment(source, statement)
            units.append(
                _Unit(
                    _key([statement], local),
                    statement.lineno,
                    statement.end_lineno or statement.lineno,
                    True,
                    _tokens(text),
                )
            )
            continue
        header = [
            value
            for name, value in ast.iter_fields(statement)
            if name not in (*_BLOCKS, "handlers", "cases", "type_comment")
        ]
        parts: list[ast.AST | str] = [type(statement).__name__]
        for value in header:
            parts.extend(value if isinstance(value, list) else [value])
        first_child = min(
            (
                block[0].lineno
                for block in (
                    getattr(statement, "body", None) or [],
                    *(h.body for h in handlers),
                    *(c.body for c in cases),
                )
                if block
            ),
            default=statement.lineno + 1,
        )
        header_end = max(statement.lineno, first_child - 1)
        header_text = "\n".join(source.splitlines()[statement.lineno - 1 : header_end])
        units.append(
            _Unit(
                _key(parts, local), statement.lineno, header_end, True, _tokens(header_text.strip())
            )
        )
        units += _units(getattr(statement, "body", None) or [], source, local)
        for handler in handlers:
            parts = ["except", *([handler.type] if handler.type else [])]
            units.append(_Unit(_key(parts, local), handler.lineno, handler.lineno, True, 2))
            units += _units(handler.body, source, local)
        for case in cases:
            key = _key(["case", case.pattern], local)
            units.append(_Unit(key, case.pattern.lineno, case.pattern.lineno, True, 3))
            units += _units(case.body, source, local)
        for name in ("orelse", "finalbody"):
            block = getattr(statement, name, None)
            if block:
                units.append(_Unit(name, block[0].lineno, block[0].lineno, False, 1))
                units += _units(block, source, local)
        units.append(_Unit("end", 0, 0, False, 0))
    return units


def _functions(file: str, tree: ast.Module, source: str) -> list[_Function]:
    found: list[_Function] = []

    def visit(node: ast.AST, prefix: str) -> None:
        for child in ast.iter_child_nodes(node):
            if isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef)):
                qualname = f"{prefix}{child.name}"
                body = child.body
                if (
                    body
                    and isinstance(body[0], ast.Expr)
                    and isinstance(body[0].value, ast.Constant)
                    and isinstance(body[0].value.value, str)
                ):
                    body = body[1:]
                units = _units(body, source, _local_names(child))
                while units and not units[-1].statement:
                    units.pop()  # the end markers of the last statements
                is_async = isinstance(child, ast.AsyncFunctionDef)
                found.append(_Function(file, qualname, units, is_async))
                visit(child, f"{qualname}.<locals>.")
            elif isinstance(child, ast.ClassDef):
                visit(child, f"{prefix}{child.name}.")
            else:
                visit(child, prefix)

    visit(tree, "")
    return found


@dataclass
class _Run:
    """Equal units of functions a and b: a_start..a_end and b_start..b_end (exclusive)."""

    a: int  # function index
    a_start: int
    a_end: int
    b: int
    b_start: int
    b_end: int
    matched: list[int]  # positions (in a) of the units that are equal


def _place(function: _Function, start: int, stop: int) -> Place | None:
    units = [u for u in function.units[start:stop] if u.statement]
    if not units:
        return None
    return Place(
        function.file,
        function.qualname,
        min(u.line for u in units),
        max(u.end_line for u in units),
    )


def find_clones(sources: Mapping[str, str], skip: Iterable[str] = ()) -> list[Clone]:
    """Clones in the modules of `sources` (file -> text), except the files in `skip`."""
    skipped = set(skip)
    functions: list[_Function] = []
    for file, source in sorted(sources.items()):
        if file in skipped:
            continue
        try:
            tree = ast.parse(source)
        except (SyntaxError, ValueError, RecursionError):
            continue
        functions += [f for f in _functions(file, tree, source) if f.units]
    seeds: dict[tuple[str, ...], list[tuple[int, int]]] = defaultdict(list)
    for number, function in enumerate(functions):
        keys = [u.key for u in function.units]
        for position in range(len(keys) - SEED_UNITS + 1):
            seeds[tuple(keys[position : position + SEED_UNITS])].append((number, position))
    runs: list[_Run] = []
    for places in seeds.values():
        if len(places) < 2 or len(places) > MAX_SEED_PLACES:
            continue
        for index, (a, i) in enumerate(places):
            for b, j in places[index + 1 :]:
                run = _extend(functions, a, i, b, j)
                if run is not None:
                    runs.append(run)
    # Short functions are compared whole: they may be shorter than a seed.
    bodies: dict[tuple[str, ...], list[int]] = defaultdict(list)
    for number, function in enumerate(functions):
        if sum(u.statement for u in function.units) >= WHOLE_MIN_STATEMENTS:
            bodies[tuple(u.key for u in function.units)].append(number)
    whole = [
        _Run(a, 0, len(functions[a].units), b, 0, len(functions[b].units), [*range(len(key))])
        for key, numbers in bodies.items()
        for index, a in enumerate(numbers)
        for b in numbers[index + 1 :]
    ]
    return _report(functions, _join_gaps(runs) + whole)


def _extend(functions: list[_Function], a: int, i: int, b: int, j: int) -> _Run | None:
    """The maximal equal run that starts at unit i of a and unit j of b, or None when the
    units just before are equal too (the run that starts there covers this one)."""
    first, second = functions[a].units, functions[b].units
    if i > 0 and j > 0 and first[i - 1].key == second[j - 1].key:
        return None
    length = 0
    while (
        i + length < len(first)
        and j + length < len(second)
        and first[i + length].key == second[j + length].key
        and (a != b or i + length < j)  # two copies in one function must not overlap
    ):
        length += 1
    if length < SEED_UNITS:
        return None
    return _Run(a, i, i + length, b, j, j + length, list(range(i, i + length)))


def _join_gaps(runs: list[_Run]) -> list[_Run]:
    """Join runs between the same two functions that follow each other with a short gap of
    differing units on both sides (a copy with a line changed, added or removed)."""
    by_pair: dict[tuple[int, int], list[_Run]] = defaultdict(list)
    for run in runs:
        by_pair[(run.a, run.b)].append(run)
    joined: list[_Run] = []
    for pair_runs in by_pair.values():
        pair_runs.sort(key=lambda r: (r.a_start, r.b_start))
        current: _Run | None = None
        for run in pair_runs:
            if current is not None:
                gap_a = run.a_start - current.a_end
                gap_b = run.b_start - current.b_end
                if 0 <= gap_a <= MAX_GAP and 0 <= gap_b <= MAX_GAP:
                    current.matched += run.matched
                    current.a_end, current.b_end = run.a_end, run.b_end
                    continue
                joined.append(current)
            current = _Run(
                run.a, run.a_start, run.a_end, run.b, run.b_start, run.b_end, list(run.matched)
            )
        if current is not None:
            joined.append(current)
    return joined


def _report(functions: list[_Function], runs: list[_Run]) -> list[Clone]:
    """The clones large enough to report, largest first. A clone whose two places both
    overlap places already reported is left out, so three copies give two clones, not three.
    A sync function and its async twin are left out too: they cannot share one body."""
    clones: list[Clone] = []
    taken: list[Place] = []
    for run in sorted(runs, key=lambda r: -len(r.matched)):
        first, second = functions[run.a], functions[run.b]
        if first.is_async != second.is_async:
            continue
        units = [first.units[p] for p in run.matched]
        statements = sum(u.statement for u in units)
        tokens = sum(u.tokens for u in units)
        whole = (
            run.a_start == 0
            and run.b_start == 0
            and run.a_end == len(first.units)
            and run.b_end == len(second.units)
        )
        small = statements < MIN_STATEMENTS or tokens < MIN_TOKENS
        if small and not (
            whole and statements >= WHOLE_MIN_STATEMENTS and tokens >= WHOLE_MIN_TOKENS
        ):
            continue
        a = _place(first, run.a_start, run.a_end)
        b = _place(second, run.b_start, run.b_end)
        if a is None or b is None:
            continue
        if any(_overlap(a, x) for x in taken) and any(_overlap(b, y) for y in taken):
            continue
        taken += [a, b]
        clones.append(Clone(a, b, statements, tokens, whole))
    return sorted(clones, key=lambda c: (c.first.file, c.first.line_start, c.second.file))


def _overlap(one: Place, other: Place) -> bool:
    return (
        one.file == other.file
        and one.line_start <= other.line_end
        and other.line_start <= one.line_end
    )
