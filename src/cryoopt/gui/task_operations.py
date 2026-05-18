"""Worker-side adapters to the same public services used by Python clients."""

from cryoopt.application.analyze_project import analyze_project_bytes
from cryoopt.application.compare_project import compare_project_execution_bytes
from cryoopt.application.diff_execution import DiffExecution
from cryoopt.application.validate_project import validate_project_bytes
from cryoopt.contracts.run import AnalysisRun
from cryoopt.contracts.validation import ValidationReport
from cryoopt.gui.session_requests import SessionRequest


def validate_draft(request: SessionRequest) -> ValidationReport:
    return validate_project_bytes(request.data, source_path=request.source_path)


def analyze_draft(
    request: SessionRequest, scenario_id: str | None
) -> AnalysisRun | ValidationReport:
    return analyze_project_bytes(
        request.data,
        source_path=request.source_path,
        scenario_id=scenario_id,
    )


def compare_draft(
    request: SessionRequest,
    baseline: str,
    scenario_ids: tuple[str, ...],
) -> DiffExecution | ValidationReport:
    return compare_project_execution_bytes(
        request.data,
        source_path=request.source_path,
        baseline_scenario_id=baseline,
        scenario_ids=scenario_ids,
    )
