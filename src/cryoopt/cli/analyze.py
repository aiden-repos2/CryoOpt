"""Run one scenario and map its status to a CLI exit code."""

import json
from argparse import Namespace
from pathlib import Path

from cryoopt.application.analyze_project import (
    ScenarioSelectionError,
    analyze_project_file,
)
from cryoopt.contracts.run import RunStatus
from cryoopt.contracts.status import (
    ApplicabilityStatus,
    CalculationStatus,
    FeasibilityStatus,
)
from cryoopt.contracts.validation import ValidationReport, ValidationStatus
from cryoopt.io.run_json import analysis_run_json, write_analysis_run
from cryoopt.io.validation_json import (
    validation_report_json,
    write_validation_report,
)

SCENARIO_SELECTION_CODE = "ANALYSIS_SCENARIO_SELECTION_INVALID"


def run_analyze(arguments: Namespace) -> int:
    if arguments.output is not None and _same_location(
        arguments.project, arguments.output
    ):
        raise OSError("analysis output cannot overwrite the source project")
    try:
        outcome = analyze_project_file(
            arguments.project,
            scenario_id=arguments.scenario,
        )
    except ScenarioSelectionError as exc:
        _print_selection_error(exc, compact=arguments.compact)
        return 3

    indent = None if arguments.compact else 2
    if isinstance(outcome, ValidationReport):
        if arguments.output is not None:
            write_validation_report(arguments.output, outcome)
        print(validation_report_json(outcome, indent=indent).decode(), end="")
        return _validation_exit_code(outcome.status)

    if arguments.output is not None:
        write_analysis_run(arguments.output, outcome)
    print(analysis_run_json(outcome, indent=indent).decode(), end="")
    return _analysis_exit_code(outcome.status)


def _analysis_exit_code(status: RunStatus) -> int:
    if status.calculation_status is not CalculationStatus.COMPLETE:
        return 5
    if status.applicability_status is not ApplicabilityStatus.APPLICABLE:
        return 5
    if status.feasibility_status not in {
        FeasibilityStatus.FEASIBLE,
        FeasibilityStatus.INFEASIBLE,
    }:
        return 5
    return 0


def _validation_exit_code(status: ValidationStatus) -> int:
    if status is ValidationStatus.RESOURCE_ERROR:
        return 4
    return 3


def _print_selection_error(error: ScenarioSelectionError, *, compact: bool) -> None:
    """Emit the versioned request envelope used for exit code 3."""
    envelope = {
        "error_schema_version": 1,
        "status": "request_error",
        "exit_code": 3,
        "diagnostics": [
            {
                "code": SCENARIO_SELECTION_CODE,
                "severity": "error",
                "message": str(error),
            }
        ],
    }
    print(
        json.dumps(
            envelope,
            indent=None if compact else 2,
            ensure_ascii=False,
            sort_keys=True,
            separators=(",", ":") if compact else None,
        )
    )


def _same_location(project: str, output: str) -> bool:
    return Path(project).resolve(strict=False) == Path(output).resolve(strict=False)


__all__ = ["run_analyze"]
