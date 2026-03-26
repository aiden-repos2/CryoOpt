"""Convert a pure scenario scenario diff into a sealed file."""

from typing import Literal, cast

from cryoopt.analysis.diff_adapters import comparable_from_analysis_run
from cryoopt.analysis.diff_models import (
    ComparableScenario,
    DiffCell,
    MetricDiff,
    ScenarioDeltas,
)
from cryoopt.analysis.diff_models import (
    MetricScope as AnalysisMetricScope,
)
from cryoopt.application.diff_context import DiffContext
from cryoopt.application.project_preparation import PreparedProject
from cryoopt.contracts.diff import (
    CableMetricId,
    CableStatusReference,
    DeltaStatus,
    DiffMetricCell,
    DiffMetricRow,
    DiffStatus,
    MetricScope,
    RunOutcomeReference,
    ScenarioDiff,
    SourceValueStatus,
    StageMetricId,
)
from cryoopt.contracts.run import AnalysisRun, EngineIdentity
from cryoopt.io.diff_integrity import seal_scenario_diff
from cryoopt.io.run_integrity import identities_match
from cryoopt.version import (
    DIFF_FINGERPRINT_POLICY,
    DOCUMENT_HASH_POLICY,
    PROJECT_FINGERPRINT_POLICY,
    __version__,
)

_EMPTY_HASH = "sha256:" + "0" * 64
type _Unit = Literal["W", "1", "kg", "s", "dB"]


def build_scenario_diff(
    prepared: PreparedProject,
    runs: tuple[AnalysisRun, ...],
    diff: ScenarioDeltas,
    context: DiffContext,
) -> ScenarioDiff:
    ordered_runs = _validated_runs(prepared, runs, diff)
    draft = ScenarioDiff(
        comparison_id=context.diff_id,
        created_at_utc=context.created_at_utc,
        engine=EngineIdentity(package_version=__version__, build_id=context.build_id),
        project_id=prepared.source_project.project_id,
        source_artifact_hash=prepared.source_checksum,
        project_fingerprint=prepared.project_fingerprint,
        project_fingerprint_policy=PROJECT_FINGERPRINT_POLICY,
        scenario_outcomes=tuple(_run_reference(run) for run in ordered_runs),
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
    return seal_scenario_diff(draft)


def _validated_runs(
    prepared: PreparedProject,
    runs: tuple[AnalysisRun, ...],
    diff: ScenarioDeltas,
) -> tuple[AnalysisRun, ...]:
    if not runs:
        raise ValueError("scenario diff requires analysis runs")
    ordered = tuple(sorted(runs, key=lambda item: item.input.scenario_id))
    scenario_ids = tuple(item.input.scenario_id for item in ordered)
    if len(set(scenario_ids)) != len(scenario_ids):
        raise ValueError("scenario analysis runs must be unique by scenario")
    persisted_ids = tuple(item.run_id for item in ordered)
    if len(set(persisted_ids)) != len(persisted_ids):
        raise ValueError("scenario analysis run IDs must be unique")
    outcome_ids = tuple(item.scenario_id for item in diff.outcomes)
    if outcome_ids != scenario_ids:
        raise ValueError("scenario outcomes must exactly match analysis runs")
    for run, outcome in zip(ordered, diff.outcomes, strict=True):
        _validate_run_identity(prepared, run)
        if not isinstance(outcome, ComparableScenario):
            raise ValueError("saved scenario diffs require run outcomes")
        if comparable_from_analysis_run(run) != outcome:
            raise ValueError("scenario outcome does not match its analysis run")
    return ordered


def _validate_run_identity(prepared: PreparedProject, run: AnalysisRun) -> None:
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


def _run_reference(run: AnalysisRun) -> RunOutcomeReference:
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
        run_id=run.run_id,
        artifact_hash=run.checksum,
        input_fingerprint=run.input.input_fingerprint,
        result_fingerprint=run.result_fingerprint,
        status=run.status,
        stage_ids=tuple(sorted(item.stage_id for item in run.stage_balances)),
        cable_statuses=cables,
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
