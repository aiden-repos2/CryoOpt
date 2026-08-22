"""Build a saved scenario diff from the calculated outcomes."""

from collections.abc import Mapping
from typing import Any, Literal, cast

from cryoopt.analysis.diff_adapters import comparable_from_analysis_run
from cryoopt.analysis.diff_models import (
    CatalogManifestBasis,
    ComparableScenario,
    DiffBasis,
    DiffCell,
    MetricDiff,
    ScenarioDeltas,
    UnavailableScenario,
)
from cryoopt.analysis.diff_models import (
    MetricScope as AnalysisMetricScope,
)
from cryoopt.application.diff_basis_snapshot import diff_basis_snapshot
from cryoopt.application.diff_context import DiffContext
from cryoopt.application.diff_v2_builder import build_study_diff
from cryoopt.application.project_preparation import PreparedProject
from cryoopt.application.project_source import ParsedProject
from cryoopt.contracts.diff import (
    CableMetricId,
    CableStatusReference,
    DeltaStatus,
    DiffBasisSnapshot,
    DiffMetricCell,
    DiffMetricRow,
    DiffStatus,
    MetricScope,
    ReportOutcomeReference,
    RunOutcomeReference,
    ScenarioDiff,
    SourceValueStatus,
    StageMetricId,
)
from cryoopt.contracts.project_v2 import SystemProjectV2
from cryoopt.contracts.run import AnalysisRun, EngineIdentity
from cryoopt.contracts.validation import ValidationReport, ValidationStatus
from cryoopt.io.diff_integrity import seal_scenario_diff
from cryoopt.io.run_integrity import identities_match
from cryoopt.io.validation_integrity import validation_checksum
from cryoopt.version import (
    DIFF_FINGERPRINT_POLICY,
    DOCUMENT_HASH_POLICY,
    PROJECT_FINGERPRINT_POLICY,
    PROJECT_FINGERPRINT_POLICY_V2,
    __version__,
)

_EMPTY_HASH = "sha256:" + "0" * 64
type _Unit = Literal["W", "1", "kg", "s", "dB"]


def build_scenario_diff(
    prepared: PreparedProject | ParsedProject,
    runs: tuple[AnalysisRun, ...],
    diff: ScenarioDeltas,
    context: DiffContext,
    *,
    reports: Mapping[str, ValidationReport] | None = None,
) -> ScenarioDiff:
    ordered_runs, ordered_reports = _validated_outcomes(
        prepared,
        runs,
        reports or {},
        diff,
    )
    outcome_references = tuple(
        _run_reference(run, diff_basis_snapshot(outcome.basis))
        if (run := ordered_runs.get(outcome.scenario_id)) is not None
        else _report_reference(
            outcome.scenario_id,
            ordered_reports[outcome.scenario_id],
            diff_basis_snapshot(outcome.basis),
        )
        for outcome in diff.outcomes
    )
    values: dict[str, Any] = dict(
        comparison_id=context.diff_id,
        created_at_utc=context.created_at_utc,
        engine=EngineIdentity(package_version=__version__, build_id=context.build_id),
        project_id=prepared.source_project.project_id,
        source_artifact_hash=prepared.source_checksum,
        project_fingerprint=prepared.project_fingerprint,
        project_fingerprint_policy=(
            PROJECT_FINGERPRINT_POLICY_V2
            if isinstance(prepared.source_project, SystemProjectV2)
            else PROJECT_FINGERPRINT_POLICY
        ),
        scenario_outcomes=outcome_references,
        baseline_scenario_id=diff.baseline_scenario_id,
        metrics=tuple(_metric_row(row) for row in diff.metrics),
        comparison_status=DiffStatus(diff.status.value),
        diagnostics=diff.diagnostics,
        comparison_fingerprint=_EMPTY_HASH,
        comparison_fingerprint_policy=DIFF_FINGERPRINT_POLICY,
        environment=context.environment,
        artifact_hash_policy=DOCUMENT_HASH_POLICY,
        artifact_hash=_EMPTY_HASH,
    )
    if isinstance(prepared.source_project, SystemProjectV2):
        return build_study_diff(values, prepared.source_project, runs)
    draft = ScenarioDiff(**values)
    return seal_scenario_diff(draft)


def _validated_outcomes(
    prepared: PreparedProject | ParsedProject,
    runs: tuple[AnalysisRun, ...],
    reports: Mapping[str, ValidationReport],
    diff: ScenarioDeltas,
) -> tuple[dict[str, AnalysisRun], dict[str, ValidationReport]]:
    if not runs and not reports:
        raise ValueError("scenario diff requires analysis runs or validation reports")
    ordered = tuple(sorted(runs, key=lambda item: item.input.scenario_id))
    run_ids = tuple(item.input.scenario_id for item in ordered)
    if len(set(run_ids)) != len(run_ids):
        raise ValueError("scenario analysis runs must be unique by scenario")
    persisted_ids = tuple(item.run_id for item in ordered)
    if len(set(persisted_ids)) != len(persisted_ids):
        raise ValueError("scenario analysis run IDs must be unique")
    report_ids = tuple(reports)
    if len(set(report_ids)) != len(report_ids) or set(run_ids) & set(report_ids):
        raise ValueError("scenario outcomes must be unique")
    persisted_report_ids = tuple(report.report_id for report in reports.values())
    if len(set(persisted_report_ids)) != len(persisted_report_ids):
        raise ValueError("scenario validation report IDs must be unique")
    scenario_ids = tuple(sorted((*run_ids, *report_ids)))
    outcome_ids = tuple(item.scenario_id for item in diff.outcomes)
    if outcome_ids != scenario_ids:
        raise ValueError("scenario outcomes must exactly match persisted outcomes")
    runs_by_scenario = {item.input.scenario_id: item for item in ordered}
    reports_by_scenario = dict(reports)
    for outcome in diff.outcomes:
        run = runs_by_scenario.get(outcome.scenario_id)
        if run is None:
            _validate_report_identity(
                prepared,
                reports_by_scenario[outcome.scenario_id],
            )
            if not isinstance(outcome, UnavailableScenario):
                raise ValueError("validation report requires an unavailable outcome")
            if outcome.source_report_fingerprint != (
                reports_by_scenario[outcome.scenario_id].checksum
            ):
                raise ValueError("scenario outcome does not match its report")
            _validate_unavailable_basis(prepared, outcome)
            continue
        _validate_run_identity(prepared, run)
        if not isinstance(outcome, ComparableScenario):
            raise ValueError("saved scenario diffs require run outcomes")
        if comparable_from_analysis_run(run) != outcome:
            raise ValueError("scenario outcome does not match its analysis run")
    return runs_by_scenario, reports_by_scenario


