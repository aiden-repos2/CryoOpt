"""Access to complete reference projects shipped with CryoOpt."""

from importlib.resources import files
from typing import Literal

from cryoopt.contracts.project import SystemProject
from cryoopt.io.project_json import load_system_project

type ReferenceProjectId = Literal["first-slice", "wiring", "wiring-comparison"]

_RESOURCE_NAMES: dict[ReferenceProjectId, str] = {
    "first-slice": "reference_project.v1.json",
    "wiring-comparison": "wiring_example.v2.json",
}
REFERENCE_PROJECT_IDS: tuple[ReferenceProjectId, ...] = tuple(_RESOURCE_NAMES)


def reference_project_bytes(reference_id: ReferenceProjectId = "first-slice") -> bytes:
    """Return the exact persisted bytes of a packaged reference project."""
    if reference_id == "wiring":
        reference_id = "wiring-comparison"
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
