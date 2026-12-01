"""Plant one code-quality problem at a time in the seed modules, keeping their behavior.

    python -m uv run python training/review_data/mutate_quality.py [--workers 6] [--seed 7]
        [--tries 3] [--keep 2] [--out datasets/review_train/v1/quality_mutants.jsonl]
        [module dir ...]

The modules are those of datasets/review_seed/v1 and datasets/review_seed_security/v1.
Each plant changes how the code is written, never what it does:

- duplicate: a private helper called from two or three functions is copied into each
  caller and deleted (duplicated code, reported at the second copy, naming both);
- magic-number: a named numeric module constant is replaced by its bare number at every
  use and its definition deleted (reported at the first use);
- dead-function / unreachable: an unused private copy of a function is added, or a
  statement is copied after a function's final `return` (dead code);
- deep-nesting: a run of guard clauses (`if bad: raise`) is turned inside out into nested
  `if not bad:` blocks with the raises in `else` branches, 4 or more levels deep;
- long-function: two or three private helpers called only from one function are inlined
  into it so it grows past LONG_FUNCTION lines;
- error-hiding: a specific `except` becomes `except Exception: pass`, or a call whose
  failure the caller should see is wrapped in `try: ... except Exception: pass`.

A plant is kept when the module's tests still all pass on the changed copy (the behavior
is unchanged) and a structural check confirms the problem (nesting depth, function length,
duplicated statements, a name that is never used, a statement after a return, the broad
handler). The output rows have the same fields as mutate_security.py's.
"""

from __future__ import annotations

import argparse
import ast
import builtins
import io
import json
import keyword
import random
import re
import sys
import textwrap
import tokenize
from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict, dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from build import window_around  # noqa: E402
from mutate import run_tests  # noqa: E402
from mutate_security import (  # noqa: E402
    Line,
    Mutation,
    delete,
    dotted,
    enclosing,
    index_of,
    short,
    tagged,
    text_of,
)

from refactor_ai.project.testrun import ProjectTestRunner  # noqa: E402

SEEDS = (
    ROOT / "datasets" / "review_seed" / "v1",
    ROOT / "datasets" / "review_seed_security" / "v1",
)
OUT = ROOT / "datasets" / "review_train" / "v1" / "quality_mutants.jsonl"
LONG_FUNCTION = 25  # lines (def to last line) after inlining at least two helpers
DEEP = 4  # nesting depth of compound statements that counts as deep
MIN_DUPLICATE = 3  # lines a copied block must have to count as duplicated code
TRIVIAL_CALLS = {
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
    "sort",
    "print",
    "appendleft",
    "popleft",
    "move_to_end",
}
WORDS = {
    "MAX": "maximum",
    "MIN": "minimum",
    "TTL": "lifetime",
    "PCT": "percentage",
    "QTY": "quantity",
    "NUM": "number of",
    "DEFAULT": "default",
}


@dataclass
class Helper:
    node: ast.FunctionDef
    owner: str | None  # the class name for a method
    params: list[str]
    body: list[ast.stmt]  # without the docstring
    returns: bool  # the last statement is `return <value>`
    local_names: set[str]
    fstring_names: set[str]  # names used inside f-strings (substitute() cannot rename them)


@dataclass
class Site:
    statement: ast.stmt
    call: ast.Call
    caller: ast.FunctionDef
    hoist: str | None = None  # the call sits inside the statement: its result gets this name


def indent_of(text: str) -> str:
    return text[: len(text) - len(text.lstrip())]


def word_in(name: str, text: str) -> bool:
    return re.search(rf"\b{re.escape(name)}\b", text) is not None


def functions(tree: ast.Module) -> Iterator[tuple[str | None, ast.FunctionDef]]:
    for node in tree.body:
        if isinstance(node, ast.FunctionDef):
            yield None, node
        elif isinstance(node, ast.ClassDef):
            for child in node.body:
                if isinstance(child, ast.FunctionDef):
                    yield node.name, child


def body_of(function: ast.FunctionDef) -> list[ast.stmt]:
    body = function.body
    if body and isinstance(body[0], ast.Expr) and isinstance(body[0].value, ast.Constant):
        return body[1:]
    return body


def first_doc_line(function: ast.FunctionDef) -> str | None:
    doc = ast.get_docstring(function)
    return doc.strip().splitlines()[0].rstrip(".") if doc else None


def multiline_string(nodes: list[ast.stmt]) -> bool:
    for statement in nodes:
        for node in ast.walk(statement):
            if isinstance(node, ast.Constant) and isinstance(node.value, str):
                if node.lineno != node.end_lineno:
                    return True
            if isinstance(node, ast.JoinedStr) and node.lineno != node.end_lineno:
                return True
    return False


def depth(node: ast.AST, level: int = 0) -> int:
    """The deepest nesting of compound statements below `node` (a function: its body is 0)."""
    deepest = level
    for field in ("body", "orelse", "finalbody", "handlers"):
        for child in getattr(node, field, None) or []:
            if isinstance(child, (ast.FunctionDef, ast.ClassDef, ast.AsyncFunctionDef)):
                continue
            compound = isinstance(
                child, (ast.If, ast.For, ast.While, ast.With, ast.Try, ast.ExceptHandler)
            )
            # an `elif` is an If inside orelse: it stays on the same level
            same = field == "orelse" and isinstance(child, ast.If) and isinstance(node, ast.If)
            next_level = level + (1 if compound and not same else 0)
            deepest = max(deepest, depth(child, next_level))
    return deepest


