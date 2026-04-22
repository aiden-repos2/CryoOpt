"""Build saved scenario diffs for file format tests."""

from datetime import UTC, datetime
from typing import Any, cast

from cryoopt.contracts.diagnostics import Diagnostic, Severity
from cryoopt.contracts.diff import (
    DeltaStatus,
    DiffBasisSnapshot,
    DiffCatalogManifest,
    DiffMetricCell,
    DiffMetricRow,
    DiffModelVersion,
    DiffStatus,
    MetricScope,
    ReportOutcomeReference,
    RunOutcomeReference,
    ScenarioDiff,
    SourceValueStatus,
    StageMetricId,
)
from cryoopt.contracts.provenance import EvidenceStatus
from cryoopt.contracts.run import EngineIdentity, RunEnvironment, RunStatus
from cryoopt.contracts.status import (
    ApplicabilityStatus,
    CalculationStatus,
    FeasibilityStatus,
)
from cryoopt.contracts.validation import ValidationStatus
from cryoopt.io.diff_integrity import seal_scenario_diff

HASHES = tuple(f"sha256:{digit * 64}" for digit in "0123456789abcdef")


def diff_fixture(*, report_candidate: bool = False) -> ScenarioDiff:
    baseline = _run("baseline", 1)
    candidate = _report("candidate") if report_candidate else _run("candidate", 5)
    rows = tuple(
        _row(metric, report_candidate=report_candidate)
        for metric in sorted(StageMetricId, key=lambda item: item.value)
    )
    draft = ScenarioDiff(
        comparison_id="diff-1",
        created_at_utc=datetime(2026, 8, 4, 12, tzinfo=UTC),
        engine=EngineIdentity(package_version="0.1.0", build_id="build-1"),
        project_id="project-1",
        source_artifact_hash=HASHES[3],
        project_fingerprint=HASHES[4],
        project_fingerprint_policy="sha256-f64-project-v1",
        scenario_outcomes=(baseline, candidate),
        baseline_scenario_id="baseline",
        metrics=rows,
        comparison_status=(
            DiffStatus.INCOMPLETE if report_candidate else DiffStatus.COMPLETE
        ),
        diagnostics=(_diagnostic(),),
        comparison_fingerprint=HASHES[5],
        comparison_fingerprint_policy="sha256-f64-comparison-v1",
        environment=RunEnvironment(
            python_version="3.12.0",
            platform="test-platform",
            dependencies=("pydantic==2.10", "scipy==1.15"),
            locale="C",
        ),
        artifact_hash_policy="sha256-json-artifact-v1",
        artifact_hash=HASHES[6],
    )
    return seal_scenario_diff(draft)


def _run(scenario_id: str, index: int) -> RunOutcomeReference:
    return RunOutcomeReference(
        scenario_id=scenario_id,
        basis=_basis(),
        run_id=f"run-{scenario_id}",
        artifact_hash=HASHES[index],
        input_fingerprint=HASHES[index + 1],
        result_fingerprint=HASHES[index + 2],
        status=RunStatus(
            calculation_status=CalculationStatus.COMPLETE,
            applicability_status=ApplicabilityStatus.APPLICABLE,
            evidence_status=EvidenceStatus.UNREVIEWED,
            feasibility_status=FeasibilityStatus.FEASIBLE,
        ),
        stage_ids=("stage-a",),
    )


def _report(scenario_id: str) -> ReportOutcomeReference:
    return ReportOutcomeReference(
        scenario_id=scenario_id,
        basis=_basis(),
        report_id=f"report-{scenario_id}",
        artifact_hash=HASHES[9],
        status=ValidationStatus.RESOURCE_ERROR,
    )


def _basis() -> DiffBasisSnapshot:
    return DiffBasisSnapshot(
        project_id="project-1",
        source_artifact_hash=HASHES[3],
        project_fingerprint=HASHES[4],
        fingerprint_policy="sha256-f64-project-v1",
        engine=EngineIdentity(package_version="0.1.0", build_id="build-1"),
        model_versions=(
            DiffModelVersion(model_id="SM-BAL-001", model_version="1.0.0"),
        ),
        catalog_manifests=(
            DiffCatalogManifest(
                catalog_id="catalog-a",
                catalog_version="1.0.0",
                manifest_hash=HASHES[10],
            ),
        ),
        numerical_policy_id="NUM-001",
        numerical_policy_version=1,
        physical_constants_version="CODATA-2018",
    )


def _row(metric_id: StageMetricId, *, report_candidate: bool) -> DiffMetricRow:
    units = {
        StageMetricId.CAPACITY: "W",
        StageMetricId.CAPACITY_REQUIRED: "W",
        StageMetricId.COOLING_REQUIRED: "W",
        StageMetricId.MARGIN: "W",
        StageMetricId.RESERVE_FRACTION: "1",
        StageMetricId.SIGNED_BALANCE: "W",
        StageMetricId.UTILIZATION: "1",
    }
    return DiffMetricRow(
        scope=MetricScope.STAGE,
        stage_id="stage-a",
        metric_id=metric_id,
        unit=cast(Any, units[metric_id]),
        cells=(_available_cell("baseline", 4.0), _candidate_cell(report_candidate)),
    )


def _available_cell(scenario_id: str, value: float) -> DiffMetricCell:
    absolute = value - 4.0
    return DiffMetricCell(
        scenario_id=scenario_id,
        source_value=value,
        source_status=SourceValueStatus.AVAILABLE,
        absolute_delta=absolute,
        absolute_status=DeltaStatus.AVAILABLE,
        relative_delta=absolute / 4.0,
        relative_status=DeltaStatus.AVAILABLE,
    )


def _candidate_cell(report_candidate: bool) -> DiffMetricCell:
    if not report_candidate:
        return _available_cell("candidate", 6.0)
    return DiffMetricCell(
        scenario_id="candidate",
        source_value=None,
        source_status=SourceValueStatus.OUTCOME_UNAVAILABLE,
        absolute_delta=None,
        absolute_status=DeltaStatus.OUTCOME_INELIGIBLE,
        relative_delta=None,
        relative_status=DeltaStatus.OUTCOME_INELIGIBLE,
        diagnostic_codes=("COMPARISON_OUTCOME_INELIGIBLE",),
    )


def _diagnostic() -> Diagnostic:
    return Diagnostic(
        code="DIFF_NOTE",
        severity=Severity.WARNING,
        message="Diagnostic display prose.",
        path="/diagnostics/reference",
        object_id="candidate",
        context={"stable_reason": "reference"},
        remedy="Diagnostic remedy prose.",
        caused_by="DIFF_SOURCE_NOTE",
    )
