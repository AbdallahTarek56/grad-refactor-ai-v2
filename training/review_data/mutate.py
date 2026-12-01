"""Plant one bug at a time in the seed modules and keep the bugs their tests catch.

    python -m uv run python training/review_data/mutate.py [--workers 6] [--per-function 6]
        [--keep 3] [--seed 7] [--out datasets/review_train/v1/mutants.jsonl] [module ...]

Every mutation changes one place in one function of datasets/review_seed/v1/<module>/
subject.py (one expression on one line, or one deleted statement). The module's own tests
then run on the changed copy in the project test runner. A mutation is kept as a bug only
when at least one test fails, so every label is a behavior change the tests (the written
specification) reject; mutations the tests do not notice are recorded as survived and are
never used as bugs.

Each output line describes one tried mutation: module, function, operator, the line it is
reported on, that line before and after, the problem sentence, the severity, the full
mutated source, and the test result.
"""

from __future__ import annotations

import argparse
import ast
import copy
import json
import random
import sys
import tempfile
from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict, dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))

from refactor_ai.project.testrun import ProjectTestRunner  # noqa: E402

SEED = ROOT / "datasets" / "review_seed" / "v1"
OUT = ROOT / "datasets" / "review_train" / "v1" / "mutants.jsonl"

COMPARE_TEXT = {
    ast.Lt: "<",
    ast.LtE: "<=",
    ast.Gt: ">",
    ast.GtE: ">=",
    ast.Eq: "==",
    ast.NotEq: "!=",
    ast.In: "in",
    ast.NotIn: "not in",
    ast.Is: "is",
    ast.IsNot: "is not",
}
BOUNDARY = {ast.Lt: ast.LtE, ast.LtE: ast.Lt, ast.Gt: ast.GtE, ast.GtE: ast.Gt}
INVERSE = {ast.Eq: ast.NotEq, ast.NotEq: ast.Eq, ast.In: ast.NotIn, ast.NotIn: ast.In}
ARITH = {
    ast.Add: ast.Sub,
    ast.Sub: ast.Add,
    ast.Mult: ast.Div,
    ast.Div: ast.Mult,
    ast.FloorDiv: ast.Div,
}
ARITH_TEXT = {ast.Add: "+", ast.Sub: "-", ast.Mult: "*", ast.Div: "/", ast.FloorDiv: "//"}
STATE_METHODS = {
    "append",
    "add",
    "extend",
    "update",
    "pop",
    "remove",
    "discard",
    "insert",
    "clear",
    "setdefault",
    "appendleft",
    "popleft",
}
NORMALIZERS = {"lower", "upper", "casefold", "strip", "lstrip", "rstrip"}
TYPE_ERRORS = ("TypeError", "AttributeError", "UnboundLocalError", "NameError")


@dataclass
class Mutation:
    operator: str
    kind: str
    line: int  # 1-based line the finding is reported on, in the mutated source
    old: str  # that line's original text (stripped), or the deleted statement
    new: str  # that line's mutated text (stripped)
    problem: str
    severity: str
    source: str  # the full mutated module


def segment(lines: list[str], node: ast.AST) -> str | None:
    if node.lineno != node.end_lineno:
        return None
    raw = lines[node.lineno - 1].encode("utf-8")
    return raw[node.col_offset : node.end_col_offset].decode("utf-8")


def replace(lines: list[str], node: ast.AST, text: str) -> tuple[str, str] | None:
    """The module with `node` (one line) replaced by `text`, and the new line."""
    if node.lineno != node.end_lineno:
        return None
    raw = lines[node.lineno - 1].encode("utf-8")
    new_line = (raw[: node.col_offset] + text.encode("utf-8") + raw[node.end_col_offset :]).decode(
        "utf-8"
    )
    out = list(lines)
    out[node.lineno - 1] = new_line
    return "\n".join(out) + "\n", new_line


def short(text: str, limit: int = 70) -> str:
    text = " ".join(text.split())
    return text if len(text) <= limit else text[: limit - 3] + "..."