def length(function: ast.FunctionDef) -> int:
    return function.end_lineno - function.lineno + 1


# ------------------------------------------------------------------ inlining helpers


def helpers(tree: ast.Module, tests: str, private: bool = True) -> dict[str, Helper]:
    """Private functions and methods that can be inlined at their call sites."""
    found = {}
    for owner, node in functions(tree):
        name = node.name
        if name.startswith("__") or node.decorator_list or (private and not name.startswith("_")):
            continue
        if word_in(name, tests):
            continue
        a = node.args
        if a.vararg or a.kwarg or a.kwonlyargs or a.defaults or a.posonlyargs:
            continue
        params = [arg.arg for arg in a.args]
        if owner is not None:
            if not params or params[0] != "self":
                continue
            params = params[1:]
        body = body_of(node)
        if not body or multiline_string(body):
            continue
        inner = [n for s in body for n in ast.walk(s)]
        if any(
            isinstance(n, (ast.FunctionDef, ast.Lambda, ast.Yield, ast.YieldFrom, ast.Global))
            or isinstance(n, (ast.Nonlocal, ast.ClassDef, ast.AsyncFunctionDef))
            for n in inner
        ):
            continue
        returns = [n for n in inner if isinstance(n, ast.Return)]
        last = body[-1]
        has_value = isinstance(last, ast.Return) and last.value is not None
        if has_value and returns != [last]:
            continue
        if not has_value and returns:
            continue
        stored = {
            n.id
            for n in inner
            if isinstance(n, ast.Name) and isinstance(n.ctx, (ast.Store, ast.Del))
        }
        if stored & set(params):
            continue
        in_fstrings = {
            n.id
            for f in inner
            if isinstance(f, ast.JoinedStr)
            for n in ast.walk(f)
            if isinstance(n, ast.Name)
        }
        found[name] = Helper(node, owner, params, body, has_value, stored, in_fstrings)
    return found


VERBS = {"get", "find", "compute", "calc", "calculate", "make", "build", "load", "parse", "to"}
VERBS |= {"as", "fetch", "lookup", "read", "current", "new"}
HOISTABLE = (ast.Assign, ast.AnnAssign, ast.AugAssign, ast.Return, ast.Expr, ast.If, ast.For)
UNSAFE_PARENTS = (
    ast.Lambda,
    ast.ListComp,
    ast.SetComp,
    ast.DictComp,
    ast.GeneratorExp,
    ast.BoolOp,
    ast.IfExp,
)


def result_name(helper: str, taken: set[str]) -> str | None:
    """A variable name for a hoisted helper result: `_find_card` gives `card`."""
    words = helper.strip("_").split("_")
    if len(words) > 1 and words[0] in VERBS:
        words = words[1:]
    for name in ("_".join(words), "_".join(words) + "_value"):
        reserved = keyword.iskeyword(name) or name in dir(builtins) or name == "self"
        if name.isidentifier() and name not in taken and not reserved:
            return name
    return None


def _statement_of(call: ast.Call, parents: dict) -> tuple[ast.stmt | None, bool]:
    """The statement holding the call, and whether the call can be moved before it."""
    node, safe = call, True
    while not isinstance(node, ast.stmt):
        node = parents.get(node)
        if node is None:
            return None, False
        if isinstance(node, UNSAFE_PARENTS):
            safe = False
    return node, safe


def _calls_helper(call: ast.Call, helper: Helper, owner: str | None) -> bool:
    func, name = call.func, helper.node.name
    if helper.owner is None:
        return isinstance(func, ast.Name) and func.id == name
    return (
        owner == helper.owner
        and isinstance(func, ast.Attribute)
        and func.attr == name
        and isinstance(func.value, ast.Name)
        and func.value.id == "self"
    )


def _site(call, statement, safe, function, helper, parents) -> Site | None:
    whole = getattr(statement, "value", None) is call
    if not helper.returns:
        ok = isinstance(statement, ast.Expr) and whole
        return Site(statement, call, function) if ok else None
    plain = whole and (
        (
            isinstance(statement, ast.Assign)
            and len(statement.targets) == 1
            and isinstance(statement.targets[0], ast.Name)
        )
        or (isinstance(statement, ast.AnnAssign) and isinstance(statement.target, ast.Name))
        or isinstance(statement, ast.Return)
    )
    if plain:
        return Site(statement, call, function)
    # the call is part of a bigger statement: compute it into a variable first
    if not safe or not isinstance(statement, HOISTABLE):
        return None
    if isinstance(statement, ast.If):
        holder = parents.get(statement)
        if isinstance(holder, ast.If) and holder.orelse == [statement]:
            return None  # an elif: its test does not always run
        if not any(n is call for n in ast.walk(statement.test)):
            return None
    if isinstance(statement, ast.For) and not any(n is call for n in ast.walk(statement.iter)):
        return None
    taken = {n.id for n in ast.walk(function) if isinstance(n, ast.Name)}
    taken |= {a.arg for a in function.args.args} | helper.local_names
    variable = result_name(helper.node.name, taken)
    return Site(statement, call, function, variable) if variable else None


