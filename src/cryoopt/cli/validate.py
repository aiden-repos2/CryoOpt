"""Validate-command adapter and exit-code mapping."""

from argparse import Namespace
from pathlib import Path

from cryoopt.application.validate_project import validate_project_file
from cryoopt.contracts.validation import ValidationStatus
from cryoopt.io.validation_json import validation_report_json, write_validation_report


def run_validate(arguments: Namespace) -> int:
    report = validate_project_file(arguments.project)
    if arguments.output is not None:
        if _same_location(arguments.project, arguments.output):
            raise OSError("validation output cannot overwrite the source project")
        write_validation_report(arguments.output, report)
    indent = None if arguments.compact else 2
    print(validation_report_json(report, indent=indent).decode(), end="")
    if report.status is ValidationStatus.VALID:
        return 0
    if report.status is ValidationStatus.RESOURCE_ERROR:
        return 4
    return 3


def _same_location(project: str, output: str) -> bool:
    return Path(project).resolve(strict=False) == Path(output).resolve(strict=False)
