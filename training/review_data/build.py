"""Turn planted and real bugs into chat training records for the review agents.

    python -m uv run python training/review_data/build.py [--seed 7]
        [--mutants datasets/review_train/v1/mutants.jsonl]
        [--external datasets/review_train/v1/external/tssb_bugs.jsonl]
        [--out datasets/review_train/v1/records.jsonl]

The prompts are made by the same functions the project review uses
(refactor_ai.project.agents.bug_messages and check_messages), so a record's input is
exactly what the agent sees at review time. Two roles are trained:

- bug_finder: one function, numbered by its file lines. A function with a planted (or
  real) bug is answered with that one finding; an unchanged function is answered with
  {"findings": []}, which teaches the model not to invent bugs.
- finding_checker: a claim and the code around it. The claim on the buggy code is
  answered "real"; the same claim on the correct code is answered "not_a_problem".

Splits are made per seed module (or per external project), so validation never shares
code with training. Crash-only mutations (a TypeError or AttributeError at once) are kept
at a quarter of their number, and no operator may make up more than MAX_SHARE of the
planted bugs.
"""

from __future__ import annotations

import argparse
import ast
import hashlib
import io
import json
import random
import re
import sys
import tokenize
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))

from refactor_ai.project import agents  # noqa: E402

SEED = ROOT / "datasets" / "review_seed" / "v1"
DATA = ROOT / "datasets" / "review_train" / "v1"
VALIDATION_SHARE = 0.1
MAX_SHARE = 0.18
CRASH_KEEP = 0.25
CLEAN_RATIO = 0.6  # clean bug_finder records per buggy one
DESCRIPTION_SHARE = 0.5
WINDOW = 8


def split_of(group: str) -> str:
    digest = int(hashlib.sha256(group.encode("utf-8")).hexdigest(), 16)
    return "validation" if (digest % 1000) / 1000 < VALIDATION_SHARE else "train"


def find_function(source: str, qualname: str) -> tuple[int, int] | None:
    tree = ast.parse(source)
    for node in tree.body:
        if isinstance(node, ast.FunctionDef) and node.name == qualname:
            return _span(node)
        if isinstance(node, ast.ClassDef):
            for child in node.body:
                if isinstance(child, ast.FunctionDef) and f"{node.name}.{child.name}" == qualname:
                    return _span(child)
    return None


def _span(node: ast.FunctionDef) -> tuple[int, int]:
    start = min([node.lineno, *(d.lineno for d in node.decorator_list)])
    return start, node.end_lineno


def messages_dicts(messages) -> list[dict]:
    return [{"role": m.role, "content": m.content} for m in messages]


def finder_record(rid, split, source_kind, group, qualname, code, start, description, findings):
    return {
        "id": rid,
        "split": split,
        "role": "bug_finder",
        "source": source_kind,
        "group": group,
        "messages": messages_dicts(agents.bug_messages(qualname, code, start, [], description)),
        "completion": json.dumps({"findings": findings}, ensure_ascii=False),
    }


def checker_record(rid, split, source_kind, group, problem, lines, line, verdict, reason):
    begin = max(1, line - WINDOW)
    end = min(len(lines), line + WINDOW)
    window = "\n".join(lines[begin - 1 : end])
    return {
        "id": rid,
        "split": split,
        "role": "finding_checker",
        "source": source_kind,
        "group": group,
        "messages": messages_dicts(agents.check_messages(problem[:120], problem, window, begin)),
        "completion": json.dumps({"reason": reason, "verdict": verdict}, ensure_ascii=False),
    }


def short(text: str, limit: int = 90) -> str:
    text = " ".join(text.split())
    return text if len(text) <= limit else text[: limit - 3] + "..."


DELETED = re.compile(r"the statement `(.+?)` is missing")


def planted(rows: list[dict], rng: random.Random) -> list[dict]:
    """The planted bugs to use: crash-only ones thinned, no operator above MAX_SHARE."""
    used = [r for r in rows if r["used"]]
    used = [r for r in used if not r["tests"].get("crash_only") or rng.random() < CRASH_KEEP]
    by_operator = defaultdict(list)
    for row in used:
        by_operator[row["operator"]].append(row)
    cap = max(1, int(MAX_SHARE * len(used)))
    kept = []
    for _, items in sorted(by_operator.items()):
        rng.shuffle(items)
        kept.extend(items[:cap])
    rng.shuffle(kept)
    return kept


