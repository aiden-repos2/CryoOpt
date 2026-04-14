import json
from copy import deepcopy
from datetime import UTC, datetime
from pathlib import Path

import pytest

from cryoopt.application.compare_project import (
    DiffSelectionError,
    compare_project_bytes,
)
from cryoopt.application.diff_context import DiffContext
from cryoopt.application.run_context import RunContext
from cryoopt.contracts.diff import (
    DiffStatus,
    ReportOutcomeReference,
    RunOutcomeReference,
    ScenarioDiff,
)
from cryoopt.contracts.run import RunEnvironment
from cryoopt.contracts.validation import ValidationReport, ValidationStatus

ROOT = Path(__file__).parents[2]
PROJECT = ROOT / "examples/golden/gld_010/project.json"
PAIR = ("total-a-reference", "total-b-payload-plus")


def _environment() -> RunEnvironment:
    return RunEnvironment(
        python_version="3.12.0",
        platform="test",
        dependencies=("pint==0.24", "pydantic==2.10", "scipy==1.15"),
    )


def _diff_context() -> DiffContext:
    return DiffContext(
        diff_id="diff-project-service",
        created_at_utc=datetime(2026, 8, 4, 15, tzinfo=UTC),
        environment=_environment(),
        build_id="test-build",
    )


def _run_contexts() -> dict[str, RunContext]:
    return {
        scenario_id: RunContext(
            run_id=f"run-{scenario_id}",
            created_at_utc=datetime(2026, 8, 4, 14, tzinfo=UTC),
            environment=_environment(),
            build_id="test-build",
        )
        for scenario_id in PAIR
    }


def test_compare_project_builds_one_sealed_document_from_selected_runs() -> None:
    outcome = compare_project_bytes(
        PROJECT.read_bytes(),
        baseline_scenario_id=PAIR[0],
        scenario_ids=tuple(reversed(PAIR)),
        context=_diff_context(),
        run_contexts=_run_contexts(),
    )

    assert isinstance(outcome, ScenarioDiff)
    assert outcome.status is DiffStatus.COMPLETE
    assert tuple(item.scenario_id for item in outcome.scenario_outcomes) == PAIR
    assert outcome.baseline_scenario_id == PAIR[0]
    assert outcome.metrics
    assert outcome.diff_fingerprint != "sha256:" + "0" * 64
    assert outcome.checksum != "sha256:" + "0" * 64


def test_compare_project_defaults_to_all_and_retains_incompatibility() -> None:
    outcome = compare_project_bytes(PROJECT.read_bytes(), baseline_scenario_id=PAIR[0])

    assert isinstance(outcome, ScenarioDiff)
    assert outcome.status is DiffStatus.FAILED
    assert not outcome.metrics
    assert {item.code for item in outcome.diagnostics} == {
        "COMPARISON_INCOMPATIBLE_RUN"
    }


@pytest.mark.parametrize(
    ("selected", "baseline", "code"),
    (
        ((PAIR[0],), PAIR[0], "COMPARISON_REQUIRES_MULTIPLE_SCENARIOS"),
        ((PAIR[0], PAIR[0]), PAIR[0], "COMPARISON_SCENARIO_DUPLICATE"),
        (PAIR, "absent", "COMPARISON_BASELINE_MISSING"),
        ((PAIR[0], "absent"), PAIR[0], "COMPARISON_SCENARIO_UNKNOWN"),
    ),
)
def test_compare_project_rejects_invalid_selection(
    selected: tuple[str, ...], baseline: str, code: str
) -> None:
    with pytest.raises(DiffSelectionError) as raised:
        compare_project_bytes(
            PROJECT.read_bytes(),
            baseline_scenario_id=baseline,
            scenario_ids=selected,
        )

    assert raised.value.code == code


def test_compare_project_returns_root_validation_failure() -> None:
    outcome = compare_project_bytes(b"{}", baseline_scenario_id="baseline")

    assert isinstance(outcome, ValidationReport)
    assert outcome.status is ValidationStatus.INVALID


def test_candidate_resource_failure_preserves_baseline_metrics() -> None:
    document = json.loads(PROJECT.read_bytes())
    document["scenarios"] = [
        deepcopy(document["scenarios"][0]),
        deepcopy(document["scenarios"][1]),
    ]
    document["catalog_manifests"] = [
        {
            "catalog_id": "missing-capacity",
            "catalog_version": "1.0.0",
            "content_hash": "sha256:" + "a" * 64,
            "source_kind": "user_snapshot",
            "resource_path": "missing-catalog.json",
            "expected_evidence_status": "unreviewed",
            "expected_licensing_status": "user_supplied",
        }
    ]
    candidate = document["scenarios"][1]
    candidate["system"]["nodes"][1]["capacity"]["record"] = {
        "source_kind": "catalog",
        "catalog_id": "missing-capacity",
        "record_id": "capacity-a",
        "record_version": "1.0.0",
    }

    outcome = compare_project_bytes(
        json.dumps(document).encode(),
        baseline_scenario_id=PAIR[0],
        scenario_ids=PAIR,
    )

    assert isinstance(outcome, ScenarioDiff)
    assert outcome.status is DiffStatus.INCOMPLETE
    assert isinstance(outcome.scenario_outcomes[0], RunOutcomeReference)
    assert isinstance(outcome.scenario_outcomes[1], ReportOutcomeReference)
    assert outcome.scenario_outcomes[1].status is ValidationStatus.RESOURCE_ERROR
    assert outcome.metrics
    assert all(row.cells[0].source_value is not None for row in outcome.metrics)
    assert all(row.cells[1].source_value is None for row in outcome.metrics)
