"""Check the security seed modules that the quality_security training data is made from.

    python -m uv run python training/review_data/validate_security_seed.py [module dir ...]

With no arguments every module under datasets/review_seed_security/v1 is checked. A module
passes the checks of validate_seed.py (it parses, has documented public functions, at
least 12 tests that all pass in the project test runner) and also:

- it has 90 to 220 lines and its folder name and domain are not a benchmark project or a
  module of datasets/review_seed/v1;
- it does at least two different security-relevant things correctly (see PATTERNS): SQL
  with parameters, paths resolved and kept inside a base folder, tokens from `secrets`,
  `hmac.compare_digest`, permission or ownership checks that raise PermissionError,
  `html.escape`, commands built with `shlex.quote` or argument lists, `json.loads` or
  `ast.literal_eval` instead of eval, redirects checked against an allow-list;
- it has none of the vulnerable forms (eval/exec, pickle, the random module, shell=True
  without shlex, SQL built with f-strings, format or concatenation) and no
  `except Exception`;
- its tests never start processes.
"""

from __future__ import annotations

import ast
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from validate_seed import SEED, bench_names, check  # noqa: E402

from refactor_ai.project.testrun import ProjectTestRunner  # noqa: E402

SECURITY_SEED = ROOT / "datasets" / "review_seed_security" / "v1"
MIN_LINES, MAX_LINES = 90, 220
MIN_PATTERNS = 2
FORBIDDEN_DOMAINS = {
    "library",
    "parking",
    "recipes",
    "clinic",
    "gradebook",
    "ledger",
    "pipeline",
    "scheduler",
    "textstats",
    "warehouse",
    "webapp",
    "budget",
    "enrollment",
    "fleet",
    "forum",
    "hotel",
    "payroll",
    "ticketing",
    "weatherlog",
    "crm",
    "delivery",
    "gym",
    "helpdesk",
    "orders",
    "pharmacy",
    "rental",
    "voting",
}
SQL_WORDS = ("select ", "insert ", "update ", "delete ", "create ", " where ")
RUNNER_WORDS = ("run", "runner", "popen", "check_output", "check_call", "call", "spawn")
TOKEN_FUNCTIONS = {"token_urlsafe", "token_hex", "token_bytes", "choice", "randbelow"}


def dotted(node: ast.AST) -> str:
    if isinstance(node, ast.Name):
        return node.id
    if isinstance(node, ast.Attribute):
        return f"{dotted(node.value)}.{node.attr}"
    return ""


def _is_sql(text: str) -> bool:
    low = f" {text.lower()} "
    return any(word in low for word in SQL_WORDS)


def _raises(body: list[ast.stmt], name: str | None = None) -> bool:
    if len(body) != 1 or not isinstance(body[0], ast.Raise) or body[0].exc is None:
        return False
    exc = body[0].exc.func if isinstance(body[0].exc, ast.Call) else body[0].exc
    return name is None or dotted(exc) == name


def patterns(tree: ast.Module) -> set[str]:
    """The secure patterns the module uses."""
    found = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Call):
            name = dotted(node.func)
            last = name.rsplit(".", 1)[-1]
            first = node.args[0] if node.args else None
            if (
                last in ("execute", "executemany")
                and len(node.args) >= 2
                and isinstance(first, ast.Constant)
                and isinstance(first.value, str)
                and "?" in first.value
            ):
                found.add("sql-params")
            if last == "is_relative_to" or name == "os.path.commonpath":
                found.add("path-containment")
            if name.startswith("secrets.") and last in TOKEN_FUNCTIONS:
                found.add("secure-token")
            if name in ("hmac.compare_digest", "secrets.compare_digest"):
                found.add("compare-digest")
            if name == "html.escape":
                found.add("html-escape")
            if name in ("shlex.quote", "shlex.join"):
                found.add("command-args")
            if isinstance(first, ast.List) and any(w == last.lower() for w in RUNNER_WORDS):
                found.add("command-args")
            if name in ("json.loads", "json.load", "ast.literal_eval"):
                found.add("safe-parse")
        if isinstance(node, ast.If):
            if _raises(node.body, "PermissionError"):
                found.add("permission-check")
            names = {dotted(n) for n in ast.walk(node.test) if isinstance(n, ast.Name)}
            if any("ALLOWED" in n for n in names) and len(node.body) == 1:
                if isinstance(node.body[0], (ast.Return, ast.Raise)):
                    found.add("allow-list")
    return found


