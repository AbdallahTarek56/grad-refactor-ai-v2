"""HumanEvalFix as an outside test of the bug finder (never trained on).

    python training/review_data/humanevalfix.py

Downloads the Python part of bigcode/humanevalpack (MIT license; Muennighoff et al.,
"OctoPack: Instruction Tuning Code Large Language Models", 2023): 164 HumanEval functions,
each with a bug written by a person. Each becomes two bug-finder records in split
"external", made with the review's own prompt (refactor_ai.project.agents.bug_messages):

- the buggy function (its prompt with the docstring, then the buggy body). The answer
  counts as right when a reported line is one of `accept_lines`: the lines that differ
  from the correct solution, or, when the bug is missing code, the lines around the gap;
- the correct function, which should get no findings (false-alarm rate).

The function is numbered from the line where its `def` is in the HumanEval prompt.
Output: datasets/review_train/v1/external/humanevalfix.jsonl.
"""

from __future__ import annotations

import difflib
import json
import sys
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))

from refactor_ai.project import agents  # noqa: E402

URL = (
    "https://datasets-server.huggingface.co/rows?dataset=bigcode/humanevalpack"
    "&config=python&split=test&offset={offset}&length=100"
)
OUT = ROOT / "datasets" / "review_train" / "v1" / "external" / "humanevalfix.jsonl"


def rows() -> list[dict]:
    out = []
    for offset in (0, 100):
        with urllib.request.urlopen(URL.format(offset=offset), timeout=60) as response:
            out.extend(item["row"] for item in json.load(response)["rows"])
    if len(out) != 164:
        raise SystemExit(f"expected 164 rows, got {len(out)}")
    return out


def function_source(prompt: str, body: str, entry: str) -> tuple[str, int]:
    """The entry function (from its def line to the end) and the def's line number."""
    lines = (prompt + body).rstrip("\n").splitlines()
    for index, line in enumerate(lines):
        if line.startswith(f"def {entry}("):
            return "\n".join(lines[index:]), index + 1
    raise ValueError(f"no def {entry} in the prompt")


def accept_lines(correct: str, buggy: str, first: int) -> list[int]:
    a, b = correct.splitlines(), buggy.splitlines()
    lines = set()
    for tag, _i1, _i2, j1, j2 in difflib.SequenceMatcher(None, a, b, autojunk=False).get_opcodes():
        if tag == "equal":
            continue
        if j2 > j1:  # lines changed or added in the buggy version
            lines.update(range(j1, j2))
        else:  # lines missing from the buggy version: the lines around the gap
            lines.update({max(0, j1 - 1), min(len(b) - 1, j1)})
    return sorted(first + i for i in lines)


def main() -> int:
    records = []
    for row in rows():
        entry = row["entry_point"]
        buggy, first = function_source(row["prompt"], row["buggy_solution"], entry)
        correct, first_correct = function_source(row["prompt"], row["canonical_solution"], entry)
        if first != first_correct:
            raise SystemExit(f"{row['task_id']}: def lines differ")
        accept = accept_lines(correct, buggy, first)
        if not accept:
            raise SystemExit(f"{row['task_id']}: buggy and correct code are the same")
        task = row["task_id"].replace("/", "-")
        for kind, code, answer in (("bug", buggy, accept), ("clean", correct, [])):
            messages = agents.bug_messages(entry, code, first, [], None)
            records.append(
                {
                    "id": f"humanevalfix-{task}-{kind}",
                    "split": "external",
                    "role": "bug_finder",
                    "source": "humanevalfix",
                    "group": task,
                    "bug_type": row["bug_type"] if kind == "bug" else None,
                    "accept_lines": answer,
                    "messages": [{"role": m.role, "content": m.content} for m in messages],
                    "completion": json.dumps({"findings": [{"line": answer[0]}] if answer else []}),
                }
            )
    OUT.parent.mkdir(parents=True, exist_ok=True)
    with OUT.open("w", encoding="utf-8", newline="\n") as handle:
        for record in records:
            handle.write(json.dumps(record, ensure_ascii=False) + "\n")
    print(f"{len(records)} records -> {OUT}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
