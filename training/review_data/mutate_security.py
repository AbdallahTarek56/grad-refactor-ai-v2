"""Turn one secure pattern at a time into its vulnerable form in the security seed modules.

    python -m uv run python training/review_data/mutate_security.py [--workers 6] [--seed 7]
        [--keep 2] [--out datasets/review_train/v1/security_mutants.jsonl] [module dir ...]

The modules under datasets/review_seed_security/v1 do security-relevant things correctly
(validate_security_seed.py checks this). Every mutation here changes one place in one
module into the vulnerable form a hurried developer would write:

- sql-*: `execute("... = ?", (name,))` becomes SQL built with an f-string, str.format,
  concatenation or % from the values (SQL injection);
- path-no-check / path-no-resolve: the containment check of a path built from input is
  deleted, or the `.resolve()` that collapses `..` is dropped (path traversal);
- random-token: `secrets.*` becomes the `random` module (predictable tokens);
- compare-eq: `hmac.compare_digest(a, b)` becomes `a == b` (timing attack);
- drop-permission: a permission or ownership check is deleted (missing authorization);
- drop-escape: `html.escape(x)` becomes `x` (cross-site scripting);
- shell-string / drop-quote: an argument list becomes one shell string with shell=True,
  or `shlex.quote(x)` becomes `x` (command injection);
- eval-parse: `json.loads` / `ast.literal_eval` becomes `eval` (code injection);
- drop-allow-list: an allow-list check (redirect hosts, schemes, types) is deleted.

The module's tests then run on the changed copy in the project test runner. A mutation
is kept when the vulnerable form is confirmed in the AST of the changed line and either a
test fails, or the property is one no test can observe (random-token, compare-eq: the
output looks the same, only its predictability or timing changes). Imports the change
needs are added (`import random`) and imports it leaves unused are removed, so the
changed module stays clean for ruff.

Each output line describes one tried mutation: module, function, operator, the line it
is reported on in the changed source (`line`) and the matching line of the original
(`orig_line`), both lines' text, the problem, recommendation and severity of the finding,
a sentence that refutes the same claim on the original code (`fine_reason`), the full
changed source, and the test result.
"""

from __future__ import annotations

import argparse
import ast
import json
import random
import re
import sys
from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict, dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from mutate import run_tests  # noqa: E402

from refactor_ai.project.testrun import ProjectTestRunner  # noqa: E402

SEED = ROOT / "datasets" / "review_seed_security" / "v1"
OUT = ROOT / "datasets" / "review_train" / "v1" / "security_mutants.jsonl"

# Properties no test can observe: the output looks the same, only its predictability or
# its timing changes. These are kept on the AST check alone.
UNOBSERVABLE = {"random-token", "compare-eq"}
RUNNER_WORDS = {"run", "runner", "_run", "popen", "check_output", "check_call", "call", "spawn"}
NUMERIC_NAME = re.compile(
    r"(^|_)(id|ids|count|limit|offset|amount|cents|size|total|qty|quantity|n|age|year|"
    r"day|days|seconds|minutes|attempts|number|level|rank|score|position|priority|version)$"
)
SQL_STYLES = ("fstring", "format", "concat", "percent")

# A line of the source being edited: (its line number in the original, its text).
Line = tuple[int | None, str]


@dataclass
class Mutation:
    operator: str
    kind: str
    function: str
    line: int  # 1-based line the finding is reported on, in the mutated source
    orig_line: int  # the matching line in the original source
    old: str  # the original line (stripped)
    new: str  # the mutated line (stripped)
    problem: str
    recommendation: str
    severity: str
    fine_reason: str
    source: str


def dotted(node: ast.AST) -> str:
    if isinstance(node, ast.Name):
        return node.id
    if isinstance(node, ast.Attribute):
        return f"{dotted(node.value)}.{node.attr}"
    return ""


def short(text: str, limit: int = 70) -> str:
    text = " ".join(text.split())
    return text if len(text) <= limit else text[: limit - 3] + "..."


def tagged(source: str) -> list[Line]:
    return [(n, text) for n, text in enumerate(source.splitlines(), 1)]


def text_of(lines: list[Line]) -> str:
    return "\n".join(text for _, text in lines) + "\n"


def index_of(lines: list[Line], tag: int) -> int | None:
    """The 1-based position of the line that was line `tag` of the original."""
    for position, (line_tag, _) in enumerate(lines, 1):
        if line_tag == tag:
            return position
    return None


def segment(lines: list[Line], node: ast.AST) -> str:
    """The source text of a node (several lines joined with newlines)."""
    if node.lineno == node.end_lineno:
        raw = lines[node.lineno - 1][1].encode("utf-8")
        return raw[node.col_offset : node.end_col_offset].decode("utf-8")
    first = lines[node.lineno - 1][1].encode("utf-8")[node.col_offset :].decode("utf-8")
    middle = [text for _, text in lines[node.lineno : node.end_lineno - 1]]
    last = lines[node.end_lineno - 1][1].encode("utf-8")[: node.end_col_offset].decode("utf-8")
    return "\n".join([first, *middle, last])


