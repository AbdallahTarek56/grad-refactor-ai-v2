"""Project rules that ruff's stable rules do not cover, checked on the syntax tree only.

- iterated-list-mutated: a `for` loop over a name whose body removes, inserts or appends
  items of that same list (items are skipped or the loop never ends).
- identity-comparison-of-computed-value: `is` or `is not` between values that are built at
  run time, such as a string made by concatenation, so the result depends on object
  identity rather than equality.
- value-never-used: a local variable that is only ever updated from itself (`x = x + 1`)
  and never read for anything else.
- unreachable-code: statements after a `return`, `raise`, `break` or `continue` in the same
  block, or after a statement whose every branch leaves the block.
- constant-condition: an `if` or `while` whose condition is a literal, so one branch never
  runs (`if False:`, the `else` of `if True:`).
- shadowed-branch: an `elif` whose condition an earlier condition of the same chain already
  covers (the same test, or a numeric range inside an earlier one), or an `except` clause
  for an exception that an earlier clause already catches.
- path-traversal: a file path joined from a text parameter (a name the caller passes in)
  that is opened, written, deleted or returned without any check that it stays inside the
  intended folder, so `../` or an absolute name reaches other files.
- unescaped-html: HTML built with an f-string, `%`, `.format` or `+` that inserts a text
  parameter (or a text field of a parameter) without `html.escape`.

The two security rules follow the values inside one function only (a simple taint check):
the sources are parameters annotated `str` or not annotated, and the text fields of
parameters whose class the project defines (`ProjectFacts`).
"""

from __future__ import annotations

import ast
import builtins
import re
from collections.abc import Callable, Iterable, Iterator, Mapping
from dataclasses import dataclass, field

MUTATING_METHODS = frozenset({"remove", "pop", "append", "insert", "extend", "clear"})
_IDENTITY_SAFE = (type(None), bool, type(Ellipsis))


@dataclass(frozen=True)
class RuleHit:
    rule: str
    line: int
    end_line: int
    message: str
    # A title that names the place, when the rule can be more precise than its default.
    title: str = ""


@dataclass(frozen=True)
class ProjectFacts:
    """What the rules know about the whole project: per class name, its fields that hold text
    (annotated `str`, or set in `__init__` from a `str` parameter, or a `str` property)."""

    text_fields: Mapping[str, frozenset[str]] = field(default_factory=dict)


def _functions(tree: ast.AST):
    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            yield node


def _own_nodes(function: ast.AST):
    """Nodes of a function body, without descending into nested functions or classes."""
    stack = list(ast.iter_child_nodes(function))
    while stack:
        node = stack.pop()
        yield node
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef, ast.Lambda)):
            continue
        stack.extend(ast.iter_child_nodes(node))


def iterated_list_mutated(tree: ast.AST) -> list[RuleHit]:
    hits = []
    for loop in ast.walk(tree):
        if not isinstance(loop, (ast.For, ast.AsyncFor)) or not isinstance(loop.iter, ast.Name):
            continue
        name = loop.iter.id
        for node in (n for statement in loop.body for n in ast.walk(statement)):
            mutated = (
                isinstance(node, ast.Call)
                and isinstance(node.func, ast.Attribute)
                and node.func.attr in MUTATING_METHODS
                and isinstance(node.func.value, ast.Name)
                and node.func.value.id == name
            ) or (
                isinstance(node, ast.Delete)
                and any(
                    isinstance(target, ast.Subscript)
                    and isinstance(target.value, ast.Name)
                    and target.value.id == name
                    for target in node.targets
                )
            )
            if mutated:
                hits.append(
                    RuleHit(
                        "iterated-list-mutated",
                        node.lineno,
                        node.end_lineno or node.lineno,
                        f"`{name}` is changed while the `for` loop at line {loop.lineno} iterates "
                        "over it, so items are skipped or the loop does not end.",
                    )
                )
                break
    return hits


def _built_at_run_time(value: ast.expr) -> bool:
    if isinstance(value, ast.JoinedStr):
        return True
    if isinstance(value, ast.BinOp) and isinstance(value.op, (ast.Add, ast.Mod, ast.Mult)):
        return any(
            isinstance(side, (ast.JoinedStr, ast.Constant))
            and isinstance(getattr(side, "value", ""), (str, bytes))
            or _built_at_run_time(side)
            for side in (value.left, value.right)
        )
    if isinstance(value, ast.Call):
        func = value.func
        if isinstance(func, ast.Name) and func.id in ("str", "repr", "format", "int", "float"):
            return True
        if isinstance(func, ast.Attribute) and func.attr in (
            "format",
            "join",
            "lower",
            "upper",
            "strip",
            "replace",
        ):
            return True
    return False


def identity_comparison_of_computed_value(tree: ast.AST) -> list[RuleHit]:
    hits = []
    for function in _functions(tree):
        built: set[str] = set()
        for node in _own_nodes(function):
            if isinstance(node, ast.Assign) and _built_at_run_time(node.value):
                built.update(t.id for t in node.targets if isinstance(t, ast.Name))
        for node in _own_nodes(function):
            if not isinstance(node, ast.Compare):
                continue
            operands = [node.left, *node.comparators]
            for op, left, right in zip(node.ops, operands, operands[1:], strict=False):
                if not isinstance(op, (ast.Is, ast.IsNot)):
                    continue
                sides = (left, right)
                if any(
                    isinstance(side, ast.Constant) and isinstance(side.value, _IDENTITY_SAFE)
                    for side in sides
                ):
                    continue
                if any(
                    _built_at_run_time(side) or (isinstance(side, ast.Name) and side.id in built)
                    for side in sides
                ):
                    hits.append(
                        RuleHit(
                            "identity-comparison-of-computed-value",
                            node.lineno,
                            node.end_lineno or node.lineno,
                            "`is` compares object identity, but one side is a value built at run "
                            "time; use `==` to compare the values.",
                        )
                    )
                    break
    return hits


