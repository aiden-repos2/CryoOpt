"""Export a saved result and report file or rendering errors."""

import json
from argparse import Namespace

from cryoopt.application.export_manifest import export_manifest_json
from cryoopt.application.export_result import (
    ExportErrorKind,
    ResultExportError,
    export_result_file,
)

_FIGURE_FORMATS = {
    "none": (),
    "png": ("png",),
    "svg": ("svg",),
    "both": ("png", "svg"),
}


def run_export(arguments: Namespace) -> int:
    try:
        manifest = export_result_file(
            arguments.result,
            arguments.output,
            figure_formats=_FIGURE_FORMATS[arguments.figures],
        )
    except ResultExportError as exc:
        exit_code = _export_exit_code(exc.kind)
        _print_error(exc, exit_code=exit_code)
        return exit_code
    print(export_manifest_json(manifest, indent=2).decode(), end="")
    return 0


def _export_exit_code(kind: ExportErrorKind) -> int:
    if kind is ExportErrorKind.INVALID_RESULT:
        return 3
    return 7


def _print_error(error: ResultExportError, *, exit_code: int) -> None:
    envelope = {
        "error_schema_version": 1,
        "status": "artifact_error" if exit_code == 3 else "export_error",
        "exit_code": exit_code,
        "diagnostics": [
            {
                "code": error.code,
                "severity": "error",
                "message": str(error),
            }
        ],
    }
    print(json.dumps(envelope, ensure_ascii=False, sort_keys=True))


__all__ = ["run_export"]