def splice(lines: list[Line], node: ast.AST, text: str) -> list[Line]:
    """`node` (possibly several lines) replaced by `text` on one line."""
    head = lines[node.lineno - 1][1].encode("utf-8")[: node.col_offset].decode("utf-8")
    tail = lines[node.end_lineno - 1][1].encode("utf-8")[node.end_col_offset :].decode("utf-8")
    tag = lines[node.lineno - 1][0]
    return lines[: node.lineno - 1] + [(tag, head + text + tail)] + lines[node.end_lineno :]


def delete(lines: list[Line], node: ast.stmt) -> list[Line]:
    return lines[: node.lineno - 1] + lines[node.end_lineno :]


def fix_imports(lines: list[Line], add: tuple[str, ...], drop: tuple[str, ...]) -> list[Line]:
    """Add `import <name>` lines in sorted place and remove imports left unused."""
    tree = ast.parse(text_of(lines))
    plain = [
        node
        for node in tree.body
        if isinstance(node, ast.Import) and len(node.names) == 1 and node.lineno == node.end_lineno
    ]
    used = {n.id for n in ast.walk(tree) if isinstance(n, ast.Name)}
    removals = [
        node
        for node in plain
        if node.names[0].name in drop
        and node.names[0].asname is None
        and node.names[0].name not in used
    ]
    imported = {node.names[0].name for node in plain}
    insertions = []
    for name in add:
        if name in imported:
            continue
        if not plain:
            return []
        after = [node for node in plain if node.names[0].name < name]
        if after:
            insertions.append((after[-1].lineno, name))  # insert below this line
        else:
            insertions.append((plain[0].lineno - 1, name))
    out = list(lines)
    edits = [(node.lineno, "drop", "") for node in removals] + [
        (line, "add", name) for line, name in insertions
    ]
    for line, action, name in sorted(edits, key=lambda e: (-e[0], e[1] == "drop", e[2])):
        if action == "drop":
            del out[line - 1]
        else:
            out.insert(line, (None, f"import {name}"))
    return out


def enclosing(tree: ast.Module, line: int) -> str:
    """The qualified name of the innermost top-level function or method around `line`."""
    for node in tree.body:
        if isinstance(node, ast.FunctionDef) and node.lineno <= line <= node.end_lineno:
            return node.name
        if isinstance(node, ast.ClassDef) and node.lineno <= line <= node.end_lineno:
            for child in node.body:
                if isinstance(child, ast.FunctionDef) and child.lineno <= line <= child.end_lineno:
                    return f"{node.name}.{child.name}"
            return node.name
    return "<module>"


def parent_map(tree: ast.AST) -> dict[ast.AST, ast.AST]:
    return {child: node for node in ast.walk(tree) for child in ast.iter_child_nodes(node)}


def raised_name(body: list[ast.stmt]) -> str | None:
    if len(body) != 1 or not isinstance(body[0], ast.Raise) or body[0].exc is None:
        return None
    exc = body[0].exc.func if isinstance(body[0].exc, ast.Call) else body[0].exc
    return dotted(exc)


def raised_message(body: list[ast.stmt]) -> str | None:
    """The literal text of a `raise X("...")` (f-string parts kept as their code)."""
    exc = body[0].exc
    if not isinstance(exc, ast.Call) or not exc.args:
        return None
    arg = exc.args[0]
    if isinstance(arg, ast.Constant) and isinstance(arg.value, str):
        return arg.value
    if isinstance(arg, ast.JoinedStr):
        parts = []
        for value in arg.values:
            if isinstance(value, ast.Constant):
                parts.append(str(value.value))
            elif isinstance(value, ast.FormattedValue):
                parts.append(ast.unparse(value.value))
        return "".join(parts)
    return None


def statement_containing(tree: ast.Module, node: ast.AST) -> tuple[list[ast.stmt], int] | None:
    """The statement list and index of the statement that holds `node`."""
    for holder in ast.walk(tree):
        for field in ("body", "orelse", "finalbody"):
            block = getattr(holder, field, None)
            if not isinstance(block, list):
                continue
            for index, statement in enumerate(block):
                if statement is node:
                    return block, index
    return None


# ---------------------------------------------------------------- the mutation operators


def _sql_value(expr: str) -> tuple[str, bool]:
    """A parameter's code and whether it is written between quotes in the SQL text."""
    name = expr.rsplit(".", 1)[-1].lower()
    return expr, not NUMERIC_NAME.search(name)