def from_mutants(rows: list[dict], rng: random.Random) -> list[dict]:
    records = []
    originals: dict[str, str] = {}
    docstrings: dict[str, str | None] = {}
    for module in {r["module"] for r in rows}:
        source = (SEED / module / "subject.py").read_text(encoding="utf-8")
        originals[module] = source
        docstrings[module] = ast.get_docstring(ast.parse(source))
    bugs = planted(rows, rng)
    buggy_functions = Counter()
    for n, row in enumerate(bugs):
        module, qualname = row["module"], row["function"]
        split = split_of(f"seed:{module}")
        span = find_function(row["source"], qualname)
        if span is None:
            continue
        start, end = span
        lines = row["source"].splitlines()
        code = "\n".join(lines[start - 1 : end])
        description = docstrings[module] if rng.random() < DESCRIPTION_SHARE else None
        finding = {
            "line": row["line"],
            "code": lines[row["line"] - 1].strip(),
            "problem": row["problem"],
            "severity": row["severity"],
        }
        rid = f"seed-{module}-{n:05d}"
        records.append(
            finder_record(
                rid + "-bug",
                split,
                "planted",
                module,
                qualname,
                code,
                start,
                description,
                [finding],
            )
        )
        buggy_functions[(module, qualname)] += 1
        # checker: the claim on the buggy code, and the same claim on the correct code
        new_line = lines[row["line"] - 1].strip()
        records.append(
            checker_record(
                rid + "-real",
                split,
                "planted",
                module,
                row["problem"],
                lines,
                row["line"],
                "real",
                short(f"Line {row['line']} reads `{short(new_line, 60)}`. {row['problem']}", 300),
            )
        )
        original_lines = originals[module].splitlines()
        deleted = DELETED.search(row["problem"])
        if deleted:
            reason = (
                f"The update `{short(deleted.group(1), 60)}` is there right after line "
                f"{row['line']}, so the value is updated as it should be."
            )
        else:
            reason = (
                f"Line {row['line']} reads `{short(row['old'], 60)}`, which does what the "
                "docstring and names say, so the claim is wrong."
            )
        records.append(
            checker_record(
                rid + "-fine",
                split,
                "planted",
                module,
                row["problem"],
                original_lines,
                row["line"],
                "not_a_problem",
                reason,
            )
        )
    # clean functions: the unchanged code of seed functions, answered with no findings
    clean_target = int(CLEAN_RATIO * len(bugs))
    candidates = []
    for module, source in originals.items():
        tree = ast.parse(source)
        for node in tree.body:
            members = [(node.name, node)] if isinstance(node, ast.FunctionDef) else []
            if isinstance(node, ast.ClassDef):
                members = [
                    (f"{node.name}.{c.name}", c)
                    for c in node.body
                    if isinstance(c, ast.FunctionDef)
                ]
            for qualname, function in members:
                start, end = _span(function)
                if end - start + 1 >= 3:
                    candidates.append((module, qualname, start, end))
    rng.shuffle(candidates)
    # functions that also appear with a bug first: the contrast teaches the most
    candidates.sort(key=lambda c: -min(buggy_functions[(c[0], c[1])], 1))
    for n, (module, qualname, start, end) in enumerate(candidates[:clean_target]):
        lines = originals[module].splitlines()
        description = docstrings[module] if rng.random() < DESCRIPTION_SHARE else None
        records.append(
            finder_record(
                f"seed-{module}-clean-{n:05d}",
                split_of(f"seed:{module}"),
                "planted",
                module,
                qualname,
                "\n".join(lines[start - 1 : end]),
                start,
                description,
                [],
            )
        )
    return records


# Only the TSSB patterns whose bug can be seen in the function itself. Patterns that
# depend on an outside API or on intent (a missing argument, a changed default number, a
# wrapping call, a keyword argument, a different attribute of a library object) are left
# out: training on them would teach the model to guess.
PATTERN_TEXT = {
    "CHANGE_BINARY_OPERATOR": "uses the wrong operator",
    "CHANGE_BINARY_OPERAND": "uses the wrong operand",
    "CHANGE_UNARY_OPERATOR": "has the wrong unary operator (a missing or extra `not` or minus)",
    "CHANGE_IDENTIFIER_USED": "uses the wrong name",
    "CHANGE_BOOLEAN_LITERAL": "uses the wrong boolean value",
    "SAME_FUNCTION_SWAP_ARGS": "passes the arguments in the wrong order",
    "MORE_SPECIFIC_IF": "is missing a condition",
    "LESS_SPECIFIC_IF": "has a condition that is too strict",
}


def code_tokens(line: str) -> list[str] | None:
    """The line's tokens without strings and comments; None when it does not tokenize."""
    try:
        tokens = list(tokenize.generate_tokens(io.StringIO(line.strip() + "\n").readline))
    except (tokenize.TokenError, IndentationError, SyntaxError):
        return None
    skip = (
        tokenize.STRING,
        tokenize.COMMENT,
        tokenize.NL,
        tokenize.NEWLINE,
        tokenize.INDENT,
        tokenize.DEDENT,
        tokenize.ENDMARKER,
    )
    return [t.string for t in tokens if t.type not in skip]