def unsafe(tree: ast.Module) -> list[str]:
    """Vulnerable forms that a correct seed must not contain."""
    problems = []
    quoted = any(
        isinstance(n, ast.Call) and dotted(n.func).startswith("shlex.") for n in ast.walk(tree)
    )
    for node in ast.walk(tree):
        if isinstance(node, (ast.Import, ast.ImportFrom)):
            names = [a.name for a in node.names]
            module = getattr(node, "module", None) or ""
            if {"random", "pickle", "marshal"} & {*names, module}:
                problems.append(f"imports {names or module}")
        if isinstance(node, ast.Call):
            name = dotted(node.func)
            if name in ("eval", "exec", "os.system", "os.popen"):
                problems.append(f"calls {name}")
            shell = any(
                k.arg == "shell" and isinstance(k.value, ast.Constant) and k.value.value
                for k in node.keywords
            )
            if shell and not quoted:
                problems.append(f"shell=True without shlex on line {node.lineno}")
            if name.rsplit(".", 1)[-1] in ("execute", "executemany") and node.args:
                first = node.args[0]
                if isinstance(first, (ast.JoinedStr, ast.BinOp)) or (
                    isinstance(first, ast.Call) and dotted(first.func).endswith("format")
                ):
                    problems.append(f"SQL built from strings on line {node.lineno}")
        if isinstance(node, ast.JoinedStr):
            text = "".join(v.value for v in node.values if isinstance(v, ast.Constant))
            if _is_sql(text) and any(w in text.lower() for w in ("from ", "into ", "set ")):
                problems.append(f"f-string SQL on line {node.lineno}")
        if isinstance(node, ast.ExceptHandler):
            if node.type is None or dotted(node.type) in ("Exception", "BaseException"):
                problems.append(f"broad except on line {node.lineno}")
    return problems


def test_problems(tests: str) -> list[str]:
    tree = ast.parse(tests)
    problems = []
    for node in ast.walk(tree):
        if isinstance(node, (ast.Import, ast.ImportFrom)):
            names = {a.name for a in node.names} | {getattr(node, "module", None) or ""}
            if names & {"subprocess", "os.system"}:
                problems.append("tests import subprocess")
        if isinstance(node, ast.Call) and dotted(node.func) in ("os.system", "os.popen"):
            problems.append("tests start a process")
    return problems


def check_security(folder: Path, runner: ProjectTestRunner, forbidden: set[str]) -> list[str]:
    problems = check(folder, runner, forbidden)
    code_path, meta_path = folder / "subject.py", folder / "meta.json"
    if not code_path.exists() or not meta_path.exists():
        return problems
    code = code_path.read_text(encoding="utf-8")
    try:
        tree = ast.parse(code)
    except SyntaxError:
        return problems
    lines = len(code.splitlines())
    if not MIN_LINES <= lines <= MAX_LINES:
        problems.append(f"{lines} lines (want {MIN_LINES}-{MAX_LINES} for a security seed)")
    meta = json.loads(meta_path.read_text(encoding="utf-8"))
    domain = str(meta.get("domain", "")).lower()
    if domain in forbidden or folder.name in forbidden:
        problems.append(f"domain or folder name {domain or folder.name!r} is not allowed")
    if not isinstance(meta.get("kinds"), list) or not meta["kinds"]:
        problems.append('meta.json has no "kinds" list')
    found = patterns(tree)
    if len(found) < MIN_PATTERNS:
        problems.append(f"secure patterns {sorted(found)} (want at least {MIN_PATTERNS})")
    problems.extend(unsafe(tree))
    test_path = folder / "test_subject.py"
    if test_path.exists():
        problems.extend(test_problems(test_path.read_text(encoding="utf-8")))
    return problems


def main() -> int:
    folders = [Path(a) for a in sys.argv[1:]] or sorted(
        p for p in SECURITY_SEED.iterdir() if p.is_dir()
    )
    runner = ProjectTestRunner()
    forbidden = bench_names() | FORBIDDEN_DOMAINS | {p.name for p in SEED.iterdir() if p.is_dir()}
    bad = 0
    domains: dict[str, str] = {}
    for folder in folders:
        problems = check_security(folder, runner, forbidden)
        meta_path = folder / "meta.json"
        if meta_path.exists():
            domain = json.loads(meta_path.read_text(encoding="utf-8")).get("domain", "")
            if domain in domains:
                problems.append(f"domain {domain!r} is also used by {domains[domain]}")
            domains.setdefault(domain, folder.name)
            tree = ast.parse((folder / "subject.py").read_text(encoding="utf-8"))
            print(f"{folder.name}: {sorted(patterns(tree))}")
        print(f"{folder.name}: {'ok' if not problems else 'PROBLEMS'}")
        for problem in problems:
            print(f"  - {problem}")
        bad += bool(problems)
    print(f"{len(folders) - bad}/{len(folders)} ok")
    return 1 if bad else 0


if __name__ == "__main__":
    raise SystemExit(main())