def sql_mutations(lines: list[Line], tree: ast.Module, rng: random.Random) -> Iterator[Mutation]:
    for node in ast.walk(tree):
        if not (
            isinstance(node, ast.Call)
            and isinstance(node.func, ast.Attribute)
            and node.func.attr == "execute"
            and len(node.args) == 2
            and not node.keywords
            and isinstance(node.args[0], ast.Constant)
            and isinstance(node.args[0].value, str)
            and node.args[0].lineno == node.args[0].end_lineno
            and isinstance(node.args[1], (ast.Tuple, ast.List))
        ):
            continue
        sql, params = node.args[0].value, node.args[1].elts
        if sql.count("?") != len(params) or not params or any("'" in p for p in sql.split("?")):
            continue
        if '"' in sql or "{" in sql or "%" in sql:
            continue
        exprs = [segment(lines, p) for p in params]
        if any("\n" in e or '"' in e for e in exprs):
            continue
        style = rng.choice(SQL_STYLES)
        pieces = sql.split("?")
        values = [_sql_value(e) for e in exprs]
        if style == "fstring":
            body = pieces[0]
            for (expr, quoted), piece in zip(values, pieces[1:], strict=True):
                body += (f"'{{{expr}}}'" if quoted else f"{{{expr}}}") + piece
            text = f'f"{body}"'
            how = "an f-string"
        elif style == "format":
            body = pieces[0]
            for (_, quoted), piece in zip(values, pieces[1:], strict=True):
                body += ("'{}'" if quoted else "{}") + piece
            text = f'"{body}".format({", ".join(e for e, _ in values)})'
            how = "str.format"
        elif style == "percent":
            body = pieces[0]
            for (_, quoted), piece in zip(values, pieces[1:], strict=True):
                body += ("'%s'" if quoted else "%s") + piece
            args = ", ".join(e for e, _ in values)
            text = f'"{body}" % ({args}{"," if len(values) == 1 else ""})'
            how = "% formatting"
        else:
            parts = []
            current = pieces[0]
            for (expr, quoted), piece in zip(values, pieces[1:], strict=True):
                parts.append(f'"{current}{chr(39) if quoted else ""}"')
                parts.append(expr if quoted else f"str({expr})")
                current = ("'" if quoted else "") + piece
            if current:
                parts.append(f'"{current}"')
            text = " + ".join(parts)
            how = "string concatenation"
        call = f"{segment(lines, node.func)}({text})"
        new_lines = splice(lines, node, call)
        names = ", ".join(f"`{e}`" for e in exprs[:3])
        receiver = segment(lines, node.func)
        line = node.lineno
        yield Mutation(
            f"sql-{style}",
            "sql-injection",
            enclosing(tree, line),
            line,
            line,
            lines[line - 1][1].strip(),
            "",
            short(
                f"The SQL passed to `{short(receiver, 40)}` is built with {how} from {names}, "
                "so a crafted value (for example one containing `' OR '1'='1`) changes the "
                "query (SQL injection).",
                380,
            ),
            "Keep the `?` placeholders in a constant SQL string and pass the values as the "
            "second argument of execute().",
            "high",
            f"Line {line} keeps the SQL constant and passes {names} as `?` parameters, so the "
            "values can never change the query; the claim is wrong.",
            text_of(new_lines),
        )


def path_mutations(lines: list[Line], tree: ast.Module) -> Iterator[Mutation]:
    for node in ast.walk(tree):
        if not isinstance(node, ast.If) or node.orelse or raised_name(node.body) is None:
            continue
        calls = [n for n in ast.walk(node.test) if isinstance(n, ast.Call)]
        check = next(
            (
                c
                for c in calls
                if dotted(c.func).endswith(".is_relative_to")
                or dotted(c.func) == "os.path.commonpath"
            ),
            None,
        )
        if check is None:
            continue
        place = statement_containing(tree, node)
        if place is None:
            continue
        block, index = place
        if len(block) < 2:
            continue
        checked = (
            segment(lines, check.func.value) if isinstance(check.func, ast.Attribute) else "path"
        )
        if dotted(check.func) == "os.path.commonpath":
            checked = "path"
        # where the path is built: the assignment of the checked name before the check
        built = None
        for statement in reversed(block[:index]):
            targets = getattr(statement, "targets", None) or [getattr(statement, "target", None)]
            if any(isinstance(t, ast.Name) and t.id == checked for t in targets if t):
                built = statement
                break
        function = enclosing(tree, node.lineno)
        base = (
            segment(lines, check.args[0])
            if check.args and isinstance(check.func, ast.Attribute)
            else "the base folder"
        )
        test = segment(lines, node.test)
        if "\n" in test:
            continue
        # 1. the containment check deleted
        report = built.lineno if built is not None else block[index - 1].lineno
        new_lines = delete(lines, node)
        try:
            ast.parse(text_of(new_lines))
        except SyntaxError:
            continue
        yield Mutation(
            "path-no-check",
            "path-traversal",
            function,
            report,
            report,
            lines[report - 1][1].strip(),
            lines[report - 1][1].strip(),
            short(
                f"`{checked}` is built from input and used without checking that it stays "
                f"inside `{short(base, 30)}`, so a name like `../../secret.txt` or an absolute "
                "path reaches files outside the intended folder (path traversal).",
                380,
            ),
            f"Resolve the path and reject it unless `{checked}.is_relative_to({short(base, 30)})`.",
            "high",
            f"Line {node.lineno} checks `{short(test, 60)}` and raises before the path is used, "
            "so names that leave the folder are rejected; the claim is wrong.",
            text_of(new_lines),
        )
        # 2. the resolve() dropped from where the path is built
        if built is None:
            continue
        for call in ast.walk(built):
            if (
                isinstance(call, ast.Call)
                and isinstance(call.func, ast.Attribute)
                and call.func.attr == "resolve"
                and not call.args
                and isinstance(call.func.value, ast.BinOp)
                and isinstance(call.func.value.op, ast.Div)
                and call.lineno == call.end_lineno
            ):
                inner = segment(lines, call.func.value)
                new_lines = splice(lines, call, inner)
                line = call.lineno
                yield Mutation(
                    "path-no-resolve",
                    "path-traversal",
                    function,
                    line,
                    line,
                    lines[line - 1][1].strip(),
                    "",
                    short(
                        f"`{checked}` is joined as `{short(inner, 40)}` without `.resolve()`, so "
                        f"`..` parts are not collapsed and the `is_relative_to` check on line "
                        f"{node.lineno} passes for names like `../../secret.txt` that point "
                        "outside the folder (path traversal).",
                        380,
                    ),
                    "Call `.resolve()` on the joined path before checking that it is inside the "
                    "base folder.",
                    "high",
                    f"Line {line} resolves the joined path before the containment check, so `..` "
                    "parts are collapsed and escaping names are rejected; the claim is wrong.",
                    text_of(new_lines),
                )
                break


