import json
from pathlib import Path
from typing import Any, cast

import pytest

from cryoopt.application.catalog_resources import load_project_catalogs
from cryoopt.catalogs.registry import CatalogRegistry
from cryoopt.contracts.project import SystemProject

ROOT = Path(__file__).parents[2]
PROJECT = ROOT / "examples/golden/gld_009/project.json"
CATALOG = ROOT / "examples/golden/gld_009/catalog.json"
CATALOG_HASH = (
    "sha256:26507617a76557bace0a619ec486c5395d56f07981233ac04c75595ba15aae2c"
)
RECORD_PATH = (
    "/scenarios/applicable-control/system/nodes/stage-4k/capacity/record"
)


def close(value: float) -> object:
    return pytest.approx(value, rel=1.0e-12, abs=1.0e-15)


def document() -> dict[str, Any]:
    return cast(dict[str, Any], json.loads(PROJECT.read_bytes()))


def registry() -> CatalogRegistry:
    project = SystemProject.model_validate_json(PROJECT.read_bytes(), strict=True)
    return load_project_catalogs(PROJECT, project)


def blocked_bytes() -> bytes:
    payload = document()
    scenarios = cast(list[dict[str, Any]], payload["scenarios"])
    system = cast(dict[str, Any], scenarios[0]["system"])
    nodes = cast(list[dict[str, Any]], system["nodes"])
    capacity = cast(dict[str, Any], nodes[1]["capacity"])
    record = cast(dict[str, Any], capacity["record"])
    record["record_id"] = "gld-009-quarantined-capacity"
    return json.dumps(payload, sort_keys=True, separators=(",", ":")).encode()


def capacity_records(project: SystemProject) -> tuple[object, ...]:
    return tuple(
        node.capacity.record
        for scenario in project.scenarios
        for node in scenario.system.nodes
        if node.capacity is not None
    )
