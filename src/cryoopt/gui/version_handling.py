"""Identify published project formats without implicit conversion."""

from dataclasses import dataclass
from typing import Literal

from cryoopt.json_types import JsonValue
from cryoopt.version import SUPPORTED_PROJECT_SCHEMA_VERSIONS


@dataclass(frozen=True, slots=True)
class VersionCheck:
    status: Literal["current", "missing", "malformed", "unsupported"]
    message: str

    @property
    def supported(self) -> bool:
        return self.status == "current"


def check_version(document: dict[str, JsonValue]) -> VersionCheck:
    if "schema_version" not in document:
        return VersionCheck("missing", "This file has no explicit schema_version.")
    version = document["schema_version"]
    if type(version) is not int or version < 1:
        return VersionCheck("malformed", "schema_version must be a positive integer.")
    if version not in SUPPORTED_PROJECT_SCHEMA_VERSIONS:
        return VersionCheck(
            "unsupported",
            f"Project schema {version} is not supported. Supported schemas: "
            f"{', '.join(map(str, SUPPORTED_PROJECT_SCHEMA_VERSIONS))}; "
            "no conversion will be attempted. The original file is unchanged.",
        )
    return VersionCheck(
        "current", f"Project schema {version}; no migration is required."
    )
