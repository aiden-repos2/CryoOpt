"""Export a verified saved optimization study without re-evaluation."""

import json
from argparse import Namespace

from cryoopt.application.export_bundle import ExportErrorKind, ResultExportError
from cryoopt.application.optimization_bundle import load_optimization_study
from cryoopt.application.optimization_export import export_optimization_study

_FIGURE_FORMATS = {
    "none": (),
    "png": ("png",),
    "svg": ("svg",),
    "both": ("png", "svg"),
}


def run_export_optimization(arguments: Namespace) -> int:
    """Load, verify, and project a study into a new export directory."""
    try:
        study = load_optimization_study(arguments.study)
    except (ValueError, OSError) as exc:
        _print_error("artifact_error", 3, "OPTIMIZATION_STUDY_INVALID", str(exc))
        return 3
    try:
        manifest = export_optimization_study(
            study,
            arguments.output,
            figure_formats=_FIGURE_FORMATS[arguments.figures],
            include_pdf=arguments.pdf,
        )
    except ResultExportError as exc:
        exit_code = 3 if exc.kind is ExportErrorKind.INVALID_RESULT else 7
        _print_error(
            "artifact_error" if exit_code == 3 else "export_error",
            exit_code,
            exc.code,
            str(exc),
        )
        return exit_code
    print(
        json.dumps(
            manifest.model_dump(mode="json", exclude_none=True),
            ensure_ascii=False,
            indent=2,
            sort_keys=True,
        )
    )
    return 0


def _print_error(status: str, exit_code: int, code: str, message: str) -> None:
    print(
        json.dumps(
            {
                "error_schema_version": 1,
                "status": status,
                "exit_code": exit_code,
                "diagnostics": [
                    {"code": code, "severity": "error", "message": message}
                ],
            },
            ensure_ascii=False,
            sort_keys=True,
        )
    )


__all__ = ["run_export_optimization"]
