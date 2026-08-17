"""Parse project inputs and record their fingerprint before normalization."""

from dataclasses import dataclass
from pathlib import Path

from pydantic import ValidationError

from cryoopt.application.project_failures import (
    file_failure,
    json_failure,
    schema_failure,
    unit_failure,
    unsupported_schema_failure,
)
from cryoopt.application.validation_reports import hash_bytes
from cryoopt.contracts.project import SystemProject
from cryoopt.contracts.project_v2 import SystemProjectV2
from cryoopt.contracts.validation import ValidationReport
from cryoopt.domain.project import NormalizedProject
from cryoopt.io.fingerprints import input_fingerprint
from cryoopt.io.project_json import (
    ProjectJsonError,
    load_project_json,
    read_project_bytes,
)
from cryoopt.normalization.project import normalize_authored_project
from cryoopt.units import UnitConversionError
from cryoopt.validation_limits import MAX_PROJECT_BYTES


@dataclass(frozen=True, slots=True)
class ParsedProject:
    source_name: str
    source_checksum: str
    source_project: SystemProject
    normalized_project: NormalizedProject
    project_fingerprint: str
    source_path: Path | None = None


type ProjectParseOutcome = ParsedProject | ValidationReport


def parse_project_file(path: str | Path) -> ProjectParseOutcome:
    source_path = Path(path)
    source_name = source_path.name or "project.json"
    try:
        data = read_project_bytes(source_path)
    except ProjectJsonError as exc:
        return json_failure(exc, source_name)
    except OSError as exc:
        return file_failure(exc, source_name)
    return parse_project_bytes(data, source_name=source_name, source_path=source_path)


def parse_project_bytes(
    data: bytes,
    *,
    source_name: str = "project.json",
    source_path: Path | None = None,
) -> ProjectParseOutcome:
    if len(data) > MAX_PROJECT_BYTES:
        return json_failure(
            ProjectJsonError(f"project exceeds {MAX_PROJECT_BYTES} bytes"),
            source_name,
        )
    source_hash = hash_bytes(data)
    try:
        raw = load_project_json(data)
    except ProjectJsonError as exc:
        return json_failure(exc, source_name, source_hash)
    unsupported = unsupported_schema_failure(raw, source_name, source_hash)
    if unsupported is not None:
        return unsupported
    try:
        contract = SystemProject if raw["schema_version"] == 1 else SystemProjectV2
        project = contract.model_validate_json(data, strict=True)
    except ValidationError as exc:
        return schema_failure(exc, source_name, source_hash)
    except UnitConversionError as exc:
        return unit_failure(exc, source_name, source_hash)
    normalized = normalize_authored_project(project)
    return ParsedProject(
        source_name=source_name,
        source_checksum=source_hash,
        source_project=project,
        normalized_project=normalized,
        project_fingerprint=input_fingerprint(normalized),
        source_path=source_path,
    )


__all__ = [
    "ParsedProject",
    "ProjectParseOutcome",
    "parse_project_bytes",
    "parse_project_file",
]
