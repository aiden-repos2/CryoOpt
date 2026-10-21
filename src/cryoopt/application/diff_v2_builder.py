"""Add operating cases and costs to a scenario diff."""

from typing import Any

from cryoopt.contracts.diff import (
    DiffOutcomeReference,
    ReportOutcomeReference,
)
from cryoopt.contracts.diff_v2 import (
    CostDiff,
    OperatingCaseDiff,
    ScenarioDiffV2,
    capital_status,
    case_status,
    configuration_match,
    cost_status,
)
from cryoopt.contracts.project_v2 import SystemProjectV2
from cryoopt.contracts.run import AnalysisRun
from cryoopt.contracts.run_v2 import AnalysisRunV2
from cryoopt.io.diff_integrity import seal_scenario_diff
from cryoopt.version import DIFF_FINGERPRINT_POLICY_V2


def build_study_diff(
    fields: dict[str, Any],
    project: SystemProjectV2,
    runs: tuple[AnalysisRun, ...],
) -> ScenarioDiffV2:
    outcomes: tuple[DiffOutcomeReference, ...] = fields["scenario_outcomes"]
    baseline_id: str = fields["baseline_scenario_id"]
    scenarios = {item.scenario_id: item for item in project.scenarios}
    runs_by_scenario = {item.input.scenario_id: item for item in runs}
    case_rows = []
    cost_rows = []
    for outcome in outcomes:
        scenario = scenarios[outcome.scenario_id]
        run = runs_by_scenario.get(outcome.scenario_id)
        if run is not None and not isinstance(run, AnalysisRunV2):
            raise ValueError("v2 scenario diff requires v2 analysis runs")
        studies = run.study_results if isinstance(run, AnalysisRunV2) else None
        case_rows.append(
            OperatingCaseDiff(
                scenario_id=outcome.scenario_id,
                installation_id=scenario.installation_id,
                operating_configuration_id=scenario.operating_configuration_id,
                operating_state_id=scenario.operating_state_id,
                case=scenario.operating_case,
                result=studies.operating_case if studies else None,
                status="outcome_unavailable",
            )
        )
        cost_rows.append(
            CostDiff(
                scenario_id=outcome.scenario_id,
                result=studies.cost if studies else None,
                status="outcome_unavailable",
            )
        )
    baseline_case = next(row for row in case_rows if row.scenario_id == baseline_id)
    baseline_cost = next(row for row in cost_rows if row.scenario_id == baseline_id)
    case_rows = [
        row.model_copy(
            update={
                "status": case_status(
                    baseline_case,
                    row,
                    isinstance(outcome, ReportOutcomeReference),
                ),
                "same_configuration": configuration_match(baseline_case, row),
                "smallest_margin_delta_w": _margin_delta(baseline_case, row),
            }
        )
        for row, outcome in zip(case_rows, outcomes, strict=True)
    ]
    case_by_id = {item.scenario_id: item for item in case_rows}
    cost_rows = [
        row.model_copy(
            update={
                "status": cost_status(
                    baseline_cost,
                    row,
                    baseline_case,
                    case_by_id[row.scenario_id],
                    isinstance(outcome, ReportOutcomeReference),
                ),
                "ownership_delta": _cost_delta(
                    baseline_cost,
                    row,
                    baseline_case,
                    case_by_id[row.scenario_id],
                    isinstance(outcome, ReportOutcomeReference),
                ),
                "capital_status": capital_status(baseline_cost, row),
                "capital_delta": _capital_delta(baseline_cost, row),
            }
        )
        for row, outcome in zip(cost_rows, outcomes, strict=True)
    ]
    diff = ScenarioDiffV2(
        **dict(
            fields,
            comparison_schema_version=2,
            comparison_fingerprint_policy=DIFF_FINGERPRINT_POLICY_V2,
        ),
        operating_cases=tuple(case_rows),
        costs=tuple(cost_rows),
    )
    return seal_scenario_diff(diff)


def _margin_delta(
    baseline: OperatingCaseDiff, candidate: OperatingCaseDiff
) -> float | None:
    if case_status(baseline, candidate, False) != "comparable":
        return None
    assert baseline.result is not None and candidate.result is not None
    baseline_margin = baseline.result.smallest_stage_margin_w
    candidate_margin = candidate.result.smallest_stage_margin_w
    if baseline_margin is None or candidate_margin is None:
        return None
    return candidate_margin - baseline_margin


def _cost_delta(
    baseline: CostDiff,
    candidate: CostDiff,
    baseline_case: OperatingCaseDiff,
    candidate_case: OperatingCaseDiff,
    unavailable: bool,
) -> float | None:
    if (
        cost_status(baseline, candidate, baseline_case, candidate_case, unavailable)
        != "comparable"
    ):
        return None
    assert baseline.result is not None and candidate.result is not None
    assert baseline.result.ownership_total is not None
    assert candidate.result.ownership_total is not None
    return candidate.result.ownership_total - baseline.result.ownership_total


def _capital_delta(baseline: CostDiff, candidate: CostDiff) -> float | None:
    if capital_status(baseline, candidate) != "comparable":
        return None
    assert baseline.result is not None and candidate.result is not None
    assert baseline.result.capital_total is not None
    assert candidate.result.capital_total is not None
    return candidate.result.capital_total - baseline.result.capital_total