def value_never_used(tree: ast.AST) -> list[RuleHit]:
    hits = []
    for function in _functions(tree):
        argument_names = {a.arg for a in ast.walk(function.args) if isinstance(a, ast.arg)}
        declared_elsewhere: set[str] = set()
        loads: dict[str, list[ast.Name]] = {}
        self_updates: dict[str, list[ast.stmt]] = {}
        # Reads in nested functions count too: a closure may use the value.
        for node in ast.walk(function):
            if isinstance(node, ast.Name) and isinstance(node.ctx, ast.Load):
                loads.setdefault(node.id, []).append(node)
        for node in _own_nodes(function):
            if isinstance(node, (ast.Global, ast.Nonlocal)):
                declared_elsewhere.update(node.names)
            elif isinstance(node, ast.AugAssign) and isinstance(node.target, ast.Name):
                self_updates.setdefault(node.target.id, []).append(node)
            elif (
                isinstance(node, ast.Assign)
                and len(node.targets) == 1
                and isinstance(node.targets[0], ast.Name)
            ):
                name = node.targets[0].id
                if any(isinstance(n, ast.Name) and n.id == name for n in ast.walk(node.value)):
                    self_updates.setdefault(name, []).append(node)
        for name, updates in self_updates.items():
            if name in argument_names or name in declared_elsewhere or name.startswith("_"):
                continue
            inside = {
                id(n)
                for update in updates
                for n in ast.walk(update.value)
                if isinstance(n, ast.Name) and n.id == name
            }
            other_loads = [n for n in loads.get(name, []) if id(n) not in inside]
            if not other_loads:
                first = updates[0]
                hits.append(
                    RuleHit(
                        "value-never-used",
                        first.lineno,
                        first.end_lineno or first.lineno,
                        f"`{name}` is only ever updated from itself and never read, so the "
                        "computation has no effect.",
                    )
                )
    return hits


# --- dead code: unreachable statements and branches that never run ------------------------

_STOPS = {ast.Return: "return", ast.Raise: "raise", ast.Continue: "continue", ast.Break: "break"}
_LOOPS = (ast.For, ast.AsyncFor, ast.While)
_SCOPES = (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef, ast.Lambda)


def _blocks(tree: ast.AST) -> Iterator[list[ast.stmt]]:
    """Every statement list in the tree: bodies, `else` branches, handlers and `finally`."""
    for node in ast.walk(tree):
        for name in ("body", "orelse", "finalbody"):
            block = getattr(node, name, None)
            if isinstance(block, list) and block and isinstance(block[0], ast.stmt):
                yield block


def _constant_truth(test: ast.expr) -> bool | None:
    """The truth value of a literal condition (`False`, `0`, `not True`), else None."""
    if isinstance(test, ast.Constant) and test.value is not Ellipsis:
        return bool(test.value)
    if isinstance(test, ast.UnaryOp) and isinstance(test.op, ast.Not):
        inner = _constant_truth(test.operand)
        return None if inner is None else not inner
    return None


def _loop_breaks(loop: ast.While) -> bool:
    """Whether a `break` belongs to this loop (not to a loop or function nested in it)."""
    stack: list[ast.AST] = [*loop.body, *loop.orelse]
    while stack:
        node = stack.pop()
        if isinstance(node, ast.Break):
            return True
        if not isinstance(node, (*_LOOPS, *_SCOPES)):
            stack.extend(ast.iter_child_nodes(node))
    return False


def _leaves(statement: ast.stmt) -> bool:
    """Whether control never reaches the statement after this one.

    A `with` block is not followed: its context manager may swallow an exception.
    """
    if isinstance(statement, tuple(_STOPS)):
        return True
    if isinstance(statement, ast.If):
        return _block_leaves(statement.body) and _block_leaves(statement.orelse)
    if isinstance(statement, ast.While):
        return _constant_truth(statement.test) is True and not _loop_breaks(statement)
    if isinstance(statement, (ast.Try, ast.TryStar)):
        if statement.finalbody and _block_leaves(statement.finalbody):
            return True
        normal = _block_leaves(statement.body) or _block_leaves(statement.orelse)
        return normal and all(_block_leaves(handler.body) for handler in statement.handlers)
    return False


def _block_leaves(block: list[ast.stmt]) -> bool:
    return bool(block) and any(_leaves(statement) for statement in block)


def _why_leaves(statement: ast.stmt) -> str:
    for kind, word in _STOPS.items():
        if isinstance(statement, kind):
            return f"the `{word}` at line {statement.lineno}"
    if isinstance(statement, ast.While):
        return f"the endless `while` loop at line {statement.lineno}"
    word = "try" if isinstance(statement, (ast.Try, ast.TryStar)) else "if"
    return f"the `{word}` at line {statement.lineno}, whose every branch leaves the block"


def _generator_marker(rest: list[ast.stmt]) -> bool:
    """`return` followed by a bare `yield`: the usual way to make an empty generator."""
    return (
        len(rest) == 1
        and isinstance(rest[0], ast.Expr)
        and isinstance(rest[0].value, (ast.Yield, ast.YieldFrom))
    )


def _scope_names(tree: ast.AST) -> dict[int, str]:
    """For each statement in a function, the function's name (for titles)."""
    names: dict[int, str] = {}
    for function in _functions(tree):
        for node in _own_nodes(function):
            names[id(node)] = function.name
    return names


