"""Paired statistics for the A/B/C/D evaluation (E3, NFR06).

The case-level CSV is the only source: this script never estimates a number
the run did not produce. It reports

- per-group success counts with Wilson 95% intervals, labelled descriptive
  because the 48 test cases are a fixed authored set, not a random sample;
- exact McNemar tests on the paired cases (two-sided binomial on the
  discordant pairs), which is the primary evidence for the adapter claim;
- the measured cost side: mean complexity/MI delta, latency and tokens per
  group, so the accuracy table is never read without its trade-off.

Usage:
    python scripts/evaluation_stats.py
    python scripts/evaluation_stats.py --csv experiments/x_results.csv --json out.json
"""

import argparse
import csv
import json
import math
from pathlib import Path

DEFAULT_CSV = Path("experiments/dataset_test_finetuned_results.csv")
DEFAULT_PAIRS = (("D", "B"), ("D", "A"), ("C", "A"), ("A", "B"))

GROUP_LETTERS = {
    "Group-A-Baseline": "A",
    "Group-B-MultiAgent": "B",
    "Group-C-FineTunedSingle": "C",
    "Group-D-FineTunedMultiAgent": "D",
}


def load_successes(csv_path: Path) -> dict[str, dict[str, bool]]:
    """Return ``{group: {case_id: refactor_success}}`` from the case-level CSV."""
    successes: dict[str, dict[str, bool]] = {}
    with csv_path.open(encoding="utf-8", newline="") as handle:
        for row in csv.DictReader(handle):
            group = GROUP_LETTERS.get(row["group"], row["group"])
            if row["status"] != "executed":
                successes.setdefault(group, {})[row["case_id"]] = False
                continue
            successes.setdefault(group, {})[row["case_id"]] = row["refactor_success"] == "True"
    return successes


def wilson_interval(
    successes: int, total: int, z: float = 1.959963984540054
) -> tuple[float, float]:
    """Wilson score interval for a binomial proportion."""
    if total == 0:
        raise ValueError("Wilson interval needs at least one observation")
    p = successes / total
    denominator = 1 + z * z / total
    centre = (p + z * z / (2 * total)) / denominator
    margin = z * math.sqrt(p * (1 - p) / total + z * z / (4 * total * total)) / denominator
    return round(max(0.0, centre - margin), 4), round(min(1.0, centre + margin), 4)


def exact_mcnemar(discordant_first: int, discordant_second: int) -> float:
    """Two-sided exact McNemar p-value from the two discordant counts."""
    total = discordant_first + discordant_second
    if total == 0:
        return 1.0
    tail = sum(math.comb(total, k) for k in range(min(discordant_first, discordant_second) + 1))
    p = 2 * tail / (2**total)
    return round(min(1.0, p), 6)


def paired_comparison(first: dict[str, bool], second: dict[str, bool]) -> dict[str, int | float]:
    """Return the 2x2 paired table and exact McNemar p for first vs second."""
    shared = sorted(set(first) & set(second))
    if not shared:
        raise ValueError("the two groups share no cases")
    both_success = sum(first[case] and second[case] for case in shared)
    first_only = sum(first[case] and not second[case] for case in shared)
    second_only = sum(not first[case] and second[case] for case in shared)
    both_failure = sum(not first[case] and not second[case] for case in shared)
    return {
        "cases": len(shared),
        "both_success": both_success,
        "first_only": first_only,
        "second_only": second_only,
        "both_failure": both_failure,
        "discordant": first_only + second_only,
        "p_value": exact_mcnemar(first_only, second_only),
    }


def _mean(values: list[float]) -> dict | None:
    if not values:
        return None
    return {"mean": round(sum(values) / len(values), 4), "n": len(values)}


