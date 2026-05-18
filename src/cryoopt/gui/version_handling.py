"""Explicit support for the one published project format; no guessed migrations."""

from dataclasses import dataclass
from typing import Literal

from cryoopt.json_types import JsonValue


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
    if version != 1:
        return VersionCheck(
            "unsupported",
            f"Project schema {version} is not supported. Only schema 1 is published; "
            "no conversion will be attempted. The original file is unchanged.",
        )
    return VersionCheck("current", "Project schema 1; no migration is required.")