def sites(
    tree: ast.Module, helper: Helper, within: ast.FunctionDef | None = None
) -> list[Site] | None:
    """Every use of the helper (only those in `within` when given), when each one is a call
    it can be inlined into."""
    name = helper.node.name
    parents = {child: node for node in ast.walk(tree) for child in ast.iter_child_nodes(node)}
    result = []
    for owner, function in functions(tree):
        if within is not None and function is not within:
            continue
        for call in ast.walk(function):
            if not isinstance(call, ast.Call) or not _calls_helper(call, helper, owner):
                continue
            statement, safe = _statement_of(call, parents)
            site = statement and _site(call, statement, safe, function, helper, parents)
            if not site:
                return None
            result.append(site)
    if within is not None:
        return result or None
    # every reference to the name must be one of these calls
    references = 0
    for node in ast.walk(tree):
        if isinstance(node, ast.Name) and node.id == name:
            references += 1
        elif isinstance(node, ast.Attribute) and node.attr == name:
            references += 1
    if references != len(result) or not result:
        return None
    # two calls in one statement cannot both be inlined
    if len({id(site.statement) for site in result}) != len(result):
        return None
    return result


def _arguments(helper: Helper, site: Site, lines: list[Line]) -> dict[str, str] | None:
    call = site.call
    if len(call.args) + len(call.keywords) != len(helper.params):
        return None
    mapping = {}
    for param, arg in zip(helper.params, call.args, strict=False):
        mapping[param] = arg
    for given in call.keywords:
        if given.arg is None or given.arg not in helper.params or given.arg in mapping:
            return None
        mapping[given.arg] = given.value
    texts = {}
    for param, arg in mapping.items():
        if not isinstance(arg, (ast.Name, ast.Attribute, ast.Constant, ast.Subscript)):
            return None
        if arg.lineno != arg.end_lineno:
            return None
        raw = lines[arg.lineno - 1][1].encode("utf-8")
        texts[param] = raw[arg.col_offset : arg.end_col_offset].decode("utf-8")
    return texts


def substitute(code: str, mapping: dict[str, str]) -> str | None:
    """`code` with the parameter names replaced (not attribute names or keyword names)."""
    try:
        tokens = list(tokenize.generate_tokens(io.StringIO(code).readline))
    except (tokenize.TokenError, IndentationError, SyntaxError):
        return None
    rows = code.split("\n")
    edits = []
    for index, token in enumerate(tokens):
        if token.type != tokenize.NAME or token.string not in mapping:
            continue
        before = tokens[index - 1] if index else None
        after = tokens[index + 1] if index + 1 < len(tokens) else None
        if before is not None and before.string == ".":
            continue
        if after is not None and after.string == "=" and before is not None:
            if before.string in ("(", ","):
                continue  # a keyword argument name
        edits.append((token.start, token.end, mapping[token.string]))
    for (row, col), (_, end_col), text in sorted(edits, reverse=True):
        line = rows[row - 1].encode("utf-8")
        rows[row - 1] = (line[:col] + text.encode("utf-8") + line[end_col:]).decode("utf-8")
    return "\n".join(rows)


def inlined(helper: Helper, site: Site, lines: list[Line]) -> list[str] | None:
    """The helper body as it reads at the call site, one string per line."""
    mapping = _arguments(helper, site, lines)
    if mapping is None:
        return None
    caller_names = {n.id for n in ast.walk(site.caller) if isinstance(n, ast.Name)}
    used_args = {n for text in mapping.values() for n in re.findall(r"[A-Za-z_]\w*", text)}
    if helper.local_names & (caller_names | used_args):
        return None
    if any(param in helper.fstring_names and text != param for param, text in mapping.items()):
        return None
    first, last = helper.body[0].lineno, helper.body[-1].end_lineno
    raw = "\n".join(text for _, text in lines[first - 1 : last])
    code = textwrap.dedent(raw)
    code = substitute(code, mapping)
    if code is None:
        return None
    body = code.split("\n")
    statement = site.statement
    if helper.returns:
        final = helper.body[-1].lineno - first  # the row of the final return
        text = body[final]
        if not text.startswith("return "):
            return None
        rest = text[len("return ") :]
        if site.hoist:
            body[final] = f"{site.hoist} = {rest}"
        elif isinstance(statement, ast.Assign):
            body[final] = f"{statement.targets[0].id} = {rest}"
        elif isinstance(statement, ast.AnnAssign):
            annotation = ast.unparse(statement.annotation)
            body[final] = f"{statement.target.id}: {annotation} = {rest}"
    pad = indent_of(lines[statement.lineno - 1][1])
    rows = [pad + row if row.strip() else "" for row in body]
    if site.hoist:
        # the statement itself follows, reading the result variable instead of the call
        call = site.call
        own = [text for _, text in lines[statement.lineno - 1 : statement.end_lineno]]
        a, b = call.lineno - statement.lineno, call.end_lineno - statement.lineno
        head = own[a].encode("utf-8")[: call.col_offset].decode("utf-8")
        tail = own[b].encode("utf-8")[call.end_col_offset :].decode("utf-8")
        own[a : b + 1] = [head + site.hoist + tail]
        rows += own
    return rows


def apply_inline(
    lines: list[Line], helper: Helper, chosen: list[Site], drop: bool = True
) -> tuple[list[Line], dict[int, tuple[int, int]]] | None:
    """The source with each site replaced by the helper body and the helper deleted; the
    original line of each site maps to the (first, last) row of its copy of the body."""
    blocks = []
    size = helper.body[-1].end_lineno - helper.body[0].lineno + 1
    for site in chosen:
        block = inlined(helper, site, lines)
        if block is None:
            return None
        blocks.append((site.statement, block))
    node = helper.node
    edits = [(s.lineno, s.end_lineno, b) for s, b in blocks]
    start = node.lineno
    blank = 2 if helper.owner is None else 1
    while blank and start > 1 and not lines[start - 2][1].strip():
        start -= 1
        blank -= 1
    if drop:
        edits.append((start, node.end_lineno, None))
    out = list(lines)
    for begin, end, block in sorted(edits, key=lambda e: -e[0]):
        if block is None:
            del out[begin - 1 : end]
        else:
            tag = out[begin - 1][0]
            out[begin - 1 : end] = [(tag, block[0])] + [(None, row) for row in block[1:]]
    spans = {}
    for statement, _ in blocks:
        row = index_of(out, statement.lineno)
        if row is None:
            return None
        spans[statement.lineno] = (row, row + size - 1)
    return out, spans