def load_tradeoffs(csv_path: Path) -> dict[str, dict]:
    """Per-group cost metrics, each mean over the executed rows that carry it.

    Rows whose candidate was not analyzable have blank AST metrics on purpose;
    they are counted in ``cases`` but excluded from that metric's mean, and the
    sample size travels with the value so a mean is never read as 48/48.
    """
    samples: dict[str, dict[str, list[float]]] = {}
    executed: dict[str, int] = {}
    with csv_path.open(encoding="utf-8", newline="") as handle:
        for row in csv.DictReader(handle):
            if row["status"] != "executed":
                continue
            group = GROUP_LETTERS.get(row["group"], row["group"])
            executed[group] = executed.get(group, 0) + 1
            bucket = samples.setdefault(
                group,
                {
                    "complexity_delta": [],
                    "mi_delta": [],
                    "duration_ms": [],
                    "total_tokens": [],
                },
            )
            for name, keys in (
                ("complexity_delta", ("complexity_before", "complexity_after")),
                ("mi_delta", ("mi_before", "mi_after")),
                ("duration_ms", ("duration_ms",)),
                ("total_tokens", ("total_tokens",)),
            ):
                try:
                    if name.endswith("_delta"):
                        value = float(row[keys[1]]) - float(row[keys[0]])
                    else:
                        value = float(row[keys[0]])
                except (KeyError, TypeError, ValueError):
                    continue
                bucket[name].append(value)

    return {
        group: {
            "cases": executed[group],
            "complexity_delta": _mean(values["complexity_delta"]),
            "mi_delta": _mean(values["mi_delta"]),
            "duration_ms": _mean(values["duration_ms"]),
            "total_tokens": _mean(values["total_tokens"]),
        }
        for group, values in sorted(samples.items())
    }


def build_report(csv_path: Path, pairs=DEFAULT_PAIRS) -> dict:
    successes = load_successes(csv_path)
    if not successes:
        raise ValueError(f"{csv_path} contains no evaluation rows")

    groups: dict[str, dict] = {}
    for group, cases in sorted(successes.items()):
        passed = sum(cases.values())
        total = len(cases)
        low, high = wilson_interval(passed, total)
        groups[group] = {
            "successes": passed,
            "cases": total,
            "rate": round(passed / total, 4) if total else None,
            "wilson_95": [low, high],
        }

    comparisons = {}
    for first, second in pairs:
        if first not in successes or second not in successes:
            comparisons[f"{first}_vs_{second}"] = {"available": False}
            continue
        result = paired_comparison(successes[first], successes[second])
        result["available"] = True
        result["first_group"] = first
        result["second_group"] = second
        comparisons[f"{first}_vs_{second}"] = result

    return {
        "source": str(csv_path).replace("\\", "/"),
        "note": (
            "Rates and Wilson intervals describe this fixed 48-case authored set; "
            "the paired exact McNemar tests are the inferential claim."
        ),
        "groups": groups,
        "pairs": comparisons,
        "tradeoffs": load_tradeoffs(csv_path),
    }


def render_markdown(report: dict) -> str:
    lines = [
        "| Group | Successes | Cases | Rate | Wilson 95% |",
        "|---|---|---|---|---|",
    ]
    for group, values in report["groups"].items():
        low, high = values["wilson_95"]
        lines.append(
            f"| {group} | {values['successes']} | {values['cases']} | "
            f"{values['rate']:.4f} | [{low:.4f}, {high:.4f}] |"
        )
    lines += [
        "",
        "| Pair | Both pass | First only | Second only | Both fail | Discordant | p |",
        "|---|---|---|---|---|---|---|",
    ]
    for name, values in report["pairs"].items():
        if not values.get("available"):
            lines.append(f"| {name} | n/a | n/a | n/a | n/a | n/a | n/a |")
            continue
        lines.append(
            f"| {name} | {values['both_success']} | {values['first_only']} | "
            f"{values['second_only']} | {values['both_failure']} | "
            f"{values['discordant']} | {values['p_value']:.4f} |"
        )
    lines += [
        "",
        "| Group | Cases | Complexity delta | MI delta | Duration ms | Tokens |",
        "|---|---|---|---|---|---|",
    ]

    def cell(metric: dict | None, fmt: str) -> str:
        return "n/a" if metric is None else f"{metric['mean']:{fmt}} (n={metric['n']})"

    for group, values in report["tradeoffs"].items():
        lines.append(
            f"| {group} | {values['cases']} | "
            f"{cell(values['complexity_delta'], '+.2f')} | "
            f"{cell(values['mi_delta'], '+.2f')} | "
            f"{cell(values['duration_ms'], '.0f')} | "
            f"{cell(values['total_tokens'], '.0f')} |"
        )
    lines += [
        "",
        "AST metrics are absent on rows whose candidate was not analyzable; their `n` says how",
        "many executed rows each mean covers. Blanks are not imputed as zero.",
    ]
    return "\n".join(lines)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--csv", type=Path, default=DEFAULT_CSV)
    parser.add_argument(
        "--json",
        type=Path,
        default=None,
        help="Optional path for the JSON report; the Markdown table always prints.",
    )
    args = parser.parse_args()

    report = build_report(args.csv)
    if args.json is not None:
        args.json.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8", newline="\n")
    print(render_markdown(report))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
