"""Export the authored long-parameter-list smoke tests used at evaluation time (E2, NFR06).

The ``long-parameter-list`` records are the only ones whose intended refactor
changes a public signature: a six-parameter function becomes a dataclass
request object. ``data/curated.jsonl`` cannot carry that smoke test inside the
record without changing the dataset hash recorded by the training manifest, so
the tests live in a separate, deterministic export keyed by record id.

The exporter re-runs the template builders from ``scripts/generate_curated_dataset.py``
and refuses to write unless the regenerated prompt and completion match the
dataset byte for byte. That keeps the smoke tests tied to the exact records
that were trained and evaluated; a drifted dataset fails loudly instead of
silently grading against a different API.

Usage:
    python scripts/export_long_parameter_smoke_tests.py
    python scripts/export_long_parameter_smoke_tests.py --check
"""

import argparse
import hashlib
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT / "scripts"))

from generate_curated_dataset import (  # noqa: E402
    BUILDERS,
    SPLIT_SPECS,
    STYLE_COUNTS,
    TYPES,
)

TARGET_TYPE = "long-parameter-list"
DEFAULT_DATASET = ROOT / "data" / "curated.jsonl"
DEFAULT_OUTPUT = ROOT / "data" / "long_parameter_smoke_tests.json"


def _regenerate() -> dict[str, tuple[str, str, str | None]]:
    """Rebuild every template and index it by the dataset record id."""
    regenerated: dict[str, tuple[str, str, str | None]] = {}
    per_type_variant = {rule: 0 for rule in TYPES}
    for split, findings_count, _clean_count in SPLIT_SPECS:
        for rule in TYPES:
            style_count = STYLE_COUNTS[rule]
            for index in range(1, findings_count + 1):
                per_type_variant[rule] += 1
                variant = per_type_variant[rule]
                style = (variant - 1) % style_count
                slug = f"{rule.replace('-', '_')}_{variant:02d}"
                prompt, completion, _kind, smoke_test = BUILDERS[rule](variant, slug, style)
                record_id = f"{rule}-{split}-{index:02d}"
                regenerated[record_id] = (prompt, completion, smoke_test)
    return regenerated


def build_export(dataset_path: Path) -> dict:
    """Return the export payload, asserting it matches the dataset on disk."""
    dataset_bytes = dataset_path.read_bytes()
    dataset_sha256 = hashlib.sha256(dataset_bytes).hexdigest()
    rows = [json.loads(line) for line in dataset_bytes.decode("utf-8").splitlines() if line.strip()]
    regenerated = _regenerate()

    tests: dict[str, str] = {}
    for row in rows:
        if row.get("refactoring_type") != TARGET_TYPE or not row.get("smell_rule"):
            continue
        record_id = str(row["id"])
        if record_id not in regenerated:
            raise ValueError(f"{record_id}: no regenerated template for this record")
        prompt, completion, smoke_test = regenerated[record_id]
        if prompt != row["prompt"]:
            raise ValueError(f"{record_id}: regenerated prompt differs from the dataset")
        if completion != row["completion"]:
            raise ValueError(f"{record_id}: regenerated completion differs from the dataset")
        if not smoke_test:
            raise ValueError(f"{record_id}: the template declares no smoke test")
        tests[record_id] = smoke_test

    if not tests:
        raise ValueError(f"{dataset_path}: no long-parameter findings records found")

    return {
        "dataset": "data/curated.jsonl",
        "dataset_sha256": dataset_sha256,
        "generator": "scripts/generate_curated_dataset.py",
        "refactoring_type": TARGET_TYPE,
        "note": (
            "Authored request-object smoke tests, exported separately so the "
            "dataset hash recorded by the training manifest stays unchanged."
        ),
        "tests": dict(sorted(tests.items())),
    }


def render(payload: dict) -> str:
    return json.dumps(payload, indent=2, ensure_ascii=False) + "\n"


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--dataset", type=Path, default=DEFAULT_DATASET)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    parser.add_argument(
        "--check",
        action="store_true",
        help="Fail instead of writing when the file on disk is out of date.",
    )
    args = parser.parse_args()

    payload = build_export(args.dataset)
    rendered = render(payload)

    if args.check:
        if not args.output.is_file():
            print(f"Missing {args.output}; run the exporter without --check.")
            return 1
        if args.output.read_text(encoding="utf-8") != rendered:
            print(f"{args.output} is out of date; rerun the exporter.")
            return 1
        print(f"Smoke tests up to date: {len(payload['tests'])} records in {args.output}.")
        return 0

    # Always write with LF so the file is identical on Windows and Linux.
    args.output.write_text(rendered, encoding="utf-8", newline="\n")
    print(f"Wrote {len(payload['tests'])} smoke tests to {args.output}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
