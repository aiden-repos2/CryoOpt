"""Exercise an installed CryoOpt package without checkout project data."""

import argparse
import json
import platform
import re
from collections.abc import Sequence
from importlib.metadata import version
from pathlib import Path
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from tools.installed_smoke_workflow import JsonObject, run_installed_smoke
else:
    from installed_smoke_workflow import JsonObject, run_installed_smoke


def _emit(payload: JsonObject, report_path: Path | None) -> None:
    text = json.dumps(payload, sort_keys=True) + "\n"
    if report_path is not None:
        report_path.parent.mkdir(parents=True, exist_ok=True)
        report_path.write_text(text, encoding="utf-8")
    print(text, end="")


def _validated_arguments(
    parser: argparse.ArgumentParser, arguments: argparse.Namespace
) -> None:
    if arguments.cell_id is not None and (
        not arguments.cell_id.strip() or len(arguments.cell_id) > 100
    ):
        parser.error("cell ID must contain 1 to 100 non-whitespace characters")
    if (
        arguments.source_revision is not None
        and re.fullmatch(r"[0-9a-f]{40}|[0-9a-f]{64}", arguments.source_revision)
        is None
    ):
        parser.error("source revision must be a 40- or 64-character lowercase hash")
    distribution_values = (
        arguments.distribution_kind,
        arguments.distribution_filename,
        arguments.distribution_sha256,
    )
    if any(item is not None for item in distribution_values) and any(
        item is None for item in distribution_values
    ):
        parser.error("distribution identity fields must be provided together")
    if (
        arguments.distribution_sha256 is not None
        and re.fullmatch(r"sha256:[0-9a-f]{64}", arguments.distribution_sha256) is None
    ):
        parser.error("distribution SHA-256 is invalid")


def _candidate(arguments: argparse.Namespace) -> JsonObject:
    distribution = None
    if arguments.distribution_kind is not None:
        distribution = {
            "filename": arguments.distribution_filename,
            "kind": arguments.distribution_kind,
            "sha256": arguments.distribution_sha256,
        }
    return {
        "distribution": distribution,
        "source_revision": arguments.source_revision,
    }


def _environment() -> JsonObject:
    environment: JsonObject = {
        "cryoopt_version": "unavailable",
        "machine": platform.machine(),
        "os_release": _os_release(),
        "platform": platform.platform(),
        "python_version": platform.python_version(),
    }
    from cryoopt.application.runtime_environment import current_environment

    environment["cryoopt_version"] = version("cryoopt")
    environment.update(current_environment().model_dump(mode="json", exclude_none=True))
    return environment


def _os_release() -> JsonObject:
    system = platform.system()
    if system == "Linux":
        linux_release = platform.freedesktop_os_release()
        return {
            "id": linux_release.get("ID"),
            "version_id": linux_release.get("VERSION_ID"),
        }
    if system == "Darwin":
        return {"id": "macos", "version_id": platform.mac_ver()[0]}
    if system == "Windows":
        release, version_value, _, _ = platform.win32_ver()
        return {
            "edition": platform.win32_edition(),
            "id": "windows",
            "release": release,
            "version_id": version_value,
        }
    return {"id": system.lower(), "version_id": platform.release()}


def _validate_output_paths(
    parser: argparse.ArgumentParser,
    report: Path | None,
    run_file: Path | None,
    export_bundle: Path | None,
) -> None:
    files = tuple(item for item in (report, run_file) if item is not None)
    if len(set(files)) != len(files):
        parser.error("report and run file paths must be distinct")
    if export_bundle is not None and any(
        item == export_bundle or export_bundle in item.parents for item in files
    ):
        parser.error("report and run file cannot be inside the export bundle")


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--report", type=Path)
    parser.add_argument("--cell-id")
    parser.add_argument("--source-revision")
    parser.add_argument("--distribution-kind", choices=("wheel", "sdist"))
    parser.add_argument("--distribution-filename")
    parser.add_argument("--distribution-sha256")
    parser.add_argument("--run-file", type=Path)
    parser.add_argument("--export-bundle", type=Path)
    arguments = parser.parse_args(argv)
    _validated_arguments(parser, arguments)
    report = arguments.report.resolve() if arguments.report is not None else None
    run_file = arguments.run_file.resolve() if arguments.run_file is not None else None
    export_bundle = (
        arguments.export_bundle.resolve()
        if arguments.export_bundle is not None
        else None
    )
    _validate_output_paths(parser, report, run_file, export_bundle)
    candidate = _candidate(arguments)
    environment: JsonObject = {
        "cryoopt_version": "unavailable",
        "machine": platform.machine(),
        "platform": platform.platform(),
        "python_version": platform.python_version(),
    }
    try:
        environment = _environment()
        results = run_installed_smoke(
            run_file=run_file,
            export_bundle=export_bundle,
        )
    except Exception as exc:  # The smoke boundary records every failure as JSON.
        _emit(
            {
                "candidate": candidate,
                "cell_id": arguments.cell_id,
                "environment": environment,
                "error": type(exc).__name__,
                "message": str(exc),
                "status": "failed",
            },
            report,
        )
        return 1
    _emit(
        {
            "candidate": candidate,
            "cell_id": arguments.cell_id,
            "environment": environment,
            "results": results,
            "status": "passed",
        },
        report,
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
