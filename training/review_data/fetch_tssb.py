"""Collect real single-statement Python bugs, with their whole enclosing function, from TSSB-3M.

    python training/review_data/fetch_tssb.py [--shards 0] [--candidates 6000] [--per-project 3]
        [--workers 8] [--seed 13]

(Plain `python` is enough when pyarrow is installed; otherwise run it through
`python -m uv run --with pyarrow python training/review_data/fetch_tssb.py ...`.)

Source: the Hugging Face dataset zirui3/TSSB-3M-ext (CC-BY-4.0), an extension of TSSB-3M
by Richter & Wehrheim, "TSSB-3M: Mining single statement bugs at massive scale", MSR 2022.
Each row is one single-statement change taken from a bug-fixing commit on GitHub.

Steps:
  1. Download the listed parquet shards (about 236 MB each) to runs/external/tssb/parquet/.
  2. Keep rows with likely_bug, in_function, not comodified, a diff that removes exactly one
     line and adds exactly one line, an sstub_pattern from PATTERNS, a source path that is not
     a test, migration, setup.py, doc or vendored file, and a commit message that does not
     look like a style, typo, format, lint, version, merge or WIP change.
  3. Sample --candidates rows over many projects (at most --per-project per project name, so
     forks share one budget), weighting rare patterns up. Saved to runs/external/tssb/
     candidates.jsonl and reused on the next run.
  4. Fetch each file as it was before the fix (raw.githubusercontent.com at parent_sha), at
     most --workers requests in flight, one retry. Files are cached in runs/external/tssb/
     files/ (a .404 marker for missing files), so a rerun only fetches what is not cached.
  5. Parse the file with ast (Python 3.11), locate the removed line (hunk header line number,
     checked against the line text), take the innermost enclosing function (4 to 80 lines,
     decorators included), substitute the added line to build the fixed function, and check
     that both versions parse.
  6. Write datasets/review_train/v1/external/tssb_bugs.jsonl and SOURCES.md.
"""

from __future__ import annotations

import argparse
import ast
import hashlib
import json
import random
import re
import sys
import textwrap
import time
import urllib.error
import urllib.request
import warnings
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

import pyarrow.parquet as pq

ROOT = Path(__file__).resolve().parents[2]
RAW = ROOT / "runs" / "external" / "tssb"
PARQUET_DIR = RAW / "parquet"
FILES_DIR = RAW / "files"
CANDIDATES = RAW / "candidates.jsonl"
OUT_DIR = ROOT / "datasets" / "review_train" / "v1" / "external"
OUT = OUT_DIR / "tssb_bugs.jsonl"
SOURCES = OUT_DIR / "SOURCES.md"

DATASET = "zirui3/TSSB-3M-ext"
SHARD_URL = (
    "https://huggingface.co/api/datasets/zirui3/TSSB-3M-ext/parquet/default/train/{}.parquet"
)
RAW_URL = "https://raw.githubusercontent.com/{owner}/{repo}/{sha}/{path}"
USER_AGENT = "grad-refactor-ai-tssb-fetch/1.0 (research dataset build)"

PATTERNS = (
    "CHANGE_BINARY_OPERATOR",
    "CHANGE_BINARY_OPERAND",
    "CHANGE_UNARY_OPERATOR",
    "CHANGE_OPERAND",
    "CHANGE_IDENTIFIER_USED",
    "CHANGE_NUMERIC_LITERAL",
    "CHANGE_BOOLEAN_LITERAL",
    "CHANGE_ATTRIBUTE_USED",
    "SWAP_ARGUMENTS",
    "SWAP_BOOLEAN_LITERAL",
    "MORE_SPECIFIC_IF",
    "LESS_SPECIFIC_IF",
    "ADD_FUNCTION_AROUND_EXPRESSION",
    "ADD_METHOD_CALL",
    "CHANGE_CALLER_IN_FUNCTION_CALL",
    "ADD_ELEMENTS_TO_ITERABLE",
    "CHANGE_KEYWORD_ARGUMENT_USED",
    "SAME_FUNCTION_MORE_ARGS",
    "SAME_FUNCTION_LESS_ARGS",
    "SAME_FUNCTION_WRONG_CALLER",
    "SAME_FUNCTION_SWAP_ARGS",
    "CHANGE_CONSTANT_TYPE",
)