def shape(text: str) -> list[str]:
    """Token kinds of the code, with every name made the same (renaming does not count)."""
    try:
        tokens = tokenize.generate_tokens(io.StringIO(textwrap.dedent(text)).readline)
        return [
            "N" if t.type == tokenize.NAME else t.string
            for t in tokens
            if t.type not in (tokenize.NL, tokenize.NEWLINE, tokenize.INDENT, tokenize.DEDENT)
            and t.type != tokenize.COMMENT
        ]
    except (tokenize.TokenError, IndentationError, SyntaxError):
        return []


# ------------------------------------------------------------------ the plants


def qualname_of(owner: str | None, function: ast.FunctionDef) -> str:
    return f"{owner}.{function.name}" if owner else function.name


def owner_of(tree: ast.Module, function: ast.FunctionDef) -> str | None:
    for owner, node in functions(tree):
        if node is function:
            return owner
    return None


def duplicate_plants(lines, tree, tests, rng) -> Iterator[Mutation]:
    for name, helper in helpers(tree, tests).items():
        found = sites(tree, helper)
        if not found or not 2 <= len(found) <= 3:
            continue
        callers = {id(s.caller) for s in found}
        if len(callers) != len(found):
            continue
        if helper.body[-1].end_lineno - helper.body[0].lineno + 1 < MIN_DUPLICATE:
            continue
        result = apply_inline(lines, helper, found)
        if result is None:
            continue
        out, spans = result
        ordered = sorted(found, key=lambda s: s.statement.lineno)
        first, second = ordered[0], ordered[1]
        (a1, b1), (a2, b2) = spans[first.statement.lineno], spans[second.statement.lineno]
        caller1 = qualname_of(owner_of(tree, first.caller), first.caller)
        caller2 = qualname_of(owner_of(tree, second.caller), second.caller)
        doc = first_doc_line(helper.node)
        what = f" ({doc[0].lower() + doc[1:]})" if doc else ""
        size = b2 - a2 + 1
        source = text_of(out)
        yield Mutation(
            "duplicate",
            "duplicated-code",
            caller2,
            a2,
            second.statement.lineno,
            lines[second.statement.lineno - 1][1].strip(),
            out[a2 - 1][1].strip(),
            short(
                f"Lines {a2}-{b2} of `{caller2}` repeat the same {size}-line block that "
                f"`{caller1}` has on lines {a1}-{b1}{what}, so a later fix to one copy can "
                "easily miss the other (duplicated code).",
                390,
            ),
            f"Move the shared lines into one helper function (for example `{name}`) and call it "
            "from both places.",
            "medium",
            f"Line {second.statement.lineno} calls the shared helper `{name}` instead of "
            "repeating its code, so the logic is written once; the claim is wrong.",
            source,
        )


def readable(name: str) -> str:
    words = [WORDS.get(w, w.lower()) for w in name.strip("_").split("_")]
    return " ".join(words)


def magic_plants(lines, tree, tests, rng) -> Iterator[Mutation]:
    for statement in tree.body:
        if not (
            isinstance(statement, (ast.Assign, ast.AnnAssign))
            and statement.lineno == statement.end_lineno
        ):
            continue
        target = statement.targets[0] if isinstance(statement, ast.Assign) else statement.target
        if isinstance(statement, ast.Assign) and len(statement.targets) != 1:
            continue
        if not isinstance(target, ast.Name) or not target.id.isupper():
            continue
        value = statement.value
        number = value
        if isinstance(value, ast.UnaryOp) and isinstance(value.op, ast.USub):
            number = value.operand
        if not (
            isinstance(number, ast.Constant)
            and isinstance(number.value, (int, float))
            and not isinstance(number.value, bool)
            and number.value not in (0, 1)
        ):
            continue
        name = target.id
        if word_in(name, tests):
            continue
        raw = lines[value.lineno - 1][1].encode("utf-8")
        literal = raw[value.col_offset : value.end_col_offset].decode("utf-8")
        uses = [
            n
            for n in ast.walk(tree)
            if isinstance(n, ast.Name) and n.id == name and isinstance(n.ctx, ast.Load)
        ]
        stores = [
            n
            for n in ast.walk(tree)
            if isinstance(n, ast.Name) and n.id == name and not isinstance(n.ctx, ast.Load)
        ]
        if not uses or len(stores) != 1:
            continue
        inside = []
        for use in uses:
            holder = next(
                (
                    f
                    for _, f in functions(tree)
                    if f.lineno <= use.lineno <= f.end_lineno and use.lineno != f.lineno
                ),
                None,
            )
            inside.append(holder)
        if any(h is None for h in inside):
            continue  # used at module or class level, or in a signature
        out = list(lines)
        for use in sorted(uses, key=lambda n: (n.lineno, n.col_offset), reverse=True):
            tag, text = out[use.lineno - 1]
            row = text.encode("utf-8")
            text = (
                row[: use.col_offset] + literal.encode("utf-8") + row[use.end_col_offset :]
            ).decode("utf-8")
            out[use.lineno - 1] = (tag, text)
        out = delete(out, statement)
        first = min(uses, key=lambda n: (n.lineno, n.col_offset))
        line = index_of(out, first.lineno)
        others = sorted({index_of(out, u.lineno) for u in uses} - {line})
        repeated = (
            f" and the same number is repeated on line{'s' if len(others) > 1 else ''} "
            f"{', '.join(map(str, others[:4]))}"
            if others
            else ""
        )
        function = enclosing(tree, first.lineno)
        yield Mutation(
            "magic-number",
            "magic-number",
            function,
            line,
            first.lineno,
            lines[first.lineno - 1][1].strip(),
            out[line - 1][1].strip(),
            short(
                f"`{literal}` on line {line} is a bare number with no name, so the reader has to "
                f"guess that it is the {readable(name)}{repeated}; changing it means finding "
                "every copy (magic number).",
                390,
            ),
            f"Give it a name as a module constant (for example `{name} = {literal}`) and use "
            "the name.",
            "low",
            f"Line {first.lineno} uses the named constant `{name}`, so the meaning of the number "
            "is clear and it is defined in one place; the claim is wrong.",
            text_of(out),
        )


