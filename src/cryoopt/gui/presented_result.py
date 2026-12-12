"""Worker-composed result presentation without repeating a calculation."""

from dataclasses import dataclass

from cryoopt.application.diff_execution import DiffExecution
from cryoopt.application.optimization_workflow import OptimizationStudy
from cryoopt.contracts.diagnostics import Diagnostic
from cryoopt.contracts.run import AnalysisRun
from cryoopt.contracts.run_v2 import AnalysisRunV2
from cryoopt.contracts.status import FeasibilityStatus, ReserveStatus
from cryoopt.contracts.validation import ValidationReport
from cryoopt.visualization.diff_views import diff_views
from cryoopt.visualization.optimization_views import optimization_views
from cryoopt.visualization.run_views import run_views
from cryoopt.visualization.view_types import ViewSpec


@dataclass(frozen=True, slots=True)
class PresentedResult:
    outcome: AnalysisRun | DiffExecution | OptimizationStudy | ValidationReport
    views: tuple[ViewSpec, ...]
    status: str
    diagnostics: tuple[Diagnostic, ...]
    capacity_feasible: bool = False
    reserve_details: str = ""


def present_result(
    outcome: AnalysisRun | DiffExecution | OptimizationStudy | ValidationReport,
) -> PresentedResult:
    if isinstance(outcome, ValidationReport):
        return PresentedResult(
            outcome, (), f"Validation: {outcome.status.value}", outcome.diagnostics
        )
    if isinstance(outcome, DiffExecution):
        diff = outcome.diff
        diagnostics = (
            *diff.diagnostics,
            *(item for run in outcome.runs for item in run.diagnostics),
            *(
                item
                for report in outcome.validation_reports
                for item in report.diagnostics
            ),
        )
        return PresentedResult(
            outcome,
            diff_views(diff),
            f"Scenarios: {diff.status.value}\nChecksum: {diff.checksum}",
            diagnostics,
        )
    if isinstance(outcome, OptimizationStudy):
        result = outcome.result
        feasible = sum(item.outcome == "feasible" for item in result.candidates)
        selection_note = (
            "Selection withheld: unverified choices; inspect candidate failures.\n"
            if result.completion_status == "complete_unverified"
            else ""
        )
        return PresentedResult(
            outcome,
            optimization_views(
                outcome.problem,
                result,
                {run.run_id: run for run in outcome.runs},
            ),
            f"Optimization: {result.completion_status}; "
            f"{feasible} feasible of {result.evaluated_count} evaluated\n"
            f"{selection_note}"
            f"Checksum: {result.checksum}",
            tuple(
                item
                for candidate in result.candidates
                for item in candidate.diagnostics
            ),
        )
    status = "; ".join(
        f"{name}: {value}"
        for name, value in outcome.status.model_dump(mode="json").items()
    )
    capacity_feasible = outcome.status.feasibility_status is FeasibilityStatus.FEASIBLE
    return PresentedResult(
        outcome,
        run_views(outcome),
        f"{status}\nChecksum: {outcome.checksum}",
        outcome.diagnostics,
        capacity_feasible=capacity_feasible,
        reserve_details=_reserve_details(outcome) if capacity_feasible else "",
    )


def _reserve_details(run: AnalysisRun) -> str:
    misses = tuple(
        stage
        for stage in run.stage_balances
        if stage.reserve_status is ReserveStatus.BELOW_RESERVE
    )
    if not misses:
        return ""

    case = (
        run.input.calculation_scenario_snapshot.operating_case
        if isinstance(run, AnalysisRunV2)
        else None
    )
    required_stages = (
        set(case.required_stage_ids)
        if case is not None and "reserve" in case.required_study_constraints
        else set()
    )
    sections = ["The cooling load is within capacity at each stage listed."]
    for stage in misses:
        kind = "Required" if stage.stage_id in required_stages else "Recommended"
        section = f"{stage.stage_id} — {kind} reserve target missed"
        actual, target = stage.reserve_fraction, stage.reserve_threshold
        if actual is not None and target is not None:
            actual_percent = f"{actual * 100:.12g}%"
            target_percent = f"{target * 100:.12g}%"
            if actual_percent == target_percent:
                section += f"\nActual reserve fraction {actual!r}, target {target!r}"
            else:
                section += f"\nActual reserve {actual_percent}, target {target_percent}"
        sections.append(section)
    if any(stage.stage_id in required_stages for stage in misses):
        sections.append(
            "Missing a required reserve target fails the operating case requirements."
        )
    return "\n\n".join(sections)