TOKEN_REPLACEMENTS = {
    "token_hex": ("random.randbytes({n}).hex()", ("random",), "random.randbytes"),
    "token_bytes": ("random.randbytes({n})", ("random",), "random.randbytes"),
    "token_urlsafe": (
        '"".join(random.choices(string.ascii_letters + string.digits, k={n}))',
        ("random", "string"),
        "random.choices",
    ),
    "choice": ("random.choice({n})", ("random",), "random.choice"),
    "randbelow": ("random.randrange({n})", ("random",), "random.randrange"),
}


def _assigned_name(tree: ast.Module, node: ast.AST) -> str | None:
    """The name (or attribute) the statement holding `node` assigns to, if any."""
    for statement in ast.walk(tree):
        if isinstance(statement, (ast.Assign, ast.AnnAssign)) and any(
            n is node for n in ast.walk(statement.value or statement)
        ):
            target = statement.targets[0] if isinstance(statement, ast.Assign) else statement.target
            if isinstance(target, (ast.Name, ast.Attribute)):
                return dotted(target) or None
    return None


def token_mutations(lines: list[Line], tree: ast.Module) -> Iterator[Mutation]:
    for node in ast.walk(tree):
        if not (
            isinstance(node, ast.Call)
            and dotted(node.func).startswith("secrets.")
            and node.func.attr in TOKEN_REPLACEMENTS
            and len(node.args) == 1
            and node.lineno == node.end_lineno
        ):
            continue
        template, imports, used = TOKEN_REPLACEMENTS[node.func.attr]
        argument = segment(lines, node.args[0])
        text = template.format(n=argument)
        new_lines = fix_imports(splice(lines, node, text), imports, ("secrets",))
        if not new_lines:
            continue
        tag = node.lineno
        line = index_of(new_lines, tag)
        what = _assigned_name(tree, node) or "the secret value"
        what = what if what == "the secret value" else f"`{what}`"
        yield Mutation(
            "random-token",
            "insecure-random",
            enclosing(tree, tag),
            line,
            tag,
            lines[tag - 1][1].strip(),
            new_lines[line - 1][1].strip(),
            short(
                f"{what[0].upper() + what[1:]} on line {line} is made with `{used}` from the "
                "`random` module, whose Mersenne Twister output can be predicted from earlier "
                "values, so an attacker who sees a few of them can guess the ones issued to "
                "other users.",
                380,
            ),
            f"Use the `secrets` module (`secrets.{node.func.attr}({short(argument, 30)})`) for "
            "tokens and codes.",
            "high",
            f"Line {tag} uses `secrets.{node.func.attr}`, which draws from the operating "
            "system's secure random source, so the values cannot be predicted; the claim is "
            "wrong.",
            text_of(new_lines),
        )


def compare_mutations(lines: list[Line], tree: ast.Module) -> Iterator[Mutation]:
    parents = parent_map(tree)
    for node in ast.walk(tree):
        if not (
            isinstance(node, ast.Call)
            and dotted(node.func) in ("hmac.compare_digest", "secrets.compare_digest")
            and len(node.args) == 2
            and node.lineno == node.end_lineno
        ):
            continue
        a, b = (segment(lines, arg) for arg in node.args)
        parent = parents.get(node)
        target, op = node, "=="
        if isinstance(parent, ast.UnaryOp) and isinstance(parent.op, ast.Not):
            target, op = parent, "!="
        new_lines = splice(lines, target, f"{a} {op} {b}")
        module = dotted(node.func).split(".")[0]
        new_lines = fix_imports(new_lines, (), (module,))
        if not new_lines:
            continue
        tag = node.lineno
        line = index_of(new_lines, tag)
        yield Mutation(
            "compare-eq",
            "timing-attack",
            enclosing(tree, tag),
            line,
            tag,
            lines[tag - 1][1].strip(),
            new_lines[line - 1][1].strip(),
            short(
                f"The secret is checked with `{short(a, 30)} {op} {short(b, 30)}`, which stops at "
                "the first different character, so response times reveal how much of a "
                "guessed value is right (timing attack).",
                380,
            ),
            f"Compare secrets with `hmac.compare_digest({short(a, 30)}, {short(b, 30)})`.",
            "medium",
            f"Line {tag} compares the values with `{dotted(node.func)}`, which takes the same "
            "time wherever they differ; the claim is wrong.",
            text_of(new_lines),
        )