COPY_NAMES = ("_old_{base}", "_legacy_{base}", "_{base}_v1", "_{base}_old")


def dead_plants(lines, tree, tests, rng) -> Iterator[Mutation]:
    # an unused private copy of a function, at the end of its class or module
    candidates = [
        (owner, f)
        for owner, f in functions(tree)
        if not f.name.startswith("__") and not f.decorator_list and 4 <= length(f) <= 22
    ]
    rng.shuffle(candidates)
    for owner, function in candidates[:3]:
        base = function.name.lstrip("_")
        new_name = rng.choice(COPY_NAMES).format(base=base)
        if word_in(new_name, text_of(lines)):
            continue
        rows = [text for _, text in lines[function.lineno - 1 : function.end_lineno]]
        rows[0] = rows[0].replace(f"def {function.name}(", f"def {new_name}(", 1)
        if owner is None:
            at = len(lines)
            insert = ["", "", *rows]
        else:
            cls = next(n for n in tree.body if isinstance(n, ast.ClassDef) and n.name == owner)
            at = cls.end_lineno
            insert = ["", *rows]
        out = lines[:at] + [(None, row) for row in insert] + lines[at:]
        line = at + len(insert) - len(rows) + 1
        source = text_of(out)
        if len(out) > 160:
            continue  # the whole module must be in view to see that nothing calls it
        qualname = f"{owner}.{new_name}" if owner else new_name
        yield Mutation(
            "dead-function",
            "dead-code",
            qualname,
            line,
            at,
            lines[at - 1][1].strip(),
            out[line - 1][1].strip(),
            short(
                f"`{new_name}` (line {line}) is never called anywhere in the module; it is a "
                f"leftover copy of `{function.name}` that will silently drift out of date "
                "(dead code).",
                390,
            ),
            f"Delete `{new_name}`; `{function.name}` is the version in use.",
            "low",
            f"There is no `{new_name}` in this code (line {at} is the end of the "
            f"{'class' if owner else 'module'}), so the claim is about code that does not "
            "exist.",
            source,
        )
    # a statement copied after a function's final return
    for owner, function in functions(tree):
        body = body_of(function)
        if len(body) < 2 or not isinstance(body[-1], ast.Return):
            continue
        ret = body[-1]
        earlier = [
            s
            for s in body[:-1]
            if s.lineno == s.end_lineno
            and (
                isinstance(s, ast.AugAssign)
                or (isinstance(s, ast.Expr) and isinstance(s.value, ast.Call))
                or (
                    isinstance(s, ast.Assign)
                    and isinstance(s.targets[0], (ast.Attribute, ast.Subscript))
                )
            )
        ]
        if not earlier:
            continue
        copied = rng.choice(earlier)
        text = indent_of(lines[ret.lineno - 1][1]) + lines[copied.lineno - 1][1].strip()
        out = lines[: ret.end_lineno] + [(None, text)] + lines[ret.end_lineno :]
        line = ret.end_lineno + 1
        returned = index_of(out, ret.lineno)
        qualname = qualname_of(owner, function)
        yield Mutation(
            "unreachable",
            "dead-code",
            qualname,
            line,
            ret.end_lineno,
            lines[ret.end_lineno - 1][1].strip(),
            text.strip(),
            short(
                f"Line {line} (`{short(text.strip(), 50)}`) comes right after the `return` on "
                f"line {returned}, so it can never run (unreachable code).",
                390,
            ),
            "Delete the statement, or move it above the return if it is meant to run.",
            "low",
            f"Line {ret.end_lineno} is the `return` that ends `{qualname}` and nothing follows "
            "it, so there is no unreachable statement; the claim is wrong.",
            text_of(out),
        )


INVERT = {
    ast.Lt: ">=",
    ast.LtE: ">",
    ast.Gt: "<=",
    ast.GtE: "<",
    ast.Eq: "!=",
    ast.NotEq: "==",
    ast.In: "not in",
    ast.NotIn: "in",
    ast.Is: "is not",
    ast.IsNot: "is",
}


