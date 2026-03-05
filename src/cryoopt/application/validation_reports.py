"""Validation-report identity, environment, and integrity construction."""

import hashlib
import json
import platform
import sys
import uuid
from datetime import UTC, datetime

from cryoopt.contracts.diagnostics import Diagnostic, highest_severity
from cryoopt.contracts.project import SystemProject
from cryoopt.contracts.validation import (
    ValidationEnvironment,
    ValidationReport,
    ValidationStatus,
)
from cryoopt.version import FINGERPRINT_POLICY, __version__

_EMPTY_HASH = "sha256:" + "0" * 64


def build_validation_report(
    *,
    source_name: str,
    status: ValidationStatus,
    source_hash: str | None = None,
    diagnostics: tuple[Diagnostic, ...] = (),
    project_snapshot: SystemProject | None = None,
    project_id: str | None = None,
    project_schema_version: int | None = None,
    fingerprint: str | None = None,
) -> ValidationReport:
    if project_snapshot is not None:
        project_id = project_snapshot.project_id
        project_schema_version = project_snapshot.schema_version
    report = ValidationReport(
        report_id=f"vr-{uuid.uuid4().hex}",
        created_at_utc=datetime.now(UTC),
        source_name=source_name[:1000],
        source_artifact_hash=source_hash,
        project_id=project_id,
        project_schema_version=project_schema_version,
        status=status,
        diagnostics=diagnostics,
        highest_severity=highest_severity(diagnostics),
        source_project_snapshot=project_snapshot,
        input_fingerprint=fingerprint,
        fingerprint_policy=FINGERPRINT_POLICY if fingerprint else None,
        environment=_environment(),
        artifact_hash=_EMPTY_HASH,
    )
    payload = report.model_dump(
        mode="json", exclude={"artifact_hash"}, exclude_none=True
    )
    encoded = json.dumps(
        payload, ensure_ascii=False, sort_keys=True, separators=(",", ":")
    ).encode()
    return report.model_copy(update={"artifact_hash": hash_bytes(encoded)})


def hash_bytes(data: bytes) -> str:
    return f"sha256:{hashlib.sha256(data).hexdigest()}"


def _environment() -> ValidationEnvironment:
    return ValidationEnvironment(
        cryoopt_version=__version__,
        python_version=sys.version.split()[0],
        platform=platform.system().lower(),
    )