def data_attributes(cls: ast.ClassDef) -> set[str]:
    """Attributes the class stores data in: assigned as self.<name> or declared in its body."""
    names = set()
    for node in ast.walk(cls):
        if (
            isinstance(node, ast.Attribute)
            and isinstance(node.ctx, ast.Store)
            and isinstance(node.value, ast.Name)
            and node.value.id == "self"
        ):
            names.add(node.attr)
    for node in cls.body:
        if isinstance(node, ast.AnnAssign) and isinstance(node.target, ast.Name):
            names.add(node.target.id)
    return names


def function_nodes(tree: ast.Module) -> Iterator[tuple[str, ast.FunctionDef, set[str]]]:
    for node in tree.body:
        if isinstance(node, ast.FunctionDef):
            yield node.name, node, set()
        elif isinstance(node, ast.ClassDef):
            attributes = data_attributes(node)
            for child in node.body:
                if isinstance(child, ast.FunctionDef):
                    yield f"{node.name}.{child.name}", child, attributes


def body_nodes(function: ast.FunctionDef) -> Iterator[ast.AST]:
    """Nodes of the function body, not of nested functions or the docstring."""
    body = function.body
    if body and isinstance(body[0], ast.Expr) and isinstance(body[0].value, ast.Constant):
        body = body[1:]
    stack = list(reversed(body))
    while stack:
        node = stack.pop()
        yield node
        for child in reversed(list(ast.iter_child_nodes(node))):
            if not isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                stack.append(child)


def unparse(node: ast.AST) -> str:
    return ast.unparse(ast.fix_missing_locations(node))


