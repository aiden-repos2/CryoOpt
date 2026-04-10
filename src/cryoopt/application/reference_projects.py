"""Access to complete reference projects shipped with CryoOpt."""

from importlib.resources import files
from typing import Literal

from cryoopt.contracts.project import SystemProject
from cryoopt.io.project_json import load_system_project

type ReferenceProjectId = Literal["first-slice"]

REFERENCE_PROJECT_IDS: tuple[ReferenceProjectId, ...] = ("first-slice",)
_RESOURCE_NAMES: dict[ReferenceProjectId, str] = {
    "first-slice": "reference_project.v1.json",
}


def reference_project_bytes(reference_id: ReferenceProjectId = "first-slice") -> bytes:
    """Return the exact persisted bytes of a packaged reference project."""
    resource = files("cryoopt").joinpath("resources", _RESOURCE_NAMES[reference_id])
    return resource.read_bytes()


def load_reference_project(
    reference_id: ReferenceProjectId = "first-slice",
) -> SystemProject:
    return load_system_project(reference_project_bytes(reference_id))


__all__ = [
    "REFERENCE_PROJECT_IDS",
    "ReferenceProjectId",
    "load_reference_project",
    "reference_project_bytes",
]
