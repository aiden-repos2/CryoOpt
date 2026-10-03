"""Worker-composed result presentation without repeating a calculation."""

from dataclasses import dataclass

from cryoopt.application.diff_execution import DiffExecution
from cryoopt.application.optimization_workflow import OptimizationStudy
from cryoopt.contracts.diagnostics import Diagnostic
from cryoopt.contracts.run import AnalysisRun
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
    return PresentedResult(
        outcome,
        run_views(outcome),
        f"{status}\nChecksum: {outcome.checksum}",
        outcome.diagnostics,
    )