def mutations(
    source: str, function: ast.FunctionDef, attributes: set[str] = frozenset()
) -> Iterator[Mutation]:
    lines = source.splitlines()

    def make(operator, kind, node, text, problem, severity="high"):
        old_line = lines[node.lineno - 1].strip()
        result = replace(lines, node, text)
        if result is None:
            return None
        new_source, new_line = result
        if new_line.strip() == old_line:
            return None
        try:
            ast.parse(new_source)
        except SyntaxError:
            return None
        return Mutation(
            operator, kind, node.lineno, old_line, new_line.strip(), problem, severity, new_source
        )

    params = [a.arg for a in function.args.args + function.args.kwonlyargs if a.arg != "self"]
    assigned: dict[str, int] = {p: function.lineno for p in params}
    for node in body_nodes(function):
        if isinstance(node, ast.Name) and isinstance(node.ctx, ast.Store):
            assigned.setdefault(node.id, node.lineno)
    self_attrs = sorted(
        {
            n.attr
            for n in body_nodes(function)
            if isinstance(n, ast.Attribute)
            and isinstance(n.value, ast.Name)
            and n.value.id == "self"
            and n.attr in attributes
        }
    )

    for node in body_nodes(function):
        # comparisons: boundary and inverted tests
        if isinstance(node, ast.Compare) and len(node.ops) == 1 and segment(lines, node):
            op = type(node.ops[0])
            left, right = segment(lines, node.left), segment(lines, node.comparators[0])
            if op in BOUNDARY:
                new = copy.deepcopy(node)
                new.ops = [BOUNDARY[op]()]
                text = unparse(new)
                old_op, new_op = COMPARE_TEXT[op], COMPARE_TEXT[BOUNDARY[op]]
                problem = (
                    f"Off-by-one at the boundary: `{short(text)}` uses `{new_op}` where it should "
                    f"use `{old_op}`, so the value exactly equal to `{short(right or '', 40)}` "
                    f"is handled the wrong way."
                )
                m = make("boundary", "off-by-one", node, text, problem)
                if m:
                    yield m
            if op in INVERSE:
                new = copy.deepcopy(node)
                new.ops = [INVERSE[op]()]
                text = unparse(new)
                problem = (
                    f"The test is inverted: `{short(text)}` uses `{COMPARE_TEXT[INVERSE[op]]}` "
                    f"where `{COMPARE_TEXT[op]}` is needed, so the branch runs in exactly the "
                    f"wrong cases."
                )
                m = make("invert-compare", "wrong-comparison", node, text, problem)
                if m:
                    yield m
            if op in (ast.Lt, ast.Gt, ast.LtE, ast.GtE) and left and right:
                flipped = {ast.Lt: ast.Gt, ast.Gt: ast.Lt, ast.LtE: ast.GtE, ast.GtE: ast.LtE}
                new = copy.deepcopy(node)
                new.ops = [flipped[op]()]
                text = unparse(new)
                problem = (
                    f"The comparison points the wrong way: `{short(text)}` should be "
                    f"`{short(segment(lines, node) or '')}`."
                )
                m = make("flip-compare", "wrong-direction", node, text, problem)
                if m:
                    yield m
        # and / or
        if isinstance(node, ast.BoolOp) and segment(lines, node):
            new = copy.deepcopy(node)
            new.op = ast.Or() if isinstance(node.op, ast.And) else ast.And()
            word, other = ("or", "and") if isinstance(node.op, ast.And) else ("and", "or")
            text = unparse(new)
            problem = (
                f"Wrong boolean operator: `{short(text)}` combines the conditions with `{word}` "
                f"but all of them must hold only when combined with `{other}`."
                if other == "and"
                else f"Wrong boolean operator: `{short(text)}` requires every condition with "
                f"`{word}`, but any one of them should be enough (`{other}`)."
            )
            m = make("bool-op", "wrong-boolean-operator", node, text, problem)
            if m:
                yield m
        # arithmetic operator and operand order
        if isinstance(node, ast.BinOp) and segment(lines, node):
            op = type(node.op)
            if op in ARITH:
                new = copy.deepcopy(node)
                new.op = ARITH[op]()
                text = unparse(new)
                problem = (
                    f"Wrong operator in `{short(text)}`: it uses `{ARITH_TEXT[ARITH[op]]}` "
                    f"where the calculation needs `{ARITH_TEXT[op]}`."
                )
                m = make("arith-op", "wrong-operator", node, text, problem)
                if m:
                    yield m
            if (
                op in (ast.Sub, ast.Div, ast.FloorDiv)
                and not isinstance(node.left, ast.Constant)
                and not isinstance(node.right, ast.Constant)
            ):
                new = copy.deepcopy(node)
                new.left, new.right = new.right, new.left
                text = unparse(new)
                problem = (
                    f"The operands are swapped in `{short(text)}`; it should be "
                    f"`{short(segment(lines, node) or '')}`."
                )
                m = make("swap-operands", "swapped-operands", node, text, problem)
                if m:
                    yield m
        # call arguments in the wrong order
        if isinstance(node, ast.Call) and len(node.args) >= 2 and segment(lines, node):
            a, b = node.args[0], node.args[1]
            plain = (ast.Name, ast.Attribute, ast.Subscript)
            if isinstance(a, plain) and isinstance(b, plain) and unparse(a) != unparse(b):
                new = copy.deepcopy(node)
                new.args[0], new.args[1] = new.args[1], new.args[0]
                text = unparse(new)
                name = short(unparse(node.func), 40)
                problem = (
                    f"Arguments passed in the wrong order: `{short(text)}` gives "
                    f"`{short(unparse(b), 30)}` where `{name}` expects `{short(unparse(a), 30)}`."
                )
                m = make("swap-args", "swapped-arguments", node, text, problem)
                if m:
                    yield m
        # a wrong variable or attribute
        if isinstance(node, ast.Name) and isinstance(node.ctx, ast.Load) and node.id in assigned:
            others = [
                n
                for n, at in assigned.items()
                if n != node.id and at <= node.lineno and not n.startswith("_")
            ]
            for other in others[:2]:
                problem = (
                    f"Wrong variable: line {node.lineno} uses `{other}` where it should use "
                    f"`{node.id}`."
                )
                m = make("wrong-variable", "wrong-variable", node, other, problem)
                if m:
                    yield m
        if (
            isinstance(node, ast.Attribute)
            and isinstance(node.value, ast.Name)
            and node.value.id == "self"
            and isinstance(node.ctx, ast.Load)
            and node.attr in attributes
        ):
            for other in [a for a in self_attrs if a != node.attr][:2]:
                problem = (
                    f"Wrong attribute: line {node.lineno} reads `self.{other}` where it should "
                    f"read `self.{node.attr}`."
                )
                m = make("wrong-attribute", "wrong-variable", node, f"self.{other}", problem)
                if m:
                    yield m
        # normalization dropped (case or whitespace sensitive comparison)
        if (
            isinstance(node, ast.Call)
            and isinstance(node.func, ast.Attribute)
            and node.func.attr in NORMALIZERS
            and not node.args
            and segment(lines, node)
        ):
            inner = segment(lines, node.func.value)
            if inner:
                what = "case" if node.func.attr in ("lower", "upper", "casefold") else "whitespace"
                problem = (
                    f"`{short(inner, 40)}` is used without `.{node.func.attr}()`, so values that "
                    f"differ only in {what} are treated as different."
                )
                m = make("drop-normalize", "case-sensitive-compare", node, inner, problem, "medium")
                if m:
                    yield m
        # sorting direction, min/max, any/all, rounding
        if isinstance(node, ast.Call) and segment(lines, node):
            func = unparse(node.func)
            for keyword in node.keywords:
                if keyword.arg == "reverse" and isinstance(keyword.value, ast.Constant):
                    new = copy.deepcopy(node)
                    for k in new.keywords:
                        if k.arg == "reverse":
                            k.value = ast.Constant(not keyword.value.value)
                    text = unparse(new)
                    problem = f"The sort order is reversed: `{short(text)}` sorts the wrong way."
                    m = make("sort-order", "wrong-sort-order", node, text, problem)
                    if m:
                        yield m
            if func in ("sorted",) or (
                isinstance(node.func, ast.Attribute) and node.func.attr == "sort"
            ):
                if not any(k.arg == "reverse" for k in node.keywords):
                    new = copy.deepcopy(node)
                    new.keywords.append(ast.keyword("reverse", ast.Constant(True)))
                    text = unparse(new)
                    problem = (
                        f"The sort order is reversed: `{short(text)}` sorts in "
                        "descending order but ascending order is needed."
                    )
                    m = make("sort-order", "wrong-sort-order", node, text, problem)
                    if m:
                        yield m
            swaps = {"min": "max", "max": "min", "any": "all", "all": "any"}
            if func in swaps:
                new = copy.deepcopy(node)
                new.func = ast.Name(swaps[func], ast.Load())
                text = unparse(new)
                problem = f"`{short(text)}` uses `{swaps[func]}` where `{func}` is needed."
                kind = "any-instead-of-all" if func in ("any", "all") else "wrong-function"
                m = make("swap-function", kind, node, text, problem)
                if m:
                    yield m
            if func == "round" and len(node.args) == 2:
                new = copy.deepcopy(node)
                new.args = new.args[:1]
                text = unparse(new)
                problem = (
                    f"Wrong rounding: `{short(text)}` rounds to a whole number instead of "
                    f"to {short(unparse(node.args[1]), 20)} decimal places."
                )
                m = make("rounding", "wrong-rounding", node, text, problem)
                if m:
                    yield m
        # range bounds and first/last element
        if (
            isinstance(node, ast.Call)
            and isinstance(node.func, ast.Name)
            and node.func.id == "range"
            and 1 <= len(node.args) <= 2
            and segment(lines, node)
        ):
            new = copy.deepcopy(node)
            stop = new.args[-1]
            new.args[-1] = ast.BinOp(stop, ast.Sub(), ast.Constant(1))
            text = unparse(new)
            problem = f"Off-by-one: `{short(text)}` stops one step early and skips the last item."
            m = make("range-bound", "off-by-one", node, text, problem)
            if m:
                yield m
        if (
            isinstance(node, ast.Subscript)
            and isinstance(node.slice, ast.Constant)
            and node.slice.value in (0, -1)
            and isinstance(node.slice.value, int)
            and segment(lines, node)
        ):
            new = copy.deepcopy(node)
            new.slice = ast.Constant(-1 if node.slice.value == 0 else 0)
            text = unparse(new)
            end = "last" if node.slice.value == 0 else "first"
            problem = (
                f"Wrong index: `{short(text)}` takes the {end} element instead of the other end."
            )
            m = make("wrong-end", "wrong-index", node, text, problem)
            if m:
                yield m

    # deleted state updates
    for node in body_nodes(function):
        for field in ("body", "orelse", "finalbody"):
            block = getattr(node, field, None)
            if not isinstance(block, list) or len(block) < 2:
                continue
            for index, statement in enumerate(block):
                if statement.lineno != statement.end_lineno or index == 0:
                    continue
                target = None
                if isinstance(statement, ast.AugAssign):
                    target = unparse(statement.target)
                elif (
                    isinstance(statement, ast.Expr)
                    and isinstance(statement.value, ast.Call)
                    and isinstance(statement.value.func, ast.Attribute)
                    and statement.value.func.attr in STATE_METHODS
                ):
                    target = unparse(statement.value.func.value)
                elif (
                    isinstance(statement, ast.Assign)
                    and len(statement.targets) == 1
                    and isinstance(statement.targets[0], (ast.Attribute, ast.Subscript))
                ):
                    target = unparse(statement.targets[0])
                if target is None:
                    continue
                previous = block[index - 1]
                deleted = lines[statement.lineno - 1].strip()
                out = lines[: statement.lineno - 1] + lines[statement.lineno :]
                new_source = "\n".join(out) + "\n"
                try:
                    ast.parse(new_source)
                except SyntaxError:
                    continue
                line = previous.end_lineno  # unchanged by the deletion (it is above it)
                problem = (
                    f"`{short(target, 40)}` is never updated here: the statement "
                    f"`{short(deleted, 60)}` is missing, so later code sees a stale value."
                )
                yield Mutation(
                    "drop-update",
                    "state-not-updated",
                    line,
                    lines[line - 1].strip(),
                    lines[line - 1].strip(),
                    problem,
                    "high",
                    new_source,
                )

    # mutable default argument: `x=None` plus `if x is None: x = []` becomes `x=[]`
    defaults = function.args.defaults
    names = function.args.args[len(function.args.args) - len(defaults) :]
    for arg, default in zip(names, defaults, strict=True):
        if not (isinstance(default, ast.Constant) and default.value is None):
            continue
        for statement in function.body:
            if (
                isinstance(statement, ast.If)
                and len(statement.body) == 1
                and not statement.orelse
                and isinstance(statement.test, ast.Compare)
                and isinstance(statement.test.left, ast.Name)
                and statement.test.left.id == arg.arg
                and isinstance(statement.test.ops[0], ast.Is)
                and isinstance(statement.body[0], ast.Assign)
                and isinstance(statement.body[0].value, (ast.List, ast.Dict, ast.Set))
                and not getattr(statement.body[0].value, "elts", None)
                and not getattr(statement.body[0].value, "keys", None)
            ):
                empty = unparse(statement.body[0].value)
                out = list(lines)
                result = replace(out, default, empty)
                if result is None:
                    continue
                out = result[0].splitlines()
                del out[statement.lineno - 1 : statement.end_lineno]
                new_source = "\n".join(out) + "\n"
                try:
                    ast.parse(new_source)
                except SyntaxError:
                    continue
                line = default.lineno
                problem = (
                    f"Mutable default argument: `{arg.arg}={empty}` is created once and shared, "
                    "so changes made in one call leak into later calls."
                )
                yield Mutation(
                    "mutable-default",
                    "mutable-default",
                    line,
                    lines[line - 1].strip(),
                    out[line - 1].strip(),
                    problem,
                    "high",
                    new_source,
                )