def _helpers_raising(tree: ast.Module, error: str) -> set[str]:
    """Functions and methods whose body is only checks that raise `error`."""
    names = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.FunctionDef):
            raises = [
                n
                for n in ast.walk(node)
                if isinstance(n, ast.Raise)
                and n.exc is not None
                and dotted(n.exc.func if isinstance(n.exc, ast.Call) else n.exc) == error
            ]
            returns = [n for n in ast.walk(node) if isinstance(n, ast.Return) and n.value]
            if raises and not returns:
                names.add(node.name)
    return names


# Words that mark a check as one about who may act (ownership, membership, roles), as
# opposed to a PermissionError raised for a bad signature, a lockout or a rate limit.
WHO = re.compile(
    r"owner|user|role|admin|member|author|organi[sz]er|moderator|creator|editor|viewer|shar|"
    r"staff|assignee|actor|requester|operator|auditor|manager|account|permission|can_|may_|"
    r"allowed_to|access",
    re.IGNORECASE,
)

OWNERSHIP = re.compile(
    r"owner|author|creator|organi[sz]er|assignee|shar|member|viewer|editor|own", re.IGNORECASE
)


def permission_mutations(lines: list[Line], tree: ast.Module) -> Iterator[Mutation]:
    helpers = _helpers_raising(tree, "PermissionError")
    for node in ast.walk(tree):
        check, rule = None, None
        if (
            isinstance(node, ast.If)
            and not node.orelse
            and raised_name(node.body) == "PermissionError"
        ):
            check = segment(lines, node.test)
            rule = raised_message(node.body)
        elif (
            isinstance(node, ast.Expr)
            and isinstance(node.value, ast.Call)
            and dotted(node.value.func).rsplit(".", 1)[-1] in helpers
        ):
            check = segment(lines, node.value)
        if check is None or "\n" in check or not WHO.search(f"{check} {rule or ''}"):
            continue
        function = enclosing(tree, node.lineno)
        if function.rsplit(".", 1)[-1] in helpers:
            continue  # the helper itself: deleting its check is reported at its callers
        place = statement_containing(tree, node)
        if place is None:
            continue
        block, index = place
        if index + 1 >= len(block):
            continue
        action = block[index + 1]
        new_lines = delete(lines, node)
        try:
            ast.parse(text_of(new_lines))
        except SyntaxError:
            continue
        tag = action.lineno
        line = index_of(new_lines, tag)
        if isinstance(node, ast.Expr):
            how = f"it never calls `{short(check, 60)}` before acting"
        else:
            how = f"it never checks `{short(check, 60)}` and raises PermissionError"
        if rule:
            rule_text = rule[0].lower() + rule[1:]
            how += f", so nothing enforces that {short(rule_text.rstrip('.'), 80)}"
        if OWNERSHIP.search(f"{check} {rule or ''}"):
            danger = "any user can act on records that are not theirs (missing ownership check)"
        else:
            danger = "users without the required role or access can do it (missing authorization)"
        yield Mutation(
            "drop-permission",
            "missing-authorization",
            function,
            line,
            node.lineno,
            lines[tag - 1][1].strip(),
            new_lines[line - 1][1].strip(),
            short(
                f"`{function}` acts on line {line} without a permission check: {how}; {danger}.",
                380,
            ),
            "Check that the acting user owns the record (or has the needed role) and raise "
            "PermissionError before acting.",
            "high",
            f"Line {node.lineno} checks `{short(check, 60)}` before the action and raises "
            "PermissionError for other users, so the action is protected; the claim is wrong.",
            text_of(new_lines),
        )


def escape_mutations(lines: list[Line], tree: ast.Module) -> Iterator[Mutation]:
    for node in ast.walk(tree):
        if not (
            isinstance(node, ast.Call)
            and dotted(node.func) == "html.escape"
            and node.args
            and node.lineno == node.end_lineno
        ):
            continue
        value = segment(lines, node.args[0])
        if not value or segment(lines, node).split("(")[0] != "html.escape":
            continue
        new_lines = fix_imports(splice(lines, node, value), (), ("html",))
        if not new_lines:
            continue
        tag = node.lineno
        line = index_of(new_lines, tag)
        yield Mutation(
            "drop-escape",
            "cross-site-scripting",
            enclosing(tree, tag),
            line,
            tag,
            lines[tag - 1][1].strip(),
            new_lines[line - 1][1].strip(),
            short(
                f"`{short(value, 40)}` is written into the HTML without `html.escape`, so a "
                "value like `<script>alert(1)</script>` runs in the reader's browser "
                "(cross-site scripting).",
                380,
            ),
            f"Escape the value with `html.escape({short(value, 30)})` before putting it in HTML.",
            "high",
            f"Line {tag} passes `{short(value, 40)}` through `html.escape`, so markup in it is "
            "shown as text; the claim is wrong.",
            text_of(new_lines),
        )


