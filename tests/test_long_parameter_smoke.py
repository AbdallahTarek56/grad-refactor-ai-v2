"""E2: accept the long-parameter-list parameter-object refactor (NFR06).

The adapter's trained completion for ``long-parameter-list`` replaces a long
parameter list with a dataclass request object. That is the intended refactor,
but three layers used to reject it: candidate selection, the review signature
guard, and the missing authored smoke test. These tests pin the narrow
exception and prove the guard still rejects signature changes everywhere else.
"""

import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import export_long_parameter_smoke_tests as exporter  # noqa: E402

from agents.review_agent import ReviewAgent  # noqa: E402
from core.candidate_selection import score_candidate  # noqa: E402
from evaluation.harness import BenchmarkCase, EvaluationHarness, load_dataset_cases  # noqa: E402

DATASET = ROOT / "data" / "curated.jsonl"
SMOKE_TESTS = ROOT / "data" / "long_parameter_smoke_tests.json"
LONG_PARAMETER_TEST_IDS = (
    "long-parameter-list-test-01",
    "long-parameter-list-test-02",
    "long-parameter-list-test-03",
    "long-parameter-list-test-04",
)


def _dataset_rows() -> dict[str, dict]:
    rows: dict[str, dict] = {}
    for line in DATASET.read_text(encoding="utf-8").splitlines():
        if line.strip():
            row = json.loads(line)
            rows[str(row["id"])] = row
    return rows


def test_committed_smoke_tests_match_the_dataset_exactly():
    payload = exporter.build_export(DATASET)

    assert exporter.render(payload) == SMOKE_TESTS.read_text(encoding="utf-8")
    assert (
        payload["dataset_sha256"]
        == "e5b782bf584b331cfe11daeca2356041fcd79de3db61f5f4205ba50c73805756"
    )
    assert len(payload["tests"]) == 28


def test_only_long_parameter_findings_cases_get_a_smoke_test():
    cases = load_dataset_cases(DATASET, "test")
    long_parameter = [case for case in cases if case.refactoring_type == "long-parameter-list"]
    findings = [case for case in long_parameter if case.expected_rule]
    controls = [case for case in long_parameter if not case.expected_rule]

    assert [case.case_id for case in findings] == list(LONG_PARAMETER_TEST_IDS)
    assert all(case.test_code for case in findings)
    assert len(controls) == 2
    assert all(case.test_code is None for case in controls)


def test_missing_smoke_test_fails_closed(tmp_path):
    dataset = tmp_path / "curated.jsonl"
    dataset.write_text(
        json.dumps(
            {
                "id": "long-parameter-list-test-01",
                "source_group": "authored",
                "split": "test",
                "prompt": "def f(a, b):\n    return a\n",
                "completion": "def f(a, b):\n    return a\n",
                "refactoring_type": "long-parameter-list",
                "smell_rule": "long-parameter-list",
            }
        )
        + "\n",
        encoding="utf-8",
    )

    with pytest.raises(ValueError, match="no authored smoke test"):
        load_dataset_cases(dataset, "test")


def test_authored_completions_pass_the_smoke_test_when_relaxed():
    rows = _dataset_rows()
    cases = {case.case_id: case for case in load_dataset_cases(DATASET, "test")}
    reviewer = ReviewAgent()

    for case_id in LONG_PARAMETER_TEST_IDS:
        case = cases[case_id]
        completion = rows[case_id]["completion"]

        strict, _, _ = reviewer.review(case.original_code, completion, case.test_code)
        assert strict.review_verdict == "rejected"
        assert strict.details["signature_violations"]

        relaxed, _, _ = reviewer.review(
            case.original_code,
            completion,
            case.test_code,
            allow_signature_changes=True,
        )
        assert relaxed.tests_available is True
        assert relaxed.tests_passed is True
        assert relaxed.preserved_symbols is True
        assert case.expected_rule in relaxed.details["resolved_findings"]
        assert relaxed.details["signature_changes_allowed"] is True


def test_dropping_a_parameter_without_the_request_object_fails_the_smoke_test():
    rows = _dataset_rows()
    cases = {case.case_id: case for case in load_dataset_cases(DATASET, "test")}
    case = cases["long-parameter-list-test-02"]
    broken = (
        rows[case.case_id]["prompt"]
        .replace(", active):", "):")
        .replace("        'active': active,\n", "")
    )
    assert broken != rows[case.case_id]["prompt"]

    reviewer = ReviewAgent()
    verification, _, _ = reviewer.review(
        case.original_code,
        broken,
        case.test_code,
        allow_signature_changes=True,
    )

    assert verification.preserved_symbols is True
    assert verification.tests_available is True
    assert verification.tests_passed is False
    assert verification.review_verdict == "rejected"


def test_signature_changes_stay_rejected_for_other_targets():
    original = "def process(items):\n    return items\n"
    changed = "def process(items, extra=None):\n    return items\n"

    strict = score_candidate(original, changed, [])
    assert strict["signature_violations"]
    assert strict["score"] < -9_000

    relaxed = score_candidate(original, changed, [], allow_signature_changes=True)
    assert relaxed["signature_violations"] == strict["signature_violations"]
    assert relaxed["signature_changes_allowed"] is True
    assert relaxed["score"] > 0

    rejected, _, _ = ReviewAgent().review(original, changed)
    assert rejected.review_verdict == "rejected"
    assert rejected.details["signature_changes_allowed"] is False


@pytest.mark.anyio
async def test_group_d_credits_the_authored_long_parameter_refactor(monkeypatch):
    rows = _dataset_rows()
    cases = {case.case_id: case for case in load_dataset_cases(DATASET, "test")}
    case = cases["long-parameter-list-test-01"]

    class AuthoredAdapter:
        async def generate_refactoring(self, code, findings, options=None):
            return rows[case.case_id]["completion"], {"provider": "authored"}

    harness = EvaluationHarness(cases=[case])
    monkeypatch.setattr(harness, "_adapter_provider", lambda: AuthoredAdapter())

    record = await harness.run_group_d_finetuned_multiagent(case)

    assert record["refactor_success"] is True
    assert record["smell_rule_resolved"] is True
    assert record["tests_available"] is True
    assert record["tests_passed"] is True
    assert record["execution_pass_at_1"] is True
    assert record["review_verdict"] != "rejected"


@pytest.mark.anyio
async def test_harness_only_relaxes_signatures_for_long_parameter_cases(monkeypatch):
    rows = _dataset_rows()
    long_case = BenchmarkCase(
        case_id="long-parameter-list-test-01",
        source_group="authored",
        original_code=rows["long-parameter-list-test-01"]["prompt"],
        test_code=None,
        refactoring_type="long-parameter-list",
        expected_rule="long-parameter-list",
    )
    other_case = BenchmarkCase(
        case_id="long-function-test-01",
        source_group="authored",
        original_code="def f(a):\n    return a\n",
        refactoring_type="long-function",
        expected_rule="long-function",
    )
    captured: dict[str, dict] = {}

    class RecordingAdapter:
        async def generate_refactoring(self, code, findings, options=None):
            captured[code] = options or {}
            return code, {"provider": "recording"}

    harness = EvaluationHarness(cases=[long_case, other_case])
    monkeypatch.setattr(harness, "_adapter_provider", lambda: RecordingAdapter())

    await harness.run_group_c_finetuned_single(long_case)
    await harness.run_group_c_finetuned_single(other_case)

    assert captured[long_case.original_code] == {"allow_signature_changes": True}
    assert captured[other_case.original_code] == {}