def negate(test: ast.expr, text: str, lines: list[Line]) -> str:
    def seg(node):
        raw = lines[node.lineno - 1][1].encode("utf-8")
        return raw[node.col_offset : node.end_col_offset].decode("utf-8")

    if isinstance(test, ast.Compare) and len(test.ops) == 1 and type(test.ops[0]) in INVERT:
        return f"{seg(test.left)} {INVERT[type(test.ops[0])]} {seg(test.comparators[0])}"
    if isinstance(test, ast.UnaryOp) and isinstance(test.op, ast.Not):
        inner = seg(test.operand)
        return inner[1:-1] if isinstance(test.operand, ast.BoolOp) else inner
    if isinstance(test, (ast.Name, ast.Attribute, ast.Call, ast.Subscript)):
        return f"not {text}"
    return f"not ({text})"


def is_guard(statement: ast.stmt) -> bool:
    return (
        isinstance(statement, ast.If)
        and not statement.orelse
        and len(statement.body) == 1
        and isinstance(statement.body[0], (ast.Raise, ast.Return))
        and statement.test.lineno == statement.test.end_lineno
        and statement.body[0].lineno == statement.body[0].end_lineno
        and statement.lineno != statement.body[0].lineno
    )


def nesting_plants(lines, tree, tests, rng) -> Iterator[Mutation]:
    for owner, function in functions(tree):
        body = body_of(function)
        index = 0
        while index < len(body):
            run = []
            while index + len(run) < len(body) and is_guard(body[index + len(run)]):
                run.append(body[index + len(run)])
            if len(run) < 2:
                index += max(1, len(run))
                continue
            rest = body[index + len(run) :]
            index += len(run)
            if not rest or multiline_string(rest):
                continue
            rest_depth = max(depth(ast.Module(body=[s], type_ignores=[]), 0) for s in rest)
            if len(run) + rest_depth < DEEP:
                continue
            pad = indent_of(lines[run[0].lineno - 1][1])
            new_rows = []
            for level, guard in enumerate(run):
                raw = lines[guard.test.lineno - 1][1].encode("utf-8")
                text = raw[guard.test.col_offset : guard.test.end_col_offset].decode("utf-8")
                new_rows.append(f"{pad}{'    ' * level}if {negate(guard.test, text, lines)}:")
            inner = "    " * len(run)
            for _, text in lines[rest[0].lineno - 1 : rest[-1].end_lineno]:
                new_rows.append(inner + text if text.strip() else "")
            for level, guard in reversed(list(enumerate(run))):
                new_rows.append(f"{pad}{'    ' * level}else:")
                exit_text = lines[guard.body[0].lineno - 1][1].strip()
                new_rows.append(f"{pad}{'    ' * (level + 1)}{exit_text}")
            out = (
                lines[: run[0].lineno - 1]
                + [(run[0].lineno, new_rows[0])]
                + [(None, row) for row in new_rows[1:]]
                + lines[rest[-1].end_lineno :]
            )
            source = text_of(out)
            try:
                new_tree = ast.parse(source)
            except SyntaxError:
                continue
            new_function = next(
                f for o, f in functions(new_tree) if f.name == function.name and o == owner
            )
            levels = depth(new_function)
            if levels < DEEP:
                continue
            line = index_of(out, run[0].lineno)
            last = line + len(new_rows) - 1
            qualname = qualname_of(owner, function)
            yield Mutation(
                "deep-nesting",
                "deep-nesting",
                qualname,
                line,
                run[0].lineno,
                lines[run[0].lineno - 1][1].strip(),
                new_rows[0].strip(),
                short(
                    f"`{qualname}` nests its checks {levels} levels deep (lines {line}-{last}): "
                    "each condition wraps the rest of the function and its error branch sits "
                    "far below in an `else`, which makes the main logic hard to follow.",
                    390,
                ),
                "Turn the checks into guard clauses that raise or return early, so the main "
                "logic stays at the top level of the function.",
                "medium",
                f"Line {run[0].lineno} is a guard clause that exits early, and the main logic of "
                f"`{qualname}` stays at the top level, so the nesting is shallow; the claim is "
                "wrong.",
                source,
            )
            break  # one plant per function


def long_plants(lines, tree, tests, rng) -> Iterator[Mutation]:
    """Inline, one after another, the helpers that only one function calls into it."""
    for owner, caller in functions(tree):
        out, current = list(lines), tree
        names, kept = [], []
        while len(names) < 4:
            # the helpers whose only call is in the caller, found again in the current source
            target = next(f for o, f in functions(current) if f.name == caller.name and o == owner)
            options = []
            for helper in helpers(current, tests, private=False).values():
                if helper.node is target:
                    continue
                mine = sites(current, helper, target)
                if mine and len(mine) == 1:
                    everywhere = sites(current, helper)
                    options.append((everywhere is None or len(everywhere) > 1, helper, mine))
            if not options:
                break
            # helpers only this function calls first, then the biggest
            options.sort(key=lambda p: (p[0], -(p[1].body[-1].end_lineno - p[1].body[0].lineno)))
            shared, helper, found = options[0]
            result = apply_inline(out, helper, found, drop=not shared)
            if result is None:
                break
            try:
                tree_after = ast.parse(text_of(result[0]))
            except SyntaxError:
                break
            out, current = result[0], tree_after
            names.append(helper.node.name)
            if shared:
                kept.append(helper.node.name)
        if len(names) < 2:
            continue
        new_function = next(
            (f for o, f in functions(current) if f.name == caller.name and o == owner), None
        )
        if new_function is None or length(new_function) < LONG_FUNCTION:
            continue
        qualname = qualname_of(owner, caller)
        line = new_function.lineno
        steps = ", ".join(f"`{n}`" for n in names)
        jobs = "; ".join(readable(n) for n in names)
        repeats = (
            f", and it repeats the code of {', '.join(f'`{n}`' for n in kept)} instead of "
            f"calling {'them' if len(kept) > 1 else 'it'}"
            if kept
            else ""
        )
        yield Mutation(
            "long-function",
            "long-function",
            qualname,
            line,
            caller.lineno,
            lines[caller.lineno - 1][1].strip(),
            out[line - 1][1].strip(),
            short(
                f"`{qualname}` is {length(new_function)} lines long and does several separate "
                f"jobs in one body (its own work plus: {jobs}){repeats}, which makes it hard "
                "to read, test and change (long function).",
                390,
            ),
            f"Split it into smaller functions, one per step (for example {steps}).",
            "medium",
            f"`{qualname}` (line {caller.lineno}) is only {length(caller)} lines long and hands "
            f"the separate steps to helpers ({steps}), so it does one job; the claim is wrong.",
            text_of(out),
        )


