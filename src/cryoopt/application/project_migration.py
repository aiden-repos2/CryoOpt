"""Explicit, non-destructive conversion of version-one project intent."""

import json
from datetime import UTC, datetime

from cryoopt.contracts.metadata import MigrationRecord
from cryoopt.contracts.project import SystemProject
from cryoopt.contracts.project_v2 import SystemProjectV2


def convert_project_v1_to_v2(
    project: SystemProject, *, applied_at: datetime | None = None
) -> SystemProjectV2:
    """Create a new v2 object with all advanced studies disabled."""
    if project.schema_version != 1:
        raise ValueError("conversion requires an explicit version-one project")
    timestamp = applied_at or datetime.now(UTC)
    migration = MigrationRecord(
        from_version=1,
        to_version=2,
        migration_id="project-v1-to-v2",
        applied_at=timestamp,
    )
    source = project.model_dump(mode="json", exclude_none=True)
    source["schema_version"] = 2
    source["migration_history"] = [
        *source.get("migration_history", []),
        migration.model_dump(mode="json"),
    ]
    return SystemProjectV2.model_validate_json(json.dumps(source), strict=True)
