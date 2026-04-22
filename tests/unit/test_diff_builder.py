import json
from copy import deepcopy
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from typing import Any, cast

import pytest
from tests.unit._typed_fixture import variant_document

from cryoopt.analysis import (
    ComparableScenario,
    ScenarioDeltas,
    comparable_from_analysis_run,
    compare_named_scenarios,
)
from cryoopt.application.analyze_project import analyze_prepared_project
from cryoopt.application.diff_basis_snapshot import diff_basis_snapshot
from cryoopt.application.diff_builder import build_scenario_diff
from cryoopt.application.diff_context import (
    DiffContext,
    default_diff_context,
)
from cryoopt.application.project_preparation import (
    PreparedProject,
    prepare_project_bytes,
)
from cryoopt.application.run_context import RunContext
from cryoopt.contracts.diff import (
    CableMetricId,
    MetricScope,
    RunOutcomeReference,
)
from cryoopt.contracts.run import AnalysisRun, RunEnvironment

_EMPTY_HASH = "sha256:" + "0" * 64


def _environment(*, alternate: bool = False) -> RunEnvironment:
    return RunEnvironment(
        python_version="3.12.0",
        platform="alternate" if alternate else "reference",
        dependencies=("pint==0.24", "pydantic==2.10", "scipy==1.15"),
        locale="en_US",
    )


def _diff_context(*, alternate: bool = False) -> DiffContext:
    return DiffContext(
        diff_id="diff-b" if alternate else "diff-a",
        created_at_utc=datetime(2026, 8, 4, 12, tzinfo=UTC)
        + (timedelta(seconds=1) if alternate else timedelta()),
        environment=_environment(alternate=alternate),
        build_id="run-build",
    )


def _prepared_runs(
    reference_bytes: bytes,
) -> tuple[PreparedProject, tuple[AnalysisRun, ...], ScenarioDeltas]:
    document = variant_document(reference_bytes)
    scenarios = cast(list[dict[str, Any]], document["scenarios"])
    candidate = deepcopy(scenarios[0])
    candidate["scenario_id"] = "candidate"
    candidate["name"] = "Candidate"
    cable = cast(dict[str, Any], candidate["system"])["cable_assemblies"][0]
    cast(dict[str, Any], cable)["count"] = 3
    scenarios.append(candidate)
    outcome = prepare_project_bytes(json.dumps(document).encode())
    assert isinstance(outcome, PreparedProject)
    created = datetime(2026, 8, 4, 11, tzinfo=UTC)
    runs = tuple(
        analyze_prepared_project(
            outcome,
            scenario_id=scenario_id,
            context=RunContext(
                run_id=f"run-{scenario_id}",
                created_at_utc=created,
                environment=_environment(),
                build_id="run-build",
            ),
        )
        for scenario_id in ("baseline", "candidate")
    )
    diff = compare_named_scenarios(
        tuple(comparable_from_analysis_run(run) for run in runs),
        baseline_scenario_id="baseline",
    )
    return outcome, runs, diff


def test_builder_converts_canonical_rows_and_seals_deterministically(
    reference_bytes: bytes,
) -> None:
    prepared, runs, diff = _prepared_runs(reference_bytes)
    context = _diff_context()

    first = build_scenario_diff(prepared, tuple(reversed(runs)), diff, context)
    second = build_scenario_diff(prepared, runs, diff, context)

    assert first == second
    assert first.diff_id == "diff-a"
    assert first.engine.build_id == "run-build"
    assert first.project_id == prepared.source_project.project_id
    assert first.source_checksum == prepared.source_checksum
    assert first.project_fingerprint == prepared.project_fingerprint
    assert tuple(item.scenario_id for item in first.scenario_outcomes) == (
        "baseline",
        "candidate",
    )
    run_outcomes = tuple(
        item
        for item in first.scenario_outcomes
        if isinstance(item, RunOutcomeReference)
    )
    assert len(run_outcomes) == 2
    assert tuple(item.basis for item in run_outcomes) == tuple(
        diff_basis_snapshot(comparable_from_analysis_run(run).basis) for run in runs
    )
    assert all(item.stage_ids == ("stage-4k",) for item in run_outcomes)
    assert all(
        tuple(cable.cable_id for cable in item.cable_statuses) == ("cable-1",)
        for item in run_outcomes
    )
    scopes = tuple(row.scope for row in first.metrics)
    assert scopes[:7] == (MetricScope.STAGE,) * 7
    assert scopes[7:] == (MetricScope.CABLE,) * 6
    cable_ids = tuple(
        row.metric_id for row in first.metrics if row.scope is MetricScope.CABLE
    )
    assert cable_ids == tuple(sorted(CableMetricId, key=lambda item: item.value))
    assert first.diff_fingerprint != _EMPTY_HASH
    assert first.checksum != _EMPTY_HASH


def test_volatile_context_changes_only_document_identity(
    reference_bytes: bytes,
) -> None:
    prepared, runs, diff = _prepared_runs(reference_bytes)

    first = build_scenario_diff(prepared, runs, diff, _diff_context())
    second = build_scenario_diff(prepared, runs, diff, _diff_context(alternate=True))

    assert first.diff_fingerprint == second.diff_fingerprint
    assert first.checksum != second.checksum


def test_builder_rejects_empty_duplicate_and_mismatched_runs(
    reference_bytes: bytes,
) -> None:
    prepared, runs, diff = _prepared_runs(reference_bytes)
    context = _diff_context()

    with pytest.raises(ValueError, match="requires analysis runs"):
        build_scenario_diff(prepared, (), diff, context)
    with pytest.raises(ValueError, match="unique by scenario"):
        build_scenario_diff(prepared, (runs[0], runs[0]), diff, context)
    with pytest.raises(ValueError, match="exactly match"):
        build_scenario_diff(prepared, runs[:1], diff, context)


def test_builder_rejects_tampered_run_and_kernel_outcome(
    reference_bytes: bytes,
) -> None:
    prepared, runs, diff = _prepared_runs(reference_bytes)
    context = _diff_context()
    corrupt_run = runs[0].model_copy(update={"artifact_hash": _EMPTY_HASH})

    with pytest.raises(ValueError, match="invalid persisted identities"):
        build_scenario_diff(prepared, (corrupt_run, runs[1]), diff, context)

    source = diff.outcomes[0]
    assert isinstance(source, ComparableScenario)
    changed = replace(source, source_result_fingerprint=_EMPTY_HASH)
    mismatched = replace(diff, outcomes=(changed, *diff.outcomes[1:]))
    with pytest.raises(ValueError, match="does not match its analysis run"):
        build_scenario_diff(prepared, runs, mismatched, context)


def test_context_requires_utc_and_default_is_usable() -> None:
    with pytest.raises(ValueError, match="must use UTC"):
        DiffContext(
            diff_id="diff-naive",
            created_at_utc=datetime(2026, 8, 4, 12),
            environment=_environment(),
        )

    context = default_diff_context()
    assert context.diff_id.startswith("diff-")
    assert context.created_at_utc.utcoffset() == timedelta()
    assert context.environment.dependencies == tuple(
        sorted(context.environment.dependencies)
    )