def unreachable_code(tree: ast.AST) -> list[RuleHit]:
    hits: list[RuleHit] = []
    owners = _scope_names(tree)
    reported: list[tuple[int, int]] = []
    for block in _blocks(tree):
        for position, statement in enumerate(block[:-1]):
            if not _leaves(statement):
                continue
            rest = block[position + 1 :]
            if _generator_marker(rest):
                break
            line, end = rest[0].lineno, rest[-1].end_lineno or rest[-1].lineno
            if any(start <= line <= stop for start, stop in reported):
                break
            reported.append((line, end))
            owner = owners.get(id(statement))
            where = f" in `{owner}`" if owner else ""
            lines = (
                f"Line {line}{where} comes" if line == end else f"Lines {line}-{end}{where} come"
            )
            hits.append(
                RuleHit(
                    "unreachable-code",
                    line,
                    end,
                    f"{lines} after {_why_leaves(statement)} in the same block, so "
                    f"{'it' if line == end else 'they'} can never run.",
                    title=f"Unreachable code{where}",
                )
            )
            break
    return hits


def constant_condition(tree: ast.AST) -> list[RuleHit]:
    hits = []
    owners = _scope_names(tree)
    for node in ast.walk(tree):
        if not isinstance(node, (ast.If, ast.While)):
            continue
        truth = _constant_truth(node.test)
        if truth is None or (isinstance(node, ast.While) and truth):
            continue
        keyword = "while" if isinstance(node, ast.While) else "if"
        condition = ast.unparse(node.test)
        if truth is False:
            dead = node.body
            what = f"the body of `{keyword} {condition}:`"
        elif node.orelse:
            dead = node.orelse
            what = f"the `else` branch of `if {condition}:`"
        else:
            continue
        line = node.lineno if truth is False else dead[0].lineno
        end = dead[-1].end_lineno or dead[-1].lineno
        owner = owners.get(id(node))
        where = f" in `{owner}`" if owner else ""
        span = f"line {end}" if dead[0].lineno == end else f"lines {dead[0].lineno}-{end}"
        hits.append(
            RuleHit(
                "constant-condition",
                line,
                end,
                f"The condition `{condition}` at line {node.lineno}{where} is a constant, so "
                f"{what} ({span}) never runs.",
                title=f"Branch that never runs{where}",
            )
        )
    return hits


_FLIP = {ast.Lt: ast.Gt, ast.LtE: ast.GtE, ast.Gt: ast.Lt, ast.GtE: ast.LtE, ast.Eq: ast.Eq}
_INF = float("inf")


def _number(node: ast.expr) -> float | None:
    if isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.USub):
        inner = _number(node.operand)
        return None if inner is None else -inner
    if isinstance(node, ast.Constant) and type(node.value) in (int, float):
        return float(node.value)
    return None


def _pure(node: ast.expr) -> bool:
    """An expression without calls or assignments, so evaluating it twice gives the same."""
    return not any(
        isinstance(n, (ast.Call, ast.NamedExpr, ast.Await, ast.Yield, ast.YieldFrom))
        for n in ast.walk(node)
    )


Interval = tuple[float, bool, float, bool]  # low, low included, high, high included


def _bound(op: ast.cmpop, value: float) -> Interval | None:
    if isinstance(op, ast.Lt):
        return (-_INF, False, value, False)
    if isinstance(op, ast.LtE):
        return (-_INF, False, value, True)
    if isinstance(op, ast.Gt):
        return (value, False, _INF, False)
    if isinstance(op, ast.GtE):
        return (value, True, _INF, False)
    if isinstance(op, ast.Eq):
        return (value, True, value, True)
    return None


def _intersect(a: Interval, b: Interval) -> Interval:
    low = max((a[0], a[1]), (b[0], b[1]), key=lambda x: (x[0], not x[1]))
    high = min((a[2], a[3]), (b[2], b[3]), key=lambda x: (x[0], x[1]))
    return (low[0], low[1], high[0], high[1])


def _range_test(test: ast.expr) -> tuple[str, Interval] | None:
    """`x < 5`, `5 <= x`, `0 <= x < 10` as (the compared expression, its interval)."""
    if not isinstance(test, ast.Compare) or not _pure(test):
        return None
    operands = [test.left, *test.comparators]
    subject: ast.expr | None = None
    interval: Interval = (-_INF, False, _INF, False)
    for op, left, right in zip(test.ops, operands, operands[1:], strict=False):
        if type(op) not in _FLIP:
            return None
        left_value, right_value = _number(left), _number(right)
        if left_value is None and right_value is not None:
            side, bound = left, _bound(op, right_value)
        elif right_value is None and left_value is not None:
            side, bound = right, _bound(_FLIP[type(op)](), left_value)
        else:
            return None
        if subject is not None and ast.dump(side) != ast.dump(subject):
            return None
        subject = side
        interval = _intersect(interval, bound)  # type: ignore[arg-type]
    if subject is None:
        return None
    return ast.dump(subject), interval


def _covers(outer: Interval, inner: Interval) -> bool:
    low_ok = outer[0] < inner[0] or (outer[0] == inner[0] and (outer[1] or not inner[1]))
    high_ok = outer[2] > inner[2] or (outer[2] == inner[2] and (outer[3] or not inner[3]))
    return low_ok and high_ok


def _merge(intervals: list[Interval]) -> list[Interval]:
    """The union of intervals as disjoint intervals (touching ends are joined)."""
    ordered = sorted(intervals, key=lambda i: (i[0], not i[1]))
    merged: list[Interval] = []
    for interval in ordered:
        if merged:
            last = merged[-1]
            touching = interval[0] < last[2] or (
                interval[0] == last[2] and (interval[1] or last[3])
            )
            if touching:
                high = max((last[2], last[3]), (interval[2], interval[3]))
                merged[-1] = (last[0], last[1], high[0], high[1])
                continue
        merged.append(interval)
    return merged


def _if_chains(tree: ast.AST) -> Iterator[list[ast.If]]:
    """Each `if`/`elif` chain once, as the list of its `If` nodes."""
    inner: set[int] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.If) and id(node) not in inner:
            chain = [node]
            while len(chain[-1].orelse) == 1 and isinstance(chain[-1].orelse[0], ast.If):
                chain.append(chain[-1].orelse[0])
                inner.add(id(chain[-1]))
            yield chain