def command_mutations(lines: list[Line], tree: ast.Module) -> Iterator[Mutation]:
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue
        name = dotted(node.func)
        last = name.rsplit(".", 1)[-1].lower()
        # an argument list for a runner becomes one shell string with shell=True
        if last in RUNNER_WORDS and node.args and isinstance(node.args[0], ast.List):
            elements = node.args[0].elts
            if not elements or any(isinstance(e, ast.Starred) for e in elements):
                continue
            words = []
            inputs = []
            for element in elements:
                if isinstance(element, ast.Constant) and isinstance(element.value, str):
                    words.append(element.value.replace("{", "{{").replace("}", "}}"))
                else:
                    inner = element
                    if (
                        isinstance(element, ast.Call)
                        and dotted(element.func) == "str"
                        and len(element.args) == 1
                        and not element.keywords
                    ):
                        inner = element.args[0]
                    expr = segment(lines, inner)
                    if "\n" in expr or '"' in expr:
                        words = []
                        break
                    inputs.append(expr)
                    words.append(f"{{{expr}}}")
            if not words or not inputs or any('"' in w for w in words):
                continue
            command = f'f"{" ".join(words)}"'
            rest = [segment(lines, a) for a in node.args[1:]]
            keywords = [segment(lines, k) for k in node.keywords if k.arg != "shell"]
            arguments = ", ".join([command, *rest, "shell=True", *keywords])
            new_lines = splice(lines, node, f"{segment(lines, node.func)}({arguments})")
            tag = node.lineno
            line = index_of(new_lines, tag)
            listed = ", ".join(f"`{short(i, 25)}`" for i in inputs[:3])
            yield Mutation(
                "shell-string",
                "command-injection",
                enclosing(tree, tag),
                line,
                tag,
                lines[tag - 1][1].strip(),
                new_lines[line - 1][1].strip(),
                short(
                    f"The command is one shell string built with an f-string from {listed} and "
                    f"run with `shell=True`, so a value like `x; rm -rf ~` or `$(...)` runs "
                    "extra commands (command injection).",
                    380,
                ),
                "Pass the command as a list of arguments without shell=True (or quote every "
                "value with shlex.quote).",
                "high",
                f"Line {tag} passes the command as a list of separate arguments without a "
                "shell, so no value can add commands; the claim is wrong.",
                text_of(new_lines),
            )
        # shlex.quote(x) becomes x, shlex.join(args) becomes " ".join(args)
        if name in ("shlex.quote", "shlex.join") and len(node.args) == 1:
            if node.lineno != node.end_lineno:
                continue
            value = segment(lines, node.args[0])
            text = value if name == "shlex.quote" else f'" ".join({value})'
            new_lines = fix_imports(splice(lines, node, text), (), ("shlex",))
            if not new_lines:
                continue
            tag = node.lineno
            line = index_of(new_lines, tag)
            yield Mutation(
                "drop-quote",
                "command-injection",
                enclosing(tree, tag),
                line,
                tag,
                lines[tag - 1][1].strip(),
                new_lines[line - 1][1].strip(),
                short(
                    f"`{short(value, 40)}` goes into the shell command without "
                    f"`{name}`, so a value like `a.png; rm -rf ~` or `$(...)` runs extra "
                    "commands when the shell reads it (command injection).",
                    380,
                ),
                f"Quote every value with `{name}({short(value, 30)})` or pass an argument list "
                "without a shell.",
                "high",
                f"Line {tag} quotes `{short(value, 40)}` with `{name}`, so the shell sees it as "
                "one plain argument; the claim is wrong.",
                text_of(new_lines),
            )


def eval_mutations(lines: list[Line], tree: ast.Module) -> Iterator[Mutation]:
    for node in ast.walk(tree):
        if not (
            isinstance(node, ast.Call)
            and dotted(node.func) in ("json.loads", "ast.literal_eval")
            and len(node.args) == 1
            and not node.keywords
            and node.lineno == node.end_lineno
        ):
            continue
        value = segment(lines, node.args[0])
        module = dotted(node.func).split(".")[0]
        new_lines = fix_imports(splice(lines, node, f"eval({value})"), (), (module,))
        if not new_lines:
            continue
        tag = node.lineno
        line = index_of(new_lines, tag)
        yield Mutation(
            "eval-parse",
            "code-injection",
            enclosing(tree, tag),
            line,
            tag,
            lines[tag - 1][1].strip(),
            new_lines[line - 1][1].strip(),
            short(
                f"`{short(value, 40)}` holds outside input and is parsed with `eval`, so text "
                "like `__import__('os').system(...)` runs arbitrary code (code injection).",
                380,
            ),
            f"Parse the data with `{dotted(node.func)}({short(value, 30)})` instead of eval.",
            "high",
            f"Line {tag} parses the text with `{dotted(node.func)}`, which only accepts data "
            "and never runs code; the claim is wrong.",
            text_of(new_lines),
        )


