"""Worker-composed result presentation without repeating a calculation."""

from dataclasses import dataclass

from cryoopt.application.diff_execution import DiffExecution
from cryoopt.contracts.diagnostics import Diagnostic
from cryoopt.contracts.run import AnalysisRun
from cryoopt.contracts.validation import ValidationReport
from cryoopt.visualization.diff_views import diff_views
from cryoopt.visualization.run_views import run_views
from cryoopt.visualization.view_types import ViewSpec


@dataclass(frozen=True, slots=True)
class PresentedResult:
    outcome: AnalysisRun | DiffExecution | ValidationReport
    views: tuple[ViewSpec, ...]
    status: str
    diagnostics: tuple[Diagnostic, ...]


def present_result(
    outcome: AnalysisRun | DiffExecution | ValidationReport,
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