def visible_change(row: dict) -> bool:
    """The fix changes code (not only a string, comment or doctest) on that line."""
    buggy, fixed = row["buggy_line_text"].strip(), row["fixed_line_text"].strip()
    if buggy.startswith((">>>", "#", "...")):
        return False
    a, b = code_tokens(buggy), code_tokens(fixed)
    return a is not None and b is not None and a != b


def from_external(path: Path, rng: random.Random) -> list[dict]:
    """Real single-statement bug fixes mined from GitHub (TSSB-3M)."""
    records = []
    rows = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line]
    for n, row in enumerate(rows):
        pattern = PATTERN_TEXT.get(row["sstub_pattern"])
        if pattern is None or not visible_change(row):
            continue
        group = f"tssb:{row['project']}"
        split = split_of(group)
        start, code = row["function_start"], row["function_code"]
        fixed = row["fixed_line_text"]
        problem = short(
            f"`{short(row['buggy_line_text'], 70)}` {pattern}; it should be `{short(fixed, 70)}`.",
            380,
        )
        finding = {
            "line": row["bug_line"],
            "code": row["buggy_line_text"],
            "problem": problem,
            "severity": "high",
        }
        rid = f"tssb-{n:05d}"
        records.append(
            finder_record(
                rid + "-bug", split, "tssb", group, row["qualname"], code, start, None, [finding]
            )
        )
        lines = code.splitlines()
        local = row["bug_line"] - start + 1
        fixed_lines = row["fixed_function_code"].splitlines()
        real = checker_record(
            rid + "-real",
            split,
            "tssb",
            group,
            problem,
            lines,
            local,
            "real",
            short(f"Line {row['bug_line']} {pattern}: it should be `{short(fixed, 70)}`.", 300),
        )
        fine = checker_record(
            rid + "-fine",
            split,
            "tssb",
            group,
            problem,
            fixed_lines,
            local,
            "not_a_problem",
            short(f"The line already reads `{short(fixed, 70)}`, so the claim is wrong.", 300),
        )
        # the checker sees file line numbers: shift the local windows back to the file's
        for record in (real, fine):
            record["messages"] = _renumber(record["messages"], start - 1)
        records.extend([real, fine])
        if rng.random() < 0.5:
            records.append(
                finder_record(
                    rid + "-clean",
                    split,
                    "tssb",
                    group,
                    row["qualname"],
                    row["fixed_function_code"],
                    start,
                    None,
                    [],
                )
            )
    return records


_NUMBERED = re.compile(r"^(\s*)(\d+)( \| )", re.MULTILINE)


def _renumber(messages: list[dict], offset: int) -> list[dict]:
    """Shift the left-hand line numbers of a numbered code block by `offset`."""
    out = []
    for message in messages:
        content = message["content"]
        if message["role"] == "user" and "```python" in content:
            head, _, rest = content.partition("```python\n")
            block, _, tail = rest.partition("\n```")
            numbers = [int(m.group(2)) for m in _NUMBERED.finditer(block)]
            width = len(str(max(numbers) + offset)) if numbers else 1
            block = _NUMBERED.sub(
                lambda m, width=width: f"{int(m.group(2)) + offset:>{width}}{m.group(3)}", block
            )
            content = f"{head}```python\n{block}\n```{tail}"
        out.append({"role": message["role"], "content": content})
    return out


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--seed", type=int, default=7)
    parser.add_argument("--mutants", type=Path, default=DATA / "mutants.jsonl")
    parser.add_argument(
        "--external", type=Path, nargs="*", default=[DATA / "external" / "tssb_bugs.jsonl"]
    )
    parser.add_argument("--out", type=Path, default=DATA / "records.jsonl")
    args = parser.parse_args()
    rng = random.Random(args.seed)
    rows = [json.loads(line) for line in args.mutants.read_text(encoding="utf-8").splitlines()]
    records = from_mutants(rows, rng)
    for path in args.external:
        if path.exists():
            records.extend(from_external(path, rng))
    rng.shuffle(records)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    with args.out.open("w", encoding="utf-8", newline="\n") as handle:
        for record in records:
            handle.write(json.dumps(record, ensure_ascii=False) + "\n")
    counts = Counter((r["split"], r["role"], r["source"]) for r in records)
    for key, value in sorted(counts.items()):
        print(*key, value)
    findings = Counter(
        (r["role"], "bug" if r["completion"] != '{"findings": []}' else "clean")
        for r in records
        if r["role"] == "bug_finder"
    )
    verdicts = Counter(
        json.loads(r["completion"])["verdict"] for r in records if r["role"] == "finding_checker"
    )
    print(dict(findings), dict(verdicts), f"total {len(records)} -> {args.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