def _builtin_exception(node: ast.expr | None) -> list[type] | None:
    """The built-in exception classes an `except` clause names, or None if it names others."""
    names = node.elts if isinstance(node, ast.Tuple) else [node]
    found = []
    for name in names:
        if not isinstance(name, ast.Name):
            return None
        value = getattr(builtins, name.id, None)
        if not (isinstance(value, type) and issubclass(value, BaseException)):
            return None
        found.append(value)
    return found


def shadowed_branch(tree: ast.AST) -> list[RuleHit]:
    hits = []
    owners = _scope_names(tree)
    for chain in _if_chains(tree):
        seen: list[tuple[ast.If, str | None, tuple[str, Interval] | None]] = []
        for branch in chain:
            test = branch.test
            same = ast.dump(test) if _pure(test) else None
            ranged = _range_test(test)
            earlier = next((b for b, dump, _ in seen if same and dump == same), None)
            if earlier is None and ranged is not None:
                before = [r[1] for _, _, r in seen if r is not None and r[0] == ranged[0]]
                if any(_covers(union, ranged[1]) for union in _merge(before)):
                    earlier = next(b for b, _, r in seen if r is not None and r[0] == ranged[0])
            seen.append((branch, same, ranged))
            if earlier is None:
                continue
            end = branch.body[-1].end_lineno or branch.body[-1].lineno
            owner = owners.get(id(chain[0]))
            where = f" in `{owner}`" if owner else ""
            hits.append(
                RuleHit(
                    "shadowed-branch",
                    test.lineno,
                    end,
                    f"The branch `elif {ast.unparse(test)}` at line {test.lineno}{where} never "
                    f"runs: every value it accepts is already taken by the earlier condition "
                    f"`{ast.unparse(earlier.test)}` at line {earlier.test.lineno}.",
                    title=f"Branch that never runs{where}",
                )
            )
    for node in ast.walk(tree):
        if not isinstance(node, (ast.Try, ast.TryStar)):
            continue
        caught: list[tuple[ast.ExceptHandler, list[type]]] = []
        for handler in node.handlers:
            classes = _builtin_exception(handler.type) if handler.type is not None else None
            if classes is None:
                continue
            earlier = next(
                (
                    h
                    for h, wide in caught
                    if all(any(issubclass(c, w) for w in wide) for c in classes)
                ),
                None,
            )
            caught.append((handler, classes))
            if earlier is None:
                continue
            end = handler.body[-1].end_lineno or handler.body[-1].lineno
            owner = owners.get(id(node))
            where = f" in `{owner}`" if owner else ""
            hits.append(
                RuleHit(
                    "shadowed-branch",
                    handler.lineno,
                    end,
                    f"`except {ast.unparse(handler.type)}` at line {handler.lineno}{where} never "
                    f"runs: `except {ast.unparse(earlier.type)}` at line {earlier.lineno} "
                    "already catches these exceptions.",
                    title=f"Exception handler that never runs{where}",
                )
            )
    return hits


# --- security: values that flow from a parameter into a path or into HTML --------------------

_TEXT_TYPES = frozenset({"str", "AnyStr", "LiteralString", "typing.AnyStr", "typing.LiteralString"})
_TYPE_WRAPPERS = frozenset({"None", "Optional", "typing.Optional", "Union", "typing.Union"})


def _annotation_parts(annotation: ast.expr | None) -> set[str]:
    if annotation is None:
        return set()
    text = ast.unparse(annotation).replace(" ", "").strip("'\"")
    return {part for part in re.split(r"[|,\[\]]", text) if part} - _TYPE_WRAPPERS


def _is_text(annotation: ast.expr | None) -> bool:
    parts = _annotation_parts(annotation)
    return bool(parts) and parts <= _TEXT_TYPES


def _class_of(annotation: ast.expr | None) -> str | None:
    """The class an annotation names (`User`, `Optional[models.User]` -> `User`), if one."""
    parts = _annotation_parts(annotation)
    if len(parts) != 1:
        return None
    name = next(iter(parts)).rsplit(".", 1)[-1]
    return name if name.isidentifier() and name[:1].isupper() else None


def project_facts(trees: Iterable[ast.AST]) -> ProjectFacts:
    """The text fields of every class in the trees (classes of one name are merged)."""
    fields: dict[str, set[str]] = {}
    for tree in trees:
        for node in ast.walk(tree):
            if isinstance(node, ast.ClassDef):
                fields.setdefault(node.name, set()).update(_text_fields(node))
    return ProjectFacts({name: frozenset(names) for name, names in fields.items()})


def _text_fields(cls: ast.ClassDef) -> set[str]:
    found = set()
    for item in cls.body:
        if isinstance(item, ast.AnnAssign) and isinstance(item.target, ast.Name):
            if _is_text(item.annotation):
                found.add(item.target.id)
        elif isinstance(item, (ast.FunctionDef, ast.AsyncFunctionDef)):
            decorators = {ast.unparse(d) for d in item.decorator_list}
            if decorators & {"property", "functools.cached_property", "cached_property"}:
                if _is_text(item.returns):
                    found.add(item.name)
            text_parameters = {a.arg for a in _arguments(item) if _is_text(a.annotation)}
            for node in ast.walk(item):
                target = value = None
                if isinstance(node, ast.AnnAssign):
                    target, value = node.target, node.annotation
                    if not _is_text(value):
                        continue
                elif isinstance(node, ast.Assign) and len(node.targets) == 1:
                    target, value = node.targets[0], node.value
                    if not (isinstance(value, ast.Name) and value.id in text_parameters):
                        continue
                if (
                    isinstance(target, ast.Attribute)
                    and isinstance(target.value, ast.Name)
                    and target.value.id == "self"
                ):
                    found.add(target.attr)
    return found