REDIRECT_WORDS = ("netloc", "host", "scheme", "url", "redirect", "next", "target", "domain")


def allow_list_mutations(lines: list[Line], tree: ast.Module) -> Iterator[Mutation]:
    for node in ast.walk(tree):
        if not isinstance(node, ast.If) or node.orelse or len(node.body) != 1:
            continue
        if not isinstance(node.body[0], (ast.Return, ast.Raise)):
            continue
        names = [dotted(n) for n in ast.walk(node.test) if isinstance(n, (ast.Name, ast.Attribute))]
        allowed = next((n for n in names if "ALLOWED" in n), None)
        if allowed is None:
            continue
        test = segment(lines, node.test)
        if "\n" in test:
            continue
        place = statement_containing(tree, node)
        if place is None:
            continue
        block, index = place
        if index + 1 >= len(block):
            continue
        new_lines = delete(lines, node)
        try:
            ast.parse(text_of(new_lines))
        except SyntaxError:
            continue
        others = [n for n in names if "ALLOWED" not in n and not n.isupper()]
        checked = others[0] if others else "the value"
        membership = [
            c
            for c in ast.walk(node.test)
            if isinstance(c, ast.Compare)
            and isinstance(c.ops[0], (ast.In, ast.NotIn))
            and "ALLOWED" in dotted(c.comparators[0])
        ]
        if membership:
            checked = segment(lines, membership[0].left)
        function = enclosing(tree, node.lineno)
        tag = block[index + 1].lineno
        line = index_of(new_lines, tag)
        where = f"{test} {function}".lower()
        if "redirect" in where or "next" in where:
            danger = (
                "so a crafted link can send users to any external site or scheme (open redirect)"
            )
        elif any(word in where for word in REDIRECT_WORDS):
            danger = "so URLs on any host or scheme are accepted, including an attacker's server"
        else:
            danger = "so values outside the allow-list are accepted"
        yield Mutation(
            "drop-allow-list",
            "allow-list-bypass",
            function,
            line,
            node.lineno,
            lines[tag - 1][1].strip(),
            new_lines[line - 1][1].strip(),
            short(
                f"`{function}` never checks `{short(checked, 30)}` against "
                f"`{short(allowed, 30)}`, {danger}.",
                380,
            ),
            f"Reject (or replace with the default) any value that is not in `{allowed}` before "
            "using it.",
            "high",
            f"Line {node.lineno} checks `{short(test, 60)}` before the value is used, so only "
            "allowed values get through; the claim is wrong.",
            text_of(new_lines),
        )


def mutations(source: str, rng: random.Random) -> Iterator[Mutation]:
    lines = tagged(source)
    tree = ast.parse(source)
    yield from sql_mutations(lines, tree, rng)
    yield from path_mutations(lines, tree)
    yield from token_mutations(lines, tree)
    yield from compare_mutations(lines, tree)
    yield from permission_mutations(lines, tree)
    yield from escape_mutations(lines, tree)
    yield from command_mutations(lines, tree)
    yield from eval_mutations(lines, tree)
    yield from allow_list_mutations(lines, tree)


# ------------------------------------------------------------- confirming the vulnerable form


def _count(function: ast.FunctionDef | None, test) -> int:
    return sum(1 for n in ast.walk(function) if test(n)) if function is not None else 0


def _is_containment(n: ast.AST) -> bool:
    return isinstance(n, ast.Call) and (
        dotted(n.func).endswith(".is_relative_to") or dotted(n.func) == "os.path.commonpath"
    )


def _is_permission(n: ast.AST, helpers: set[str]) -> bool:
    if isinstance(n, ast.If) and raised_name(n.body) == "PermissionError":
        return True
    return (
        isinstance(n, ast.Expr)
        and isinstance(n.value, ast.Call)
        and dotted(n.value.func).rsplit(".", 1)[-1] in helpers
    )


def _is_allow_list(n: ast.AST) -> bool:
    return isinstance(n, ast.If) and any(
        "ALLOWED" in dotted(x) for x in ast.walk(n.test) if isinstance(x, (ast.Name, ast.Attribute))
    )


