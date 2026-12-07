"""Tests for the paired A/B/C/D statistics (E3, NFR06)."""

import sys
from pathlib import Path

import pytest

SCRIPTS_DIR = Path(__file__).resolve().parents[1] / "scripts"
sys.path.insert(0, str(SCRIPTS_DIR))

import evaluation_stats  # noqa: E402


def test_exact_mcnemar_reproduces_the_measured_d_vs_b():
    # 8 discordant pairs, all in one direction: 2 * (1 / 2**8).
    assert evaluation_stats.exact_mcnemar(8, 0) == pytest.approx(0.0078125, abs=1e-6)
    assert evaluation_stats.exact_mcnemar(0, 0) == 1.0
    assert evaluation_stats.exact_mcnemar(1, 1) == 1.0


def test_wilson_interval_brackets_the_measured_d_rate():
    low, high = evaluation_stats.wilson_interval(44, 48)

    assert low < 44 / 48 < high
    assert (low, high) == pytest.approx((0.8045, 0.9671), abs=1e-4)


def test_build_report_counts_paired_cases_from_the_csv(tmp_path):
    rows = [
        ("c1", "Group-A-Baseline", "True"),
        ("c2", "Group-A-Baseline", "True"),
        ("c3", "Group-A-Baseline", "False"),
        ("c4", "Group-A-Baseline", "False"),
        ("c5", "Group-A-Baseline", "False"),
        ("c1", "Group-B-MultiAgent", "True"),
        ("c2", "Group-B-MultiAgent", "False"),
        ("c3", "Group-B-MultiAgent", "True"),
        ("c4", "Group-B-MultiAgent", "False"),
        ("c5", "Group-B-MultiAgent", "False"),
        ("c1", "Group-C-FineTunedSingle", "False"),
        ("c2", "Group-C-FineTunedSingle", "False"),
        ("c3", "Group-C-FineTunedSingle", "False"),
        ("c4", "Group-C-FineTunedSingle", "True"),
        ("c5", "Group-C-FineTunedSingle", "False"),
        ("c1", "Group-D-FineTunedMultiAgent", "True"),
        ("c2", "Group-D-FineTunedMultiAgent", "True"),
        ("c3", "Group-D-FineTunedMultiAgent", "True"),
        ("c4", "Group-D-FineTunedMultiAgent", "False"),
        ("c5", "Group-D-FineTunedMultiAgent", "True"),
    ]
    path = tmp_path / "results.csv"
    lines = ["case_id,group,status,refactor_success"]
    lines += [f"{case},{group},executed,{value}" for case, group, value in rows]
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")

    report = evaluation_stats.build_report(path)

    assert report["groups"]["A"]["successes"] == 2
    assert report["groups"]["D"]["successes"] == 4
    d_vs_b = report["pairs"]["D_vs_B"]
    assert (d_vs_b["first_only"], d_vs_b["second_only"]) == (2, 0)
    assert d_vs_b["p_value"] == 0.5
    d_vs_a = report["pairs"]["D_vs_A"]
    assert (d_vs_a["first_only"], d_vs_a["second_only"]) == (2, 0)
    assert d_vs_a["p_value"] == 0.5

    markdown = evaluation_stats.render_markdown(report)
    assert "| D_vs_B | 2 | 2 | 0 | 1 | 2 | 0.5000 |" in markdown


def test_tradeoff_means_carry_their_sample_size(tmp_path):
    header = (
        "case_id,group,status,refactor_success,complexity_before,complexity_after,"
        "mi_before,mi_after,duration_ms,total_tokens"
    )
    rows = [
        "c1,Group-D-FineTunedMultiAgent,executed,True,2,3,40,38,1000,500",
        "c2,Group-D-FineTunedMultiAgent,executed,True,,,40,41,3000,700",
        "c3,Group-D-FineTunedMultiAgent,provider_unavailable,False,,,,100,10",
    ]
    path = tmp_path / "results.csv"
    path.write_text("\n".join([header, *rows]) + "\n", encoding="utf-8")

    tradeoffs = evaluation_stats.load_tradeoffs(path)["D"]

    assert tradeoffs["cases"] == 2
    assert tradeoffs["complexity_delta"] == {"mean": 1.0, "n": 1}
    assert tradeoffs["mi_delta"] == {"mean": -0.5, "n": 2}
    assert tradeoffs["duration_ms"] == {"mean": 2000.0, "n": 2}
    assert tradeoffs["total_tokens"] == {"mean": 600.0, "n": 2}

    markdown = evaluation_stats.render_markdown(evaluation_stats.build_report(path))
    assert "| D | 2 | +1.00 (n=1) | -0.50 (n=2) | 2000 (n=2) | 600 (n=2) |" in markdown


def test_missing_group_is_reported_not_invented(tmp_path):
    path = tmp_path / "results.csv"
    path.write_text(
        "case_id,group,status,refactor_success\nc1,Group-A-Baseline,executed,True\n",
        encoding="utf-8",
    )

    report = evaluation_stats.build_report(path)

    assert report["pairs"]["D_vs_B"] == {"available": False}