def _arguments(function: ast.FunctionDef | ast.AsyncFunctionDef | ast.Lambda) -> list[ast.arg]:
    args = function.args
    return [*args.posonlyargs, *args.args, *args.kwonlyargs]


def _defaults(function: ast.FunctionDef | ast.AsyncFunctionDef) -> dict[str, ast.expr]:
    args = function.args
    positional = [*args.posonlyargs, *args.args]
    paired = zip(positional[len(positional) - len(args.defaults) :], args.defaults, strict=True)
    found = {arg.arg: value for arg, value in paired}
    for arg, value in zip(args.kwonlyargs, args.kw_defaults, strict=True):
        if value is not None:
            found[arg.arg] = value
    return found


def _text_sources(function: ast.FunctionDef | ast.AsyncFunctionDef) -> dict[str, bool]:
    """Parameters that may carry text from the caller -> whether annotated `str`.

    `self` and `cls` are not sources, nor is a parameter with a literal default: a text
    default (`name="daily.csv"`) marks a value normally chosen by the programmer, not by a
    user, and a number or boolean default marks a value that is not text.
    """
    defaults = _defaults(function)
    sources = {}
    for position, arg in enumerate(_arguments(function)):
        if position == 0 and arg.arg in ("self", "cls"):
            continue
        default = defaults.get(arg.arg)
        if isinstance(default, ast.Constant) and default.value is not None:
            continue
        if arg.annotation is None or _is_text(arg.annotation):
            sources[arg.arg] = arg.annotation is not None
    return sources


def _dotted(node: ast.expr) -> str:
    if isinstance(node, ast.Name):
        return node.id
    if isinstance(node, ast.Attribute):
        inner = _dotted(node.value)
        return f"{inner}.{node.attr}" if inner else ""
    return ""


def _statements(body: list[ast.stmt]) -> Iterator[ast.stmt]:
    """The statements of a body in source order, nested blocks included, without descending
    into nested functions or classes."""
    for statement in body:
        yield statement
        if isinstance(statement, _SCOPES):
            continue
        for name in ("body", "orelse", "finalbody"):
            yield from _statements(getattr(statement, name, None) or [])
        for handler in getattr(statement, "handlers", None) or []:
            yield from _statements(handler.body)
        for case in getattr(statement, "cases", None) or []:
            yield from _statements(case.body)


def _expressions(statement: ast.stmt) -> Iterator[ast.AST]:
    """The expression nodes of one statement, without its nested statements."""
    stack: list[ast.AST] = []
    for _, value in ast.iter_fields(statement):
        items = value if isinstance(value, list) else [value]
        stack.extend(item for item in items if isinstance(item, (ast.expr, ast.withitem)))
    while stack:
        node = stack.pop()
        yield node
        stack.extend(ast.iter_child_nodes(node))


_PATH_TYPES = frozenset(
    {"Path", "PurePath", "PosixPath", "WindowsPath", "PurePosixPath", "PureWindowsPath"}
) | frozenset(f"pathlib.{name}" for name in ("Path", "PurePath", "PosixPath", "WindowsPath"))
# Calls whose result holds the text of their arguments.
_TEXT_KEEPERS = frozenset({"str", "os.fspath", "format", "os.path.join"}) | _PATH_TYPES
_STR_METHODS = frozenset(
    {
        "strip", "lstrip", "rstrip", "lower", "upper", "casefold", "title", "capitalize",
        "format", "replace", "removeprefix", "removesuffix", "zfill", "ljust", "rjust",
        "center", "expandtabs", "encode", "decode", "join", "split", "rsplit", "splitlines",
        "partition", "rpartition",
    }
)  # fmt: skip


class _Taint:
    """Which local names carry text from which sources, inside one function."""

    def __init__(
        self,
        sources: Mapping[str, bool],
        parameters: Mapping[str, str],
        facts: ProjectFacts,
        cleans: Callable[[ast.Call], bool],
    ) -> None:
        self.names: dict[str, set[str]] = {name: {name} for name in sources}
        self.parameters = parameters  # parameter -> its class name
        self.facts = facts
        self.cleans = cleans

    def of(self, node: ast.AST | None) -> set[str]:
        """The sources whose text `node` contains."""
        if node is None:
            return set()
        if isinstance(node, ast.Name):
            return set(self.names.get(node.id, ()))
        if isinstance(node, ast.Attribute):
            owner = node.value
            if isinstance(owner, ast.Name) and owner.id in self.parameters:
                fields = self.facts.text_fields.get(self.parameters[owner.id], frozenset())
                if node.attr in fields:
                    return {f"{owner.id}.{node.attr}"}
            return set()
        if isinstance(node, ast.JoinedStr):
            return {s for v in node.values if isinstance(v, ast.FormattedValue) for s in self.of(v)}
        if isinstance(node, ast.FormattedValue):
            return self.of(node.value)
        if isinstance(node, ast.BinOp) and isinstance(node.op, (ast.Add, ast.Mod, ast.Div)):
            return self.of(node.left) | self.of(node.right)
        if isinstance(node, (ast.Tuple, ast.List, ast.Set)):
            return {s for item in node.elts for s in self.of(item)}
        if isinstance(node, ast.Subscript):
            return self.of(node.value)
        if isinstance(node, ast.IfExp):
            return self.of(node.body) | self.of(node.orelse)
        if isinstance(node, ast.Call):
            if self.cleans(node):
                return set()
            arguments = {s for item in [*node.args, *node.keywords] for s in self.of(item)}
            func = node.func
            if isinstance(func, ast.Attribute) and func.attr in _STR_METHODS:
                return self.of(func.value) | arguments
            if _dotted(func) in _TEXT_KEEPERS:
                return arguments
            if isinstance(func, ast.Attribute) and func.attr == "joinpath":
                return self.of(func.value) | arguments
            return set()
        if isinstance(node, ast.keyword):
            return self.of(node.value)
        if isinstance(node, ast.Starred):
            return self.of(node.value)
        return set()

    def assign(self, statement: ast.stmt) -> None:
        """Update the names a statement assigns (a later clean assignment clears a name)."""
        if isinstance(statement, ast.Assign):
            targets, value = statement.targets, statement.value
        elif isinstance(statement, ast.AnnAssign) and statement.value is not None:
            targets, value = [statement.target], statement.value
        elif isinstance(statement, ast.AugAssign):
            if isinstance(statement.target, ast.Name):
                carried = self.of(statement.value)
                if carried:
                    self.names.setdefault(statement.target.id, set()).update(carried)
            return
        elif isinstance(statement, (ast.For, ast.AsyncFor)):
            targets, value = [statement.target], statement.iter
        else:
            return
        carried = self.of(value)
        for target in targets:
            for name in ast.walk(target):
                if isinstance(name, ast.Name):
                    if carried:
                        self.names[name.id] = set(carried)
                    else:
                        self.names.pop(name.id, None)