def _validate_unavailable_basis(
    prepared: PreparedProject | ParsedProject,
    outcome: UnavailableScenario,
) -> None:
    project = prepared.source_project
    policy = project.model_policy
    expected = DiffBasis(
        project_id=project.project_id,
        source_checksum=prepared.source_checksum,
        project_fingerprint=prepared.project_fingerprint,
        fingerprint_policy=(
            PROJECT_FINGERPRINT_POLICY_V2
            if isinstance(project, SystemProjectV2)
            else PROJECT_FINGERPRINT_POLICY
        ),
        engine=outcome.basis.engine,
        model_versions=tuple(policy.model_versions.items()),
        catalog_manifests=tuple(
            CatalogManifestBasis(
                catalog_id=item.catalog_id,
                catalog_version=item.catalog_version,
                manifest_hash=item.content_hash,
            )
            for item in project.catalog_manifests
        ),
        numerical_policy_id=policy.numerical_policy.policy_id,
        numerical_policy_version=policy.numerical_policy.version,
        physical_constants_version=policy.physical_constants_version,
    )
    if outcome.basis != expected:
        raise ValueError("scenario outcome basis does not match its project")


def _validate_run_identity(
    prepared: PreparedProject | ParsedProject,
    run: AnalysisRun,
) -> None:
    values_match = (
        run.input.project_id == prepared.source_project.project_id
        and run.input.source_checksum == prepared.source_checksum
        and run.input.project_fingerprint == prepared.project_fingerprint
        and run.input.source_project_snapshot == prepared.source_project
    )
    if not values_match:
        raise ValueError("scenario run does not match the prepared project")
    if not identities_match(run):
        raise ValueError("scenario run has invalid persisted identities")


def _validate_report_identity(
    prepared: PreparedProject | ParsedProject,
    report: ValidationReport,
) -> None:
    if report.status is ValidationStatus.VALID:
        raise ValueError("scenario report outcomes must be non-valid")
    if validation_checksum(report) != report.checksum:
        raise ValueError("scenario report has an invalid file checksum")
    if report.source_checksum != prepared.source_checksum:
        raise ValueError("scenario report does not match the prepared project")
    if report.project_id not in (None, prepared.source_project.project_id):
        raise ValueError("scenario report does not match the prepared project")


def _run_reference(
    run: AnalysisRun,
    basis: DiffBasisSnapshot,
) -> RunOutcomeReference:
    cables = tuple(
        CableStatusReference(
            cable_id=item.cable_id,
            calculation_status=item.calculation_status,
            applicability_status=item.applicability_status,
        )
        for item in sorted(run.cable_results, key=lambda item: item.cable_id)
    )
    return RunOutcomeReference(
        scenario_id=run.input.scenario_id,
        basis=basis,
        run_id=run.run_id,
        artifact_hash=run.checksum,
        input_fingerprint=run.input.input_fingerprint,
        result_fingerprint=run.result_fingerprint,
        status=run.status,
        stage_ids=tuple(sorted(item.stage_id for item in run.stage_balances)),
        cable_statuses=cables,
    )


def _report_reference(
    scenario_id: str,
    report: ValidationReport,
    basis: DiffBasisSnapshot,
) -> ReportOutcomeReference:
    return ReportOutcomeReference(
        scenario_id=scenario_id,
        basis=basis,
        report_id=report.report_id,
        artifact_hash=report.checksum,
        status=report.status,
    )


def _metric_row(row: MetricDiff) -> DiffMetricRow:
    if row.scope is AnalysisMetricScope.STAGE:
        scope = MetricScope.STAGE
        metric_id: StageMetricId | CableMetricId = StageMetricId(row.metric_id.value)
    else:
        scope = MetricScope.CABLE
        metric_id = CableMetricId(row.metric_id.value)
    return DiffMetricRow(
        scope=scope,
        stage_id=row.stage_id,
        cable_id=row.cable_id,
        metric_id=metric_id,
        unit=cast(_Unit, row.unit),
        cells=tuple(_metric_cell(cell) for cell in row.cells),
    )


def _metric_cell(cell: DiffCell) -> DiffMetricCell:
    return DiffMetricCell(
        scenario_id=cell.scenario_id,
        source_value=cell.source_value,
        source_status=SourceValueStatus(cell.source_status.value),
        absolute_delta=cell.absolute_delta,
        absolute_status=DeltaStatus(cell.absolute_status.value),
        relative_delta=cell.relative_delta,
        relative_status=DeltaStatus(cell.relative_status.value),
        diagnostic_codes=cell.diagnostic_codes,
    )


__all__ = ["build_scenario_diff"]