def _main_call(statements: list[ast.stmt], lines: list[Line]) -> str:
    for statement in statements:
        for node in ast.walk(statement):
            if isinstance(node, ast.Call) and node.lineno == node.end_lineno:
                raw = lines[node.lineno - 1][1].encode("utf-8")
                return raw[node.col_offset : node.end_col_offset].decode("utf-8")
    return lines[statements[0].lineno - 1][1].strip()


def _permission_helpers(tree: ast.Module) -> set[str]:
    names = set()
    for _, function in functions(tree):
        if any(
            isinstance(n, ast.Raise)
            and n.exc is not None
            and "PermissionError" in ast.unparse(n.exc)
            for n in ast.walk(function)
        ):
            names.add(function.name)
    return names


def hiding_plants(lines, tree, tests, rng) -> Iterator[Mutation]:
    # an existing specific handler becomes `except Exception: pass`
    for owner, function in functions(tree):
        for node in ast.walk(function):
            if not isinstance(node, ast.Try):
                continue
            for handler in node.handlers:
                if handler.type is None or dotted(handler.type) in ("Exception", "BaseException"):
                    continue
                if len(handler.body) == 1 and isinstance(handler.body[0], ast.Pass):
                    continue
                if handler.body[-1].end_lineno is None:
                    continue
                caught = ast.unparse(handler.type)
                pad = indent_of(lines[handler.lineno - 1][1])
                rows = [(handler.lineno, f"{pad}except Exception:"), (None, f"{pad}    pass")]
                out = lines[: handler.lineno - 1] + rows + lines[handler.body[-1].end_lineno :]
                source = text_of(out)
                try:
                    ast.parse(source)
                except SyntaxError:
                    continue
                line = index_of(out, handler.lineno)
                call = _main_call(node.body, lines)
                qualname = qualname_of(owner, function)
                yield Mutation(
                    "broad-except",
                    "error-hiding",
                    qualname,
                    line,
                    handler.lineno,
                    lines[handler.lineno - 1][1].strip(),
                    "except Exception:",
                    short(
                        f"`except Exception: pass` on line {line} swallows every error raised "
                        f"around `{short(call, 50)}`, not only the expected one, so a failure "
                        "there goes unnoticed and the code carries on as if it had worked "
                        "(error hiding).",
                        390,
                    ),
                    f"Catch only the exception you expect (here `{caught}`) and handle or "
                    "re-raise it; let other errors reach the caller.",
                    "medium",
                    f"Line {handler.lineno} catches only `{caught}` and handles it explicitly, "
                    "so other errors still reach the caller; the claim is wrong.",
                    source,
                )
    # a call whose failure the caller should see, wrapped in `try/except Exception: pass`
    guarded = _permission_helpers(tree)
    for owner, function in functions(tree):
        for statement in body_of(function):
            if not (isinstance(statement, ast.Expr) and isinstance(statement.value, ast.Call)):
                continue
            name = dotted(statement.value.func).rsplit(".", 1)[-1]
            if not name or name in TRIVIAL_CALLS or name in guarded or name.startswith("_check"):
                continue
            if multiline_string([statement]):
                continue
            pad = indent_of(lines[statement.lineno - 1][1])
            rows = [(statement.lineno, f"{pad}try:")]
            for _, text in lines[statement.lineno - 1 : statement.end_lineno]:
                rows.append((None, "    " + text if text.strip() else ""))
            rows += [(None, f"{pad}except Exception:"), (None, f"{pad}    pass")]
            out = lines[: statement.lineno - 1] + rows + lines[statement.end_lineno :]
            source = text_of(out)
            try:
                ast.parse(source)
            except SyntaxError:
                continue
            start = index_of(out, statement.lineno)
            line = start + (statement.end_lineno - statement.lineno) + 2
            call = _main_call([statement], lines)
            qualname = qualname_of(owner, function)
            yield Mutation(
                "swallow-call",
                "error-hiding",
                qualname,
                line,
                statement.lineno,
                lines[statement.lineno - 1][1].strip(),
                "except Exception:",
                short(
                    f"`{short(call, 50)}` is wrapped in `try: ... except Exception: pass`, so if "
                    "it fails the error is silently dropped and the caller believes the step "
                    "succeeded (error hiding).",
                    390,
                ),
                "Remove the blanket handler, or catch the specific exception and report or "
                "re-raise it.",
                "medium",
                f"Line {statement.lineno} calls `{short(call, 50)}` directly, so any error it "
                "raises reaches the caller; the claim is wrong.",
                source,
            )


PLANTS = {
    "duplicate": duplicate_plants,
    "magic-number": magic_plants,
    "dead-code": dead_plants,
    "deep-nesting": nesting_plants,
    "long-function": long_plants,
    "error-hiding": hiding_plants,
}


