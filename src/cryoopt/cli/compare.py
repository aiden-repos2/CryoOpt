"""Compare selected scenarios against a baseline from the command line."""

import json
from argparse import Namespace
from pathlib import Path

from cryoopt.application.compare_project import (
    DiffSelectionError,
    compare_project_file,
)
from cryoopt.contracts.diff import DiffStatus
from cryoopt.contracts.validation import ValidationReport, ValidationStatus
from cryoopt.io.diff_json import (
    scenario_diff_json,
    write_scenario_diff,
)
from cryoopt.io.validation_json import (
    validation_report_json,
    write_validation_report,
)


def run_compare(arguments: Namespace) -> int:
    if arguments.output is not None and _same_location(
        arguments.project, arguments.output
    ):
        raise OSError("scenario diff output cannot overwrite the source project")
    selected = None
    if arguments.scenarios is not None:
        selected = tuple(arguments.scenarios)
    try:
        outcome = compare_project_file(
            arguments.project,
            baseline_scenario_id=arguments.baseline,
            scenario_ids=selected,
        )
    except DiffSelectionError as exc:
        _print_selection_error(exc, compact=arguments.compact)
        return 3

    indent = None if arguments.compact else 2
    if isinstance(outcome, ValidationReport):
        if arguments.output is not None:
            write_validation_report(arguments.output, outcome)
        print(validation_report_json(outcome, indent=indent).decode(), end="")
        return _validation_exit_code(outcome.status)

    if arguments.output is not None:
        write_scenario_diff(arguments.output, outcome)
    print(scenario_diff_json(outcome, indent=indent).decode(), end="")
    return _diff_exit_code(outcome.status)


def _diff_exit_code(status: DiffStatus) -> int:
    if status is DiffStatus.COMPLETE:
        return 0
    return 6


def _validation_exit_code(status: ValidationStatus) -> int:
    if status is ValidationStatus.RESOURCE_ERROR:
        return 4
    return 3


def _print_selection_error(error: DiffSelectionError, *, compact: bool) -> None:
    """Emit the versioned request envelope used for exit code 3."""
    envelope = {
        "error_schema_version": 1,
        "status": "request_error",
        "exit_code": 3,
        "diagnostics": [
            {
                "code": error.code,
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


__all__ = ["run_compare"]