def confirmed(m: Mutation, original: str) -> bool:
    """The vulnerable form is in the AST of the changed module where it is reported."""
    try:
        tree = ast.parse(m.source)
    except SyntaxError:
        return False
    before = ast.parse(original)
    if not 1 <= m.line <= len(m.source.splitlines()):
        return False
    calls = [n for n in ast.walk(tree) if isinstance(n, ast.Call) and n.lineno == m.line]
    compares = [n for n in ast.walk(tree) if isinstance(n, ast.Compare) and n.lineno == m.line]
    function, old_function = _function_at(tree, m.line), _function_at(before, m.orig_line)
    op = m.operator
    if op.startswith("sql-"):
        return any(
            isinstance(c.func, ast.Attribute)
            and c.func.attr == "execute"
            and len(c.args) == 1
            and isinstance(c.args[0], (ast.JoinedStr, ast.BinOp, ast.Call))
            for c in calls
        )
    if op == "path-no-check":
        return _count(function, _is_containment) < _count(old_function, _is_containment)
    if op == "path-no-resolve":
        return not any(
            isinstance(c.func, ast.Attribute) and c.func.attr == "resolve" for c in calls
        )
    if op == "random-token":
        names = [dotted(c.func) for c in calls]
        return any(n.startswith("random.") for n in names)
    if op == "compare-eq":
        return any(isinstance(c.ops[0], (ast.Eq, ast.NotEq)) for c in compares) and not any(
            "compare_digest" in dotted(c.func) for c in calls
        )
    if op == "drop-permission":
        helpers = _helpers_raising(before, "PermissionError")
        return _count(function, lambda n: _is_permission(n, helpers)) < _count(
            old_function, lambda n: _is_permission(n, helpers)
        )
    if op == "drop-escape":
        before_calls = [
            n for n in ast.walk(before) if isinstance(n, ast.Call) and n.lineno == m.orig_line
        ]
        return sum(dotted(c.func) == "html.escape" for c in calls) < sum(
            dotted(c.func) == "html.escape" for c in before_calls
        )
    if op == "shell-string":
        return any(
            c.args
            and isinstance(c.args[0], ast.JoinedStr)
            and any(
                k.arg == "shell" and getattr(k.value, "value", None) is True for k in c.keywords
            )
            for c in calls
        )
    if op == "drop-quote":
        return not any(dotted(c.func).startswith("shlex.") for c in calls)
    if op == "eval-parse":
        return any(dotted(c.func) == "eval" for c in calls)
    if op == "drop-allow-list":
        return _count(function, _is_allow_list) < _count(old_function, _is_allow_list)
    return False


def _function_at(tree: ast.Module, line: int) -> ast.FunctionDef | None:
    found = None
    for node in ast.walk(tree):
        if isinstance(node, ast.FunctionDef) and node.lineno <= line <= node.end_lineno:
            if found is None or node.lineno > found.lineno:
                found = node
    return found


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("modules", nargs="*")
    parser.add_argument("--workers", type=int, default=6)
    parser.add_argument(
        "--keep", type=int, default=2, help="kept mutations per module and operator"
    )
    parser.add_argument("--seed", type=int, default=7)
    parser.add_argument("--out", type=Path, default=OUT)
    args = parser.parse_args()
    folders = [Path(m) for m in args.modules] or sorted(p for p in SEED.iterdir() if p.is_dir())
    runner = ProjectTestRunner(wall_s=60, cpu_s=50)
    jobs = []
    for folder in folders:
        source = (folder / "subject.py").read_text(encoding="utf-8")
        rng = random.Random(f"{args.seed}:{folder.name}")
        found = list(mutations(source, rng))
        rng.shuffle(found)
        jobs.extend((folder, m) for m in found)
    print(f"{len(jobs)} mutations to test in {len(folders)} modules", flush=True)
    tests_cache: dict[Path, str] = {}

    def work(job):
        folder, m = job
        tests = tests_cache.setdefault(folder, (folder / "test_subject.py").read_text("utf-8"))
        original = (folder / "subject.py").read_text(encoding="utf-8")
        if not confirmed(m, original):
            return job, {"status": "unconfirmed", "passed": 0, "failed": [], "crash_only": False}
        return job, run_tests(m.source, tests, runner)

    kept: dict[tuple[str, str], int] = {}
    rows = []
    with ThreadPoolExecutor(args.workers) as pool:
        for job, result in pool.map(work, jobs):
            folder, m = job
            killed = result["status"] == "ran" and bool(result["failed"])
            ast_ok = result["status"] != "unconfirmed"
            ok = ast_ok and (killed or (m.operator in UNOBSERVABLE and result["status"] == "ran"))
            key = (folder.name, m.operator)
            use = ok and kept.get(key, 0) < args.keep
            if use:
                kept[key] = kept.get(key, 0) + 1
            rows.append(
                {
                    "module": folder.name,
                    "category": "security",
                    **asdict(m),
                    "killed": killed,
                    "ast_confirmed": ast_ok,
                    "used": use,
                    "tests": result,
                }
            )
    rows.sort(key=lambda r: (r["module"], r["operator"], r["line"]))
    args.out.parent.mkdir(parents=True, exist_ok=True)
    with args.out.open("w", encoding="utf-8", newline="\n") as out:
        for row in rows:
            out.write(json.dumps(row, ensure_ascii=False) + "\n")
    tried, used = {}, {}
    for row in rows:
        tried[row["operator"]] = tried.get(row["operator"], 0) + 1
        used[row["operator"]] = used.get(row["operator"], 0) + row["used"]
    for operator in sorted(tried):
        print(f"{operator:16} tried {tried[operator]:4} kept {used[operator]:4}")
    print(f"done: {sum(used.values())} kept from {len(rows)} mutations -> {args.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
