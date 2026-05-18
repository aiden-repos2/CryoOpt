"""Bounded project reads and explicit, conflict-checked atomic saves."""

from dataclasses import dataclass
from hashlib import sha256
from pathlib import Path

from cryoopt.application.validate_project import validate_project_bytes
from cryoopt.contracts.validation import ValidationReport, ValidationStatus
from cryoopt.gui.version_handling import VersionCheck, check_version
from cryoopt.io.project_json import (
    canonical_project_json,
    load_project_json,
    load_system_project,
    read_project_bytes,
    write_system_project,
)


@dataclass(frozen=True, slots=True)
class OpenedProject:
    path: str
    data: bytes
    source_hash: str
    version: VersionCheck


@dataclass(frozen=True, slots=True)
class SavedProject:
    path: str
    draft_data: bytes
    written_data: bytes
    source_hash: str


class SaveConflictError(ValueError):
    """A destination changed or replacement was not explicitly authorized."""


class SaveValidationError(ValueError):
    def __init__(self, report: ValidationReport) -> None:
        super().__init__(
            "Project cannot be saved as a validated project. Inspect diagnostics or "
            "use Save Draft. For Save As, referenced catalogs must exist beneath "
            "the new destination folder."
        )
        self.report = report


def content_hash(data: bytes) -> str:
    return "sha256:" + sha256(data).hexdigest()


def open_project(path: str | Path) -> OpenedProject:
    source = Path(path).absolute()
    data = read_project_bytes(source)
    document = load_project_json(data)
    return OpenedProject(str(source), data, content_hash(data), check_version(document))


def save_project(
    data: bytes,
    path: str | Path,
    *,
    expected_hash: str | None = None,
    overwrite: bool = False,
) -> SavedProject:
    destination = Path(path).absolute()
    _check_destination(destination, expected_hash, overwrite)
    report = validate_project_bytes(
        data, source_path=destination, source_name=destination.name
    )
    if report.status is not ValidationStatus.VALID:
        raise SaveValidationError(report)
    project = load_system_project(data)
    written = canonical_project_json(project)
    # Recheck after validation, which may spend time resolving local catalogs.
    _check_destination(destination, expected_hash, overwrite)
    write_system_project(destination, project)
    return SavedProject(str(destination), data, written, content_hash(written))


def _check_destination(path: Path, expected_hash: str | None, overwrite: bool) -> None:
    if path.is_symlink():
        raise SaveConflictError("Save to a regular file, not a symbolic link.")
    if path.exists():
        if not overwrite:
            raise SaveConflictError("Replacing this file requires explicit consent.")
        if expected_hash is None:
            raise SaveConflictError(
                "Inspect this destination before authorizing replacement."
            )
        if content_hash(read_project_bytes(path)) != expected_hash:
            raise SaveConflictError(
                "The file changed on disk. Reopen it or choose Save As."
            )
    elif expected_hash is not None:
        raise SaveConflictError(
            "The original file is missing. Choose Save As explicitly."
        )