def _parameter_classes(function: ast.FunctionDef | ast.AsyncFunctionDef, owner: str | None):
    """Parameter -> the project class it is annotated with (`self` -> the enclosing class)."""
    found = {}
    for position, arg in enumerate(_arguments(function)):
        if position == 0 and arg.arg == "self" and owner:
            found["self"] = owner
            continue
        name = _class_of(arg.annotation)
        if name:
            found[arg.arg] = name
    return found


def _methods_with_class(tree: ast.AST):
    """Every function with the name of the class it is defined in (None for functions)."""
    owners: dict[int, str] = {}
    for node in ast.walk(tree):
        if isinstance(node, ast.ClassDef):
            for item in node.body:
                if isinstance(item, (ast.FunctionDef, ast.AsyncFunctionDef)):
                    owners[id(item)] = node.name
    for function in _functions(tree):
        yield function, owners.get(id(function))


# Path traversal.
_PATH_WORDS = ("path", "dir", "folder", "root", "base", "home", "location")
_JOIN_FUNCTIONS = frozenset({"os.path.join", "posixpath.join", "ntpath.join", "path.join"})
_FILE_METHODS = frozenset(
    {
        "open", "read_text", "read_bytes", "write_text", "write_bytes", "unlink", "rmdir",
        "mkdir", "touch", "rename", "replace", "iterdir", "glob", "rglob", "symlink_to",
        "hardlink_to", "chmod",
    }
)  # fmt: skip
_FILE_FUNCTIONS = frozenset(
    {
        "open", "io.open", "os.open", "codecs.open", "os.remove", "os.unlink", "os.rmdir",
        "os.removedirs", "os.rename", "os.replace", "os.makedirs", "os.mkdir", "os.listdir",
        "os.scandir", "os.chmod", "send_file", "send_from_directory", "FileResponse",
    }
)  # fmt: skip
# Project helpers that take a path and use the file, by the usual verbs of their names.
_FILE_VERBS = ("read", "write", "load", "save", "open", "delete", "remove", "copy", "move")
_PATH_CLEANERS = frozenset({"os.path.basename", "basename", "secure_filename", "quote"})
_CONTAINMENT = frozenset({"is_relative_to", "relative_to", "commonpath", "commonprefix"})
_RESOLVERS = frozenset({"resolve", "realpath", "abspath"})
_VALIDATOR_WORDS = ("safe", "valid", "sanit", "secure", "check", "allowed")
_CHARACTER_TESTS = frozenset({"isalnum", "isidentifier", "isdigit", "isdecimal", "isnumeric"})
_SEPARATORS = ("..", "/", "\\")


def _clean_path_call(call: ast.Call) -> bool:
    name = _dotted(call.func)
    return name in _PATH_CLEANERS or name.rsplit(".", 1)[-1] in _PATH_CLEANERS


def _contains_check(function: ast.AST) -> bool:
    """A containment check somewhere in the function: `is_relative_to`, `relative_to`,
    `commonpath`, `x in base.parents`, or `startswith` on a resolved path."""
    calls = {
        _dotted(n.func).rsplit(".", 1)[-1] for n in _own_nodes(function) if isinstance(n, ast.Call)
    }
    if calls & _CONTAINMENT or ("startswith" in calls and calls & _RESOLVERS):
        return True
    return any(
        isinstance(n, ast.Compare)
        and any(isinstance(c, ast.Attribute) and c.attr == "parents" for c in n.comparators)
        for n in _own_nodes(function)
    )


def _validated(function: ast.AST, names: Iterable[str]) -> set[str]:
    """Parameters the function checks before use: compared with `..` or a separator, tested
    with an allow-list or `isalnum`-style test, matched by a regular expression, or given to
    a helper whose name says it validates."""
    wanted = set(names)
    found: set[str] = set()

    def named(node: ast.AST) -> set[str]:
        return {n.id for n in ast.walk(node) if isinstance(n, ast.Name) and n.id in wanted}

    for node in _own_nodes(function):
        if isinstance(node, ast.Compare):
            sides = [node.left, *node.comparators]
            literal = any(
                isinstance(s, ast.Constant)
                and isinstance(s.value, str)
                and any(sep in s.value for sep in _SEPARATORS)
                for s in sides
            ) or any(_dotted(s) in ("os.sep", "os.altsep", "os.pardir") for s in sides)
            allow_list = any(isinstance(op, (ast.In, ast.NotIn)) for op in node.ops) and isinstance(
                node.left, ast.Name
            )
            if literal:
                found |= named(node)
            elif allow_list and node.left.id in wanted:
                found.add(node.left.id)
        elif isinstance(node, ast.Call):
            name = _dotted(node.func)
            last = name.rsplit(".", 1)[-1].lower()
            arguments = {s for a in node.args for s in named(a)}
            if isinstance(node.func, ast.Attribute) and node.func.attr in _CHARACTER_TESTS:
                found |= named(node.func.value)
            elif last in ("match", "fullmatch", "search") or any(
                word in last for word in _VALIDATOR_WORDS
            ):
                found |= arguments
    return found