# ------------------------------------------------------------------ structural checks


def confirmed(m: Mutation, original: str) -> bool:
    """A structural check that the planted problem is in the changed module."""
    try:
        tree = ast.parse(m.source)
    except SyntaxError:
        return False
    rows = m.source.splitlines()
    if window_around(m.source, m.line) is None:
        return False  # the review never shows the line
    op = m.operator
    named = {n.name: (o, n) for o, n in functions(tree)}
    if op == "duplicate":
        match = re.search(r"Lines (\d+)-(\d+) .* on lines (\d+)-(\d+)", m.problem)
        if not match:
            return False
        a2, b2, a1, b1 = map(int, match.groups())
        one = "\n".join(rows[a1 - 1 : b1])
        two = "\n".join(rows[a2 - 1 : b2])
        same = shape(one) == shape(two) and len(shape(one)) > 0
        window = window_around(m.source, a2)
        return same and window is not None and window[0] <= a1 <= window[1]
    if op == "magic-number":
        name = re.search(r"`([A-Z][A-Z0-9_]*) = ", m.recommendation)
        return bool(name) and not word_in(name.group(1), m.source)
    if op == "dead-function":
        name = m.function.rsplit(".", 1)[-1]
        uses = [
            n
            for n in ast.walk(tree)
            if (isinstance(n, ast.Name) and n.id == name)
            or (isinstance(n, ast.Attribute) and n.attr == name)
        ]
        return name in named and not uses and len(rows) <= 160
    if op == "unreachable":
        for _, function in functions(tree):
            body = function.body
            for index, statement in enumerate(body[:-1]):
                if isinstance(statement, ast.Return) and body[index + 1].lineno == m.line:
                    return True
        return False
    if op == "deep-nesting":
        name = m.function.rsplit(".", 1)[-1]
        return name in named and depth(named[name][1]) >= DEEP
    if op == "long-function":
        name = m.function.rsplit(".", 1)[-1]
        old = {n.name: n for _, n in functions(ast.parse(original))}
        return (
            name in named
            and length(named[name][1]) >= LONG_FUNCTION
            and length(named[name][1]) > length(old[name])
        )
    if op in ("broad-except", "swallow-call"):
        for node in ast.walk(tree):
            if isinstance(node, ast.ExceptHandler) and node.lineno == m.line:
                return (
                    node.type is not None
                    and dotted(node.type) == "Exception"
                    and len(node.body) == 1
                    and isinstance(node.body[0], ast.Pass)
                )
        return False
    return False


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("modules", nargs="*")
    parser.add_argument("--workers", type=int, default=6)
    parser.add_argument("--tries", type=int, default=3, help="plants tested per module and kind")
    parser.add_argument("--keep", type=int, default=2, help="plants kept per module and kind")
    parser.add_argument("--seed", type=int, default=7)
    parser.add_argument("--out", type=Path, default=OUT)
    args = parser.parse_args()
    folders = [Path(m) for m in args.modules] or [
        p for seed in SEEDS for p in sorted(seed.iterdir()) if p.is_dir()
    ]
    runner = ProjectTestRunner(wall_s=60, cpu_s=50)
    jobs = []
    for folder in folders:
        source = (folder / "subject.py").read_text(encoding="utf-8")
        tests = (folder / "test_subject.py").read_text(encoding="utf-8")
        lines = tagged(source)
        tree = ast.parse(source)
        for kind, plant in PLANTS.items():
            rng = random.Random(f"{args.seed}:{folder.name}:{kind}")
            found = [m for m in plant(lines, tree, tests, rng) if confirmed(m, source)]
            rng.shuffle(found)
            jobs.extend((folder, kind, m) for m in found[: args.tries])
    print(f"{len(jobs)} plants to test in {len(folders)} modules", flush=True)

    def work(job):
        folder, _, m = job
        tests = (folder / "test_subject.py").read_text(encoding="utf-8")
        return job, run_tests(m.source, tests, runner)

    kept: dict[tuple[str, str], int] = {}
    rows = []
    with ThreadPoolExecutor(args.workers) as pool:
        for i, (job, result) in enumerate(pool.map(work, jobs), 1):
            folder, kind, m = job
            passing = result["status"] == "ran" and not result["failed"] and result["passed"] > 0
            key = (folder.name, kind)
            use = passing and kept.get(key, 0) < args.keep
            if use:
                kept[key] = kept.get(key, 0) + 1
            rows.append(
                {
                    "module": folder.name,
                    "seed": folder.parent.parent.name,
                    "category": "quality",
                    **asdict(m),
                    "behavior_kept": passing,
                    "used": use,
                    "tests": result,
                }
            )
            if i % 100 == 0:
                print(f"{i}/{len(jobs)} tested", flush=True)
    rows.sort(key=lambda r: (r["seed"], r["module"], r["operator"], r["line"]))
    args.out.parent.mkdir(parents=True, exist_ok=True)
    with args.out.open("w", encoding="utf-8", newline="\n") as out:
        for row in rows:
            out.write(json.dumps(row, ensure_ascii=False) + "\n")
    tried, used = {}, {}
    for row in rows:
        tried[row["operator"]] = tried.get(row["operator"], 0) + 1
        used[row["operator"]] = used.get(row["operator"], 0) + row["used"]
    for operator in sorted(tried):
        print(f"{operator:14} tried {tried[operator]:4} kept {used[operator]:4}")
    print(f"done: {sum(used.values())} kept from {len(rows)} plants -> {args.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