COLUMNS = [
    "project",
    "commit_sha",
    "parent_sha",
    "file_path",
    "project_url",
    "likely_bug",
    "comodified",
    "in_function",
    "diff",
    "sstub_pattern",
    "commit_message",
]

# Path parts that mark tests, migrations, docs and vendored code.
SKIP_PATH = re.compile(
    r"test|migration|(^|/)docs?(/|$)|(^|/)documentation/|(^|/)conf\.py$|vendor|third[_-]?party|"
    r"site-packages|(^|/)extern(al)?/|(^|/)lib/python|(^|/)node_modules/",
    re.IGNORECASE,
)
SKIP_MESSAGE = re.compile(
    r"\b(style|styling|typos?|format|formatting|formatted|reformat\w*|lint\w*|pep ?8|flake8|"
    r"pylint|pycodestyle|black|isort|whitespace|cosmetic\w*|version|bump\w*|merge[ds]?|wip)\b",
    re.IGNORECASE,
)
HUNK = re.compile(r"^@@ -(\d+)(?:,\d+)? \+(\d+)(?:,\d+)? @@")
MIN_LINES, MAX_LINES = 4, 80


# ---------------------------------------------------------------------------- download


def download_shard(index: int) -> Path:
    path = PARQUET_DIR / f"train-{index:04d}.parquet"
    if path.exists():
        return path
    PARQUET_DIR.mkdir(parents=True, exist_ok=True)
    part = path.with_suffix(".part")
    print(f"downloading shard {index} ...", flush=True)
    req = urllib.request.Request(SHARD_URL.format(index), headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(req, timeout=120) as resp, part.open("wb") as out:
        while chunk := resp.read(1 << 20):
            out.write(chunk)
    part.replace(path)
    return path


# ---------------------------------------------------------------------------- filtering


def parse_diff(diff: str) -> tuple[int, str, str] | None:
    """Return (old line number of the removed line, removed text, added text) or None."""
    minus: list[tuple[int, str]] = []
    plus: list[str] = []
    old = None
    for line in diff.split("\n"):
        if line.startswith("@@"):
            m = HUNK.match(line)
            if not m:
                return None
            old = int(m.group(1))
            continue
        if line.startswith("---") or line.startswith("+++") or old is None:
            continue
        if line.startswith("-"):
            minus.append((old, line[1:]))
            old += 1
        elif line.startswith("+"):
            plus.append(line[1:])
        elif line.startswith("\\"):
            continue
        else:
            old += 1
    if len(minus) != 1 or len(plus) != 1:
        return None
    lineno, removed = minus[0]
    if removed.strip() == plus[0].strip() or not removed.strip() or not plus[0].strip():
        return None
    return lineno, removed, plus[0]


def owner_repo(url: str) -> tuple[str, str] | None:
    m = re.match(r"https?://github\.com/([^/]+)/([^/]+?)(?:\.git)?/?$", url or "")
    return (m.group(1), m.group(2)) if m else None


def keep_row(row: dict) -> bool:
    if not (row["likely_bug"] and row["in_function"]) or row["comodified"]:
        return False
    if row["sstub_pattern"] not in PATTERNS:
        return False
    path = row["file_path"] or ""
    if not path.endswith(".py") or SKIP_PATH.search(path) or path.rsplit("/", 1)[-1] == "setup.py":
        return False
    first = (row["commit_message"] or "").strip().split("\n", 1)[0]
    if SKIP_MESSAGE.search(first):
        return False
    if owner_repo(row["project_url"]) is None:
        return False
    return parse_diff(row["diff"] or "") is not None


def build_candidates(
    shards: list[int], target: int, per_project: int, seed: int
) -> tuple[list[dict], int]:
    rows: list[dict] = []
    seen_rows: set[tuple] = set()
    for index in shards:
        table = pq.read_table(download_shard(index), columns=COLUMNS)
        for row in table.to_pylist():
            if not keep_row(row):
                continue
            key = (row["project_url"], row["commit_sha"], row["file_path"], row["diff"])
            if key in seen_rows:
                continue
            seen_rows.add(key)
            rows.append(row)
        print(f"shard {index}: {len(rows)} filtered rows so far", flush=True)
    counts = Counter(r["sstub_pattern"] for r in rows)
    rng = random.Random(seed)
    # Weighted sampling without replacement (Efraimidis-Spirakis): weight 1/sqrt(pattern count)
    # so rare patterns (operators, swaps) are not drowned by the common ones.
    keyed = sorted(
        rows,
        key=lambda r: rng.random() ** (counts[r["sstub_pattern"]] ** 0.5),
        reverse=True,
    )
    per: dict[str, int] = defaultdict(int)
    picked: list[dict] = []
    for row in keyed:
        project = (row["project"] or owner_repo(row["project_url"])[1]).lower()
        if per[project] >= per_project:
            continue
        per[project] += 1
        picked.append(row)
        if len(picked) >= target:
            break
    print(
        f"filtered rows {len(rows)} from {len({r['project'] for r in rows})} projects; "
        f"sampled {len(picked)} candidates",
        flush=True,
    )
    return picked, len(rows)


# ---------------------------------------------------------------------------- fetching


def raw_url(row: dict) -> str:
    owner, repo = owner_repo(row["project_url"])
    path = urllib.request.quote(row["file_path"], safe="/")
    return RAW_URL.format(owner=owner, repo=repo, sha=row["parent_sha"], path=path)


def cache_path(url: str) -> Path:
    digest = hashlib.sha1(url.encode("utf-8")).hexdigest()
    return FILES_DIR / digest[:2] / f"{digest}.py"


def fetch(url: str) -> str:
    """Return 'cached', 'ok', 'missing' or 'error'; the file body lands in the cache."""
    path = cache_path(url)
    missing = path.with_suffix(".404")
    if path.exists():
        return "cached"
    if missing.exists():
        return "missing"
    path.parent.mkdir(parents=True, exist_ok=True)
    for attempt in range(2):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
            with urllib.request.urlopen(req, timeout=30) as resp:
                body = resp.read()
            tmp = path.with_suffix(".tmp")
            tmp.write_bytes(body)
            tmp.replace(path)
            return "ok"
        except urllib.error.HTTPError as exc:
            if exc.code in (404, 410, 451):
                missing.write_text(str(exc.code))
                return "missing"
            if exc.code == 429 and attempt == 0:
                time.sleep(30)
        except (urllib.error.URLError, TimeoutError, OSError):
            pass
        if attempt == 0:
            time.sleep(2)
    return "error"


def fetch_all(candidates: list[dict], workers: int) -> Counter:
    status: Counter = Counter()
    urls = sorted({raw_url(r) for r in candidates})
    with ThreadPoolExecutor(max_workers=workers) as pool:
        futures = [pool.submit(fetch, u) for u in urls]
        for i, fut in enumerate(as_completed(futures), 1):
            status[fut.result()] += 1
            if i % 250 == 0 or i == len(urls):
                print(f"fetch {i}/{len(urls)} {dict(status)}", flush=True)
    return status


# ---------------------------------------------------------------------------- extraction


def parses(source: str) -> bool:
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        try:
            ast.parse(source, feature_version=(3, 11))
            return True
        except (SyntaxError, ValueError, RecursionError, MemoryError):
            return False


def function_parses(lines: list[str]) -> bool:
    """A function cut out of a file parses on its own once its common indentation is removed."""
    return parses(textwrap.dedent("\n".join(lines) + "\n"))


def functions(tree: ast.AST) -> list[tuple[int, int, str]]:
    """(start line incl. decorators, end line, dotted qualname) for every function."""
    found: list[tuple[int, int, str]] = []

    def walk(node: ast.AST, prefix: list[str]) -> None:
        for child in ast.iter_child_nodes(node):
            if isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                name = prefix + [child.name]
                if not isinstance(child, ast.ClassDef):
                    start = min([child.lineno] + [d.lineno for d in child.decorator_list])
                    found.append((start, child.end_lineno, ".".join(name)))
                walk(child, name)
            else:
                walk(child, prefix)

    walk(tree, [])
    return found


def locate(lines: list[str], hint: int, text: str) -> int | None:
    target = text.strip()
    if 1 <= hint <= len(lines) and lines[hint - 1].strip() == target:
        return hint
    for delta in range(1, 61):
        for n in (hint - delta, hint + delta):
            if 1 <= n <= len(lines) and lines[n - 1].strip() == target:
                return n
    return None


def extract(row: dict) -> tuple[dict | None, str]:
    path = cache_path(raw_url(row))
    if not path.exists():
        return None, "not_fetched"
    try:
        source = path.read_bytes().decode("utf-8")
    except UnicodeDecodeError:
        return None, "not_utf8"
    source = source.lstrip("\ufeff")
    if not parses(source):
        return None, "no_parse"
    # Split only on the line breaks the tokenizer knows (str.splitlines also splits on form
    # feeds and other separators, which would shift line numbers against ast and the diff).
    lines = source.replace("\r\n", "\n").replace("\r", "\n").split("\n")
    if lines and lines[-1] == "":
        lines.pop()
    hint, removed, added = parse_diff(row["diff"])
    bug_line = locate(lines, hint, removed)
    if bug_line is None:
        return None, "line_not_found"
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        tree = ast.parse(source)
    enclosing = [f for f in functions(tree) if f[0] <= bug_line <= f[1]]
    if not enclosing:
        return None, "not_in_function"
    start, end, qualname = max(enclosing, key=lambda f: f[0])
    size = end - start + 1
    if not MIN_LINES <= size <= MAX_LINES:
        return None, "function_size"
    func = lines[start - 1 : end]
    buggy = lines[bug_line - 1]
    indent = buggy[: len(buggy) - len(buggy.lstrip())]
    fixed_line = indent + added.strip()
    fixed = list(func)
    fixed[bug_line - start] = fixed_line
    # The fixed line must parse in place (whole fixed file), and the fixed function must parse
    # on its own whenever the buggy one does (a method whose body holds a column-0 string does
    # not stand alone after dedent; for those the whole-file check decides).
    fixed_source = lines[: bug_line - 1] + [fixed_line] + lines[bug_line:]
    if not parses("\n".join(fixed_source) + "\n"):
        return None, "fixed_no_parse"
    if function_parses(func) and not function_parses(fixed):
        return None, "fixed_no_parse"
    message = (row["commit_message"] or "").strip().split("\n", 1)[0][:200]
    ident = hashlib.sha1(
        f"{row['project_url']}|{row['commit_sha']}|{row['file_path']}|{bug_line}".encode()
    ).hexdigest()[:16]
    return {
        "id": f"tssb-{ident}",
        "project": row["project"],
        "project_url": row["project_url"],
        "commit_sha": row["commit_sha"],
        "parent_sha": row["parent_sha"],
        "file_path": row["file_path"],
        "qualname": qualname,
        "function_start": start,
        "function_code": "\n".join(func) + "\n",
        "bug_line": bug_line,
        "buggy_line_text": buggy.strip(),
        "fixed_line_text": added.strip(),
        "sstub_pattern": row["sstub_pattern"],
        "commit_message": message,
        "fixed_function_code": "\n".join(fixed) + "\n",
    }, "kept"


# ---------------------------------------------------------------------------- output


def write_sources(stats: dict, by_pattern: Counter, args: argparse.Namespace) -> None:
    table = "\n".join(f"| {p} | {n} |" for p, n in by_pattern.most_common())
    reasons = "\n".join(f"| {k} | {v} |" for k, v in stats["reasons"].most_common())
    section = f"""## tssb_bugs.jsonl

Source: Hugging Face dataset `{DATASET}` (https://huggingface.co/datasets/{DATASET}),
license CC-BY-4.0. It extends TSSB-3M:

> Cedric Richter and Heike Wehrheim. 2022. TSSB-3M: Mining single statement bugs at massive
> scale. In Proceedings of the 19th International Conference on Mining Software Repositories
> (MSR '22), 418-422. https://doi.org/10.1145/3524842.3528505

The function source in each record is taken from the original GitHub repository at the
parent commit of the fix (`project_url`, `parent_sha`, `file_path`), under that project's
own license. Built by `training/review_data/fetch_tssb.py`.

### Filter rules

1. Parquet shards used: {", ".join(str(s) for s in args.shards)} (of 14).
2. `likely_bug == True`, `in_function == True`, `comodified == False`.
3. The diff removes exactly one line and adds exactly one line, and the two differ beyond
   whitespace.
4. `sstub_pattern` is one of: {", ".join(PATTERNS)}.
   (CHANGE_OPERAND, SWAP_ARGUMENTS, SWAP_BOOLEAN_LITERAL and CHANGE_CALLER_IN_FUNCTION_CALL
   do not occur in this dataset.)
5. `.py` files only; the path must not match `{SKIP_PATH.pattern}` (case-insensitive), so
   tests, migrations, docs, conf.py and vendored code are skipped; `setup.py` is skipped.
6. The commit message first line must not match `{SKIP_MESSAGE.pattern}` (case-insensitive).
7. Sampling: {args.candidates} candidates, at most {args.per_project} per project name (forks of
   one project share the budget), weighted by 1/sqrt(pattern frequency), seed {args.seed}.
8. The pre-fix file is fetched from raw.githubusercontent.com at `parent_sha`; files that
   are gone (404) are skipped. The file must parse with Python 3.11 `ast`.
9. The removed line is located at the hunk header line number (or the nearest line within
   60 lines with the same stripped text). The innermost enclosing function or method,
   decorators included, must be {MIN_LINES} to {MAX_LINES} lines long. The fixed function
   (removed line replaced by the added line, original indentation kept) must parse.

### Counts

| Stage | Count |
|---|---|
| Rows after filters 2-6 | {stats["filtered"]} |
| Candidates sampled | {stats["candidates"]} |
| Distinct files to fetch | {stats["urls"]} |
| Files available (fetched or cached) | {stats["fetched"]} |
| Files missing (404) | {stats["missing"]} |
| Fetch errors | {stats["errors"]} |
| Records kept | {stats["kept"]} |

Kept records by `sstub_pattern`:

| sstub_pattern | Records |
|---|---|
{table}

Why candidates were dropped:

| Reason | Count |
|---|---|
{reasons}

### Record fields

id, project, project_url, commit_sha, parent_sha, file_path, qualname (dotted:
Class.method, function, or outer.inner for nested functions), function_start (first line
of the function in the file, decorators included), function_code (the exact source lines
of the buggy function), bug_line (file line number of the buggy line), buggy_line_text and
fixed_line_text (stripped), sstub_pattern, commit_message (first line, at most 200
characters), fixed_function_code (the function with the fixed line substituted).
"""
    # SOURCES.md may describe other files in this folder too: replace only this section.
    title = "# External training data\n\n"
    text = SOURCES.read_text(encoding="utf-8") if SOURCES.exists() else title
    start = text.find("## tssb_bugs.jsonl")
    if start < 0:
        text = text.rstrip("\n") + "\n\n" + section
    else:
        end = text.find("\n## ", start + 1)
        rest = text[end + 1 :] if end >= 0 else ""
        text = text[:start] + section + ("\n" + rest if rest else "")
    SOURCES.write_text(text, encoding="utf-8", newline="\n")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n", 1)[0])
    parser.add_argument("--shards", type=int, nargs="+", default=[0])
    parser.add_argument("--candidates", type=int, default=6000)
    parser.add_argument("--per-project", type=int, default=3)
    parser.add_argument("--workers", type=int, default=8)
    parser.add_argument("--seed", type=int, default=13)
    parser.add_argument("--resample", action="store_true", help="rebuild candidates.jsonl")
    args = parser.parse_args()
    args.workers = max(1, min(args.workers, 8))

    RAW.mkdir(parents=True, exist_ok=True)
    meta_path = RAW / "candidates.meta.json"
    if CANDIDATES.exists() and meta_path.exists() and not args.resample:
        text = CANDIDATES.read_text(encoding="utf-8")
        candidates = [json.loads(line) for line in text.split("\n") if line.strip()]
        meta = json.loads(meta_path.read_text())
        filtered = meta["filtered"]
        # Report the settings the saved candidates were built with.
        args.shards, args.candidates = meta["shards"], meta["candidates"]
        args.per_project, args.seed = meta["per_project"], meta["seed"]
        print(f"reusing {len(candidates)} candidates from {CANDIDATES}", flush=True)
    else:
        candidates, filtered = build_candidates(
            args.shards, args.candidates, args.per_project, args.seed
        )
        with CANDIDATES.open("w", encoding="utf-8") as fh:
            for row in candidates:
                fh.write(json.dumps(row, ensure_ascii=False) + "\n")
        meta = {
            "filtered": filtered,
            "shards": args.shards,
            "candidates": args.candidates,
            "per_project": args.per_project,
            "seed": args.seed,
        }
        meta_path.write_text(json.dumps(meta))

    fetch_all(candidates, args.workers)
    urls = {raw_url(r) for r in candidates}
    fetched = sum(cache_path(u).exists() for u in urls)
    missing = sum(cache_path(u).with_suffix(".404").exists() for u in urls)

    reasons: Counter = Counter()
    kept: list[dict] = []
    seen: set[str] = set()
    for row in candidates:
        record, why = extract(row)
        if record is not None:
            # Forks repeat the same fix; keep the first copy of each buggy function.
            digest = hashlib.sha1(
                (record["function_code"] + "\0" + record["fixed_line_text"]).encode()
            ).hexdigest()
            if digest in seen or record["id"] in seen:
                record, why = None, "duplicate"
            else:
                seen.update((digest, record["id"]))
        reasons[why] += 1
        if record is not None:
            kept.append(record)

    OUT_DIR.mkdir(parents=True, exist_ok=True)
    with OUT.open("w", encoding="utf-8", newline="\n") as fh:
        for record in kept:
            fh.write(json.dumps(record, ensure_ascii=False) + "\n")
    by_pattern = Counter(r["sstub_pattern"] for r in kept)
    stats = {
        "filtered": filtered,
        "candidates": len(candidates),
        "urls": len(urls),
        "fetched": fetched,
        "missing": missing,
        "errors": len(urls) - fetched - missing,
        "kept": len(kept),
        "reasons": reasons,
    }
    write_sources(stats, by_pattern, args)
    print(json.dumps({k: v for k, v in stats.items() if k != "reasons"}, indent=1))
    print("reasons", dict(reasons))
    print("by pattern", dict(by_pattern.most_common()))
    print(f"wrote {OUT}")


if __name__ == "__main__":
    sys.exit(main())