def run_tests(source: str, tests: str, runner: ProjectTestRunner) -> dict:
    with tempfile.TemporaryDirectory() as temp:
        folder = Path(temp) / "p"
        folder.mkdir()
        (folder / "subject.py").write_text(source, encoding="utf-8")
        (folder / "test_subject.py").write_text(tests, encoding="utf-8")
        report = runner.run(folder)
    failing = report.failed | report.errors
    # A mutation whose every failure is a TypeError or AttributeError usually put a value of
    # the wrong type somewhere (an int where a dict is used): the code crashes at once, which
    # is an easier and less realistic bug than a wrong result or a wrongly raised error.
    type_crash = all(
        any(error in (report.messages.get(name) or "") for error in TYPE_ERRORS) for name in failing
    )
    return {
        "status": report.status,
        "passed": len(report.passed),
        "failed": sorted(name.split("::")[-1] for name in failing),
        "crash_only": bool(failing) and type_crash,
    }


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("modules", nargs="*")
    parser.add_argument("--workers", type=int, default=6)
    parser.add_argument("--per-function", type=int, default=6)
    parser.add_argument("--keep", type=int, default=3)
    parser.add_argument("--seed", type=int, default=7)
    parser.add_argument("--out", type=Path, default=OUT)
    args = parser.parse_args()
    folders = [Path(m) for m in args.modules] or sorted(p for p in SEED.iterdir() if p.is_dir())
    runner = ProjectTestRunner(wall_s=60, cpu_s=50)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    done = set()
    if args.out.exists():
        for line in args.out.read_text(encoding="utf-8").splitlines():
            row = json.loads(line)
            done.add(row["module"])
    jobs = []
    for folder in folders:
        if folder.name in done:
            continue
        source = (folder / "subject.py").read_text(encoding="utf-8")
        tree = ast.parse(source)
        rng = random.Random(f"{args.seed}:{folder.name}")
        for qualname, function, attributes in function_nodes(tree):
            found = list(mutations(source, function, attributes))
            rng.shuffle(found)
            # prefer different operators first
            seen, ordered, rest = set(), [], []
            for m in found:
                (rest if m.operator in seen else ordered).append(m)
                seen.add(m.operator)
            for m in (ordered + rest)[: args.per_function]:
                jobs.append((folder, qualname, function.lineno, function.end_lineno, m))
    print(f"{len(jobs)} mutations to test in {len(folders) - len(done)} modules", flush=True)
    tests_cache: dict[Path, str] = {}

    def work(job):
        folder, qualname, start, end, m = job
        tests = tests_cache.setdefault(folder, (folder / "test_subject.py").read_text("utf-8"))
        return job, run_tests(m.source, tests, runner)

    by_module: dict[str, list[dict]] = {}
    kept_count: dict[tuple[str, str], int] = {}
    with ThreadPoolExecutor(args.workers) as pool, args.out.open("a", encoding="utf-8") as out:
        for i, (job, result) in enumerate(pool.map(work, jobs), 1):
            folder, qualname, start, end, m = job
            killed = result["status"] == "ran" and bool(result["failed"])
            key = (folder.name, qualname)
            use = killed and kept_count.get(key, 0) < args.keep
            if use:
                kept_count[key] = kept_count.get(key, 0) + 1
            row = {
                "module": folder.name,
                "function": qualname,
                "function_start": start,
                **asdict(m),
                "killed": killed,
                "used": use,
                "tests": result,
            }
            out.write(json.dumps(row, ensure_ascii=False) + "\n")
            out.flush()
            by_module.setdefault(folder.name, []).append(row)
            if i % 100 == 0:
                print(f"{i}/{len(jobs)} tested, {sum(kept_count.values())} bugs kept", flush=True)
    print(f"done: {sum(kept_count.values())} bugs kept from {len(jobs)} mutations")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