@dataclass
class _Join:
    line: int
    end_line: int
    sources: set[str]
    base: str
    real_path: bool  # a path join (`/`, os.path.join, Path(...)), not a string with a "/"


def _path_like(node: ast.expr) -> bool:
    if isinstance(node, ast.Call):
        return _dotted(node.func) in _PATH_TYPES
    name = _dotted(node).rsplit(".", 1)[-1].lower()
    return any(word in name for word in _PATH_WORDS)


def _short(node: ast.expr, limit: int = 40) -> str:
    text = ast.unparse(node)
    return text if len(text) <= limit else text[: limit - 3] + "..."


def _join(node: ast.AST, taint: _Taint, typed: Mapping[str, bool]) -> _Join | None:
    """The path join `node` makes with a segment that carries a source, if it does."""
    if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Div):
        operands: list[ast.expr] = [node.right]
        left = node.left
        while isinstance(left, ast.BinOp) and isinstance(left.op, ast.Div):
            operands.append(left.right)
            left = left.left
        carried = {s for item in operands for s in taint.of(item)}
        if not carried:
            return None
        # `a / name` is a path join, not a division, when one side is text or a path.
        text = any(
            isinstance(item, ast.JoinedStr)
            or (isinstance(item, ast.Constant) and isinstance(item.value, str))
            for item in operands
        )
        if not (text or _path_like(left) or any(typed.get(s, False) for s in carried)):
            return None
        return _Join(
            node.lineno, node.end_lineno or node.lineno, carried, f"`{_short(left)}`", True
        )
    if isinstance(node, ast.Call):
        name = _dotted(node.func)
        if name in _JOIN_FUNCTIONS or (name in _PATH_TYPES and len(node.args) > 1):
            if not node.args:
                return None
            carried = {s for item in node.args[1:] for s in taint.of(item)}
            base = f"`{_short(node.args[0])}`"
        elif isinstance(node.func, ast.Attribute) and node.func.attr == "joinpath":
            carried = {s for item in node.args for s in taint.of(item)}
            base = f"`{_short(node.func.value)}`"
        else:
            return None
        if carried:
            return _Join(node.lineno, node.end_lineno or node.lineno, carried, base, True)
        return None
    if isinstance(node, ast.JoinedStr):
        separator = False
        for value in node.values:
            if isinstance(value, ast.Constant) and "/" in str(value.value):
                separator = True
            elif isinstance(value, ast.FormattedValue) and separator and taint.of(value):
                return _Join(
                    node.lineno, node.end_lineno or node.lineno, taint.of(value), "a folder", False
                )
    return None


def _file_call(call: ast.Call) -> tuple[list[ast.expr], str] | None:
    """The path arguments of a call that opens, writes, lists or deletes files, and its name."""
    func = call.func
    if isinstance(func, ast.Attribute) and func.attr in _FILE_METHODS:
        return [func.value], f"`.{func.attr}()`"
    name = _dotted(func)
    last = name.rsplit(".", 1)[-1]
    if (
        name in _FILE_FUNCTIONS
        or name.startswith("shutil.")
        or last.lower().startswith(_FILE_VERBS)
    ):
        return list(call.args), f"`{name}()`"
    return None


def _joined_value(
    node: ast.AST | None, joins: Mapping[int, _Join], joined: Mapping[str, _Join]
) -> _Join | None:
    """The join whose path `node` holds: the join itself, a name assigned from it, or the
    path with another suffix or converted to text."""
    if node is None:
        return None
    if id(node) in joins:
        return joins[id(node)]
    if isinstance(node, ast.Name):
        return joined.get(node.id)
    if isinstance(node, ast.Call):
        func = node.func
        if isinstance(func, ast.Attribute) and func.attr in (
            "with_suffix",
            "with_name",
            "absolute",
            "expanduser",
        ):
            return _joined_value(func.value, joins, joined)
        if _dotted(func) in {"str", "os.fspath"} | _PATH_TYPES and node.args:
            return _joined_value(node.args[0], joins, joined)
    if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Div):
        return _joined_value(node.left, joins, joined)
    return None


def path_traversal(tree: ast.AST, facts: ProjectFacts | None = None) -> list[RuleHit]:
    facts = facts or project_facts([tree])
    hits = []
    for function in _functions(tree):
        if _contains_check(function):
            continue
        typed = _text_sources(function)
        checked = _validated(function, typed)
        sources = {name: annotated for name, annotated in typed.items() if name not in checked}
        if not sources:
            continue
        # Only parameters are followed here: an object's fields are usually program state.
        taint = _Taint(sources, {}, facts, _clean_path_call)
        joined: dict[str, _Join] = {}
        reported: set[str] = set()

        for statement in _statements(function.body):
            joins: dict[int, _Join] = {}
            for node in _expressions(statement):
                found = _join(node, taint, typed)
                if found is not None:
                    joins[id(node)] = found
            used: list[tuple[_Join, str]] = []
            for node in _expressions(statement):
                if isinstance(node, ast.Call):
                    call = _file_call(node)
                    for argument in call[0] if call else []:
                        join = _joined_value(argument, joins, joined)
                        if join is not None:
                            used.append((join, f"used by {call[1]} at line {node.lineno}"))
            returned = statement.value if isinstance(statement, ast.Return) else None
            join = _joined_value(returned, joins, joined)
            if join is not None and join.real_path:
                used.append((join, "returned to the caller"))
            for join, how in used:
                key = ",".join(sorted(join.sources))
                if key in reported:
                    continue  # one finding per function and input is enough
                reported.add(key)
                names = ", ".join(f"`{s}`" for s in sorted(join.sources))
                hits.append(
                    RuleHit(
                        "path-traversal",
                        join.line,
                        join.end_line,
                        f"`{function.name}` joins the parameter {names} to {join.base} at line "
                        f"{join.line} and the path is {how}, but nothing checks that the result "
                        f"stays inside {join.base}: if the value comes from a user or a file, a "
                        "name such as `../../x` or an absolute path reaches files outside it.",
                        title=f"Path built from {names} can leave its folder in `{function.name}`",
                    )
                )
            if isinstance(statement, (ast.Assign, ast.AnnAssign)):
                value = statement.value
                targets = (
                    statement.targets if isinstance(statement, ast.Assign) else [statement.target]
                )
                join = _joined_value(value, joins, joined)
                for target in targets:
                    if isinstance(target, ast.Name):
                        if join is not None:
                            joined[target.id] = join
                        else:
                            joined.pop(target.id, None)
            taint.assign(statement)
    return hits


