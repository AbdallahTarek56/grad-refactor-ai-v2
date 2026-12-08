"""Check the seed modules that the review training data is made from.

    python -m uv run python training/review_data/validate_seed.py [module dir ...]

With no arguments every module under datasets/review_seed/v1 is checked. A module is a
folder with subject.py (the code), test_subject.py (pytest, imports from `subject`) and
meta.json ({"domain": ...}). It passes when the code parses, has 70 to 260 lines, at
least 5 public functions or methods with docstrings, its tests all pass (at least 12)
in the project test runner, and its folder name is not one of the benchmark projects.
"""

from __future__ import annotations

import ast
import json
import shutil
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))

from refactor_ai.project.testrun import ProjectTestRunner  # noqa: E402

SEED = ROOT / "datasets" / "review_seed" / "v1"
BENCH = ROOT / "datasets" / "project_bench" / "v1"
MIN_LINES, MAX_LINES = 70, 260
MIN_DOCUMENTED, MIN_TESTS = 5, 12


def bench_names() -> set[str]:
    return {p.name for split in BENCH.iterdir() if split.is_dir() for p in split.iterdir()}


def documented_functions(tree: ast.Module) -> list[str]:
    names = []
    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            if not node.name.startswith("_") and ast.get_docstring(node):
                names.append(node.name)
    return names


def check(folder: Path, runner: ProjectTestRunner, forbidden: set[str]) -> list[str]:
    problems = []
    code_path, test_path, meta_path = (
        folder / "subject.py",
        folder / "test_subject.py",
        folder / "meta.json",
    )
    for path in (code_path, test_path, meta_path):
        if not path.exists():
            return [f"missing {path.name}"]
    if folder.name in forbidden:
        problems.append("folder name is a benchmark project")
    code = code_path.read_text(encoding="utf-8")
    try:
        tree = ast.parse(code)
    except SyntaxError as error:
        return [f"subject.py does not parse: {error}"]
    lines = len(code.splitlines())
    if not MIN_LINES <= lines <= MAX_LINES:
        problems.append(f"{lines} lines (want {MIN_LINES}-{MAX_LINES})")
    if any(isinstance(n, ast.AsyncFunctionDef) for n in ast.walk(tree)):
        problems.append("async code is not allowed")
    documented = documented_functions(tree)
    if len(documented) < MIN_DOCUMENTED:
        problems.append(f"{len(documented)} documented public functions (want {MIN_DOCUMENTED})")
    meta = json.loads(meta_path.read_text(encoding="utf-8"))
    if not meta.get("domain"):
        problems.append("meta.json has no domain")
    with tempfile.TemporaryDirectory() as temp:
        copy = Path(temp) / "p"
        copy.mkdir()
        shutil.copy(code_path, copy / "subject.py")
        shutil.copy(test_path, copy / "test_subject.py")
        report = runner.run(copy)
    if report.status != "ran" or report.failed or report.errors:
        first = sorted(report.messages.values())[:1]
        problems.append(
            f"tests: {report.status}, {len(report.passed)} passed, "
            f"{len(report.failed | report.errors)} failed {first}"
        )
    elif len(report.passed) < MIN_TESTS:
        problems.append(f"only {len(report.passed)} tests (want {MIN_TESTS})")
    return problems


def main() -> int:
    folders = [Path(a) for a in sys.argv[1:]] or sorted(p for p in SEED.iterdir() if p.is_dir())
    runner = ProjectTestRunner()
    forbidden = bench_names()
    bad = 0
    for folder in folders:
        problems = check(folder, runner, forbidden)
        print(f"{folder.name}: {'ok' if not problems else 'PROBLEMS'}")
        for problem in problems:
            print(f"  - {problem}")
        bad += bool(problems)
    print(f"{len(folders) - bad}/{len(folders)} ok")
    return 1 if bad else 0


if __name__ == "__main__":
    raise SystemExit(main())
