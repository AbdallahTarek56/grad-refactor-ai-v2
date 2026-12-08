"""Keep the pre-v2 test suite visible but outside the default v2 gate.

The merge that integrated upstream ``main`` preserved every legacy test file. Those
tests target the old API and dataset that the v2 workspace replaced, so they are
skipped by default; pass ``--run-legacy`` to collect them as well.
"""

from __future__ import annotations

import pytest

LEGACY_TESTS = frozenset(
    {
        "test_agents_coordinator.py",
        "test_agents_parsing.py",
        "test_agents_prompts.py",
        "test_api_app.py",
        "test_api_runs.py",
        "test_contract_examples.py",
        "test_data_committed.py",
        "test_data_curation.py",
        "test_data_executor.py",
        "test_evaluation_freeze.py",
        "test_evaluation_harness.py",
        "test_evaluation_report.py",
        "test_evaluation_targets.py",
        "test_fake_provider.py",
        "test_gguf_provider.py",
        "test_guard_clauses.py",
        "test_local_provider.py",
        "test_local_provider_gpu.py",
        "test_local_provider_training_common.py",
        "test_project_agents.py",
        "test_project_api.py",
        "test_project_benchmark.py",
        "test_project_detectors.py",
        "test_project_review.py",
        "test_project_static.py",
        "test_project_windows.py",
        "test_runner.py",
        "test_runner_child.py",
        "test_runs_components.py",
        "test_runs_config.py",
        "test_runs_records.py",
        "test_runs_service.py",
        "test_runs_store.py",
        "test_task_format.py",
        "test_verification_checks.py",
        "test_verification_registry.py",
    }
)


def pytest_addoption(parser: pytest.Parser) -> None:
    parser.addoption(
        "--run-legacy",
        action="store_true",
        default=False,
        help="also run the pre-v2 tests restored from upstream main",
    )


def pytest_collection_modifyitems(config: pytest.Config, items: list[pytest.Item]) -> None:
    if config.getoption("--run-legacy"):
        return
    skip = pytest.mark.skip(
        reason="pre-v2 test preserved for reference; pass --run-legacy to run it"
    )
    for item in items:
        if item.path.name in LEGACY_TESTS:
            item.add_marker(skip)