# Unescaped HTML.

# Real HTML tags only: `<name>` placeholders in messages ("expected '<n> <unit>'") are not.
_HTML_TAGS = frozenset(
    """
    a abbr address article aside audio b blockquote body br button canvas caption cite code
    col colgroup dd del details dfn dialog div dl dt em embed fieldset figcaption figure font
    footer form h1 h2 h3 h4 h5 h6 head header hr html i iframe img input ins kbd label legend
    li link main mark meta nav noscript object ol optgroup option output p picture pre q s
    samp script section select small source span strong style sub summary sup svg table tbody
    td template textarea tfoot th thead time title tr u ul video
    """.split()
)
_HTML_TAG = re.compile(r"</?([A-Za-z][A-Za-z0-9]*)(?=[\s>/]|$)")
_HTML_CLEANERS = frozenset(
    {"escape", "quote", "quote_plus", "urlencode", "clean", "int", "float", "len", "round"}
)


def _clean_html_call(call: ast.Call) -> bool:
    name = _dotted(call.func).rsplit(".", 1)[-1]
    if name in _HTML_CLEANERS or "escape" in name.lower():
        return True
    # Manual escaping: text.replace("<", "&lt;").
    return name == "replace" and any(
        isinstance(a, ast.Constant) and isinstance(a.value, str) and "&" in a.value
        for a in call.args
    )


def _has_tag(text: object) -> bool:
    return isinstance(text, str) and any(
        match.group(1).lower() in _HTML_TAGS for match in _HTML_TAG.finditer(text)
    )


def _html_values(node: ast.AST) -> list[ast.expr] | None:
    """The values inserted into HTML markup by an f-string, `%`, `.format` or `+`."""
    if isinstance(node, ast.JoinedStr):
        if any(isinstance(v, ast.Constant) and _has_tag(v.value) for v in node.values):
            return [v.value for v in node.values if isinstance(v, ast.FormattedValue)]
        return None
    if (
        isinstance(node, ast.Call)
        and isinstance(node.func, ast.Attribute)
        and node.func.attr == "format"
        and isinstance(node.func.value, ast.Constant)
        and _has_tag(node.func.value.value)
    ):
        return [*node.args, *(k.value for k in node.keywords)]
    if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Mod):
        if isinstance(node.left, ast.Constant) and _has_tag(node.left.value):
            right = node.right
            return list(right.elts) if isinstance(right, ast.Tuple) else [right]
        return None
    if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Add):
        parts: list[ast.expr] = []
        stack: list[ast.expr] = [node]
        while stack:
            item = stack.pop()
            if isinstance(item, ast.BinOp) and isinstance(item.op, ast.Add):
                stack += [item.right, item.left]
            else:
                parts.append(item)
        if any(isinstance(p, ast.Constant) and _has_tag(p.value) for p in parts):
            return [p for p in parts if not isinstance(p, (ast.Constant, ast.JoinedStr))]
    return None


def unescaped_html(tree: ast.AST, facts: ProjectFacts | None = None) -> list[RuleHit]:
    facts = facts or project_facts([tree])
    hits = []
    for function, owner in _methods_with_class(tree):
        sources = _text_sources(function)
        parameters = _parameter_classes(function, owner)
        if not sources and not parameters:
            continue
        taint = _Taint(sources, parameters, facts, _clean_html_call)
        reported: set[int] = set()
        for statement in _statements(function.body):
            for node in _expressions(statement):
                values = _html_values(node)
                if not values:
                    continue
                inserted = [(value, taint.of(value)) for value in values]
                inserted = [(value, carried) for value, carried in inserted if carried]
                if not inserted:
                    continue
                line = min(value.lineno for value, _ in inserted)
                end = max(value.end_lineno or value.lineno for value, _ in inserted)
                if line in reported:
                    continue
                reported.update(range(line, end + 1))
                names = ", ".join(sorted({f"`{s}`" for _, carried in inserted for s in carried}))
                hits.append(
                    RuleHit(
                        "unescaped-html",
                        line,
                        end,
                        f"`{function.name}` puts {names} into HTML at line {line} without "
                        "escaping it, so text containing markup or a <script> tag is injected "
                        "into the page (cross-site scripting).",
                        title=f"Unescaped {names} in HTML built by `{function.name}`",
                    )
                )
            taint.assign(statement)
    return hits


RULES = (
    iterated_list_mutated,
    identity_comparison_of_computed_value,
    value_never_used,
    unreachable_code,
    constant_condition,
    shadowed_branch,
)
PROJECT_RULES = (path_traversal, unescaped_html)


def check(tree: ast.AST, facts: ProjectFacts | None = None) -> list[RuleHit]:
    """Every rule's hits in one module; `facts` describes the rest of the project (without
    it, only the classes of this module are known)."""
    facts = facts or project_facts([tree])
    hits = [hit for rule in RULES for hit in rule(tree)]
    hits += [hit for rule in PROJECT_RULES for hit in rule(tree, facts)]
    return sorted(hits, key=lambda hit: (hit.line, hit.rule))
