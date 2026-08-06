"""Explicit temporary ownership without automatic deletion after unsafe failures."""

import shutil
import tempfile
from pathlib import Path

from tools.desktop.build_inventory import write_json
from tools.desktop.process_groups import ProcessCleanupError


def record_failure(report: dict[str, object], error: BaseException) -> None:
    report["status"] = "failed"
    message = f"{type(error).__name__}: {error}"
    prior = report.get("error")
    report["error"] = f"{prior}; {message}" if prior else message
    if isinstance(error, (PermissionError, ProcessCleanupError)):
        report["workspace_retained"] = True


def create_workspace(output: Path, prefix: str, report: dict[str, object]) -> Path:
    workspace = Path(tempfile.mkdtemp(prefix=prefix)).resolve()
    report.update(
        workspace=str(workspace),
        workspace_retained=False,
        temporary_install_cleaned=False,
    )
    try:
        write_json(output / "workspace.json", {"workspace": str(workspace)})
    except BaseException as error:
        record_failure(report, error)
        report["workspace_retained"] = True
        error.add_note(f"Verification workspace retained at {workspace}")
        try:
            write_json(output / "verification.json", report)
        except Exception as recording_error:
            error.add_note(f"Could not record workspace failure: {recording_error}")
        raise
    return workspace


def finish_workspace(
    workspace: Path, report: dict[str, object], *, installed: Path | None = None
) -> None:
    if report.get("status") != "passed":
        report["workspace_retained"] = True
    if report.get("workspace_retained"):
        return
    try:
        if installed is not None:
            if installed.exists():
                installed.rename(workspace / (installed.name + ".removed"))
            report["removed_from_install_path"] = not installed.exists()
        shutil.rmtree(workspace)
        report["temporary_install_cleaned"] = not workspace.exists()
    except (OSError, ValueError):
        report["workspace_retained"] = True
        raise
