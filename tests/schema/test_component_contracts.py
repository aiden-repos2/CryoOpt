import json
from copy import deepcopy
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from pydantic import BaseModel, ValidationError
from tests.unit._typed_fixture import variant_document

from cryoopt.contracts.cables import CableAssembly, InlineCableRecord
from cryoopt.contracts.capacity import TabulatedCapacity
from cryoopt.contracts.catalog import CatalogManifestReference
from cryoopt.contracts.heat_sources import DcI2RSource, FixedHeatSource
from cryoopt.contracts.material_records import TabulatedConductivity
from cryoopt.contracts.metadata import MigrationRecord, ProjectMetadata
from cryoopt.contracts.project import SystemProject
from cryoopt.contracts.system import SystemDefinition
from cryoopt.contracts.thermal_nodes import NodeRole, ThermalNode
from cryoopt.validation_limits import (
    MAX_COMPONENTS_PER_SCENARIO,
    MAX_CURVE_POINTS,
    MAX_NODES_PER_SCENARIO,
)


def _from_json[ModelT: BaseModel](model: type[ModelT], data: object) -> ModelT:
    return model.model_validate_json(json.dumps(data))


def _quantity(value: float, unit: str) -> dict[str, object]:
    return {"value": value, "unit": unit}


def _material() -> dict[str, Any]:
    return {
        "source_kind": "inline",
        "record_id": "test-material",
        "record_version": "1.0.0",
        "origin_note": "Synthetic contract test.",
        "source_conditions": ["synthetic test condition"],
        "subject": "Test material",
        "conductivity_model": {
            "model_kind": "constant",
            "conductivity": _quantity(0.1, "W/(m*K)"),
            "temperature_domain": {
                "minimum": _quantity(1.0, "K"),
                "maximum": _quantity(300.0, "K"),
            },
        },
    }


def _cable_record(**updates: object) -> InlineCableRecord:
    data: dict[str, Any] = {
        "record_id": "test-cable",
        "record_version": "1.0.0",
        "origin_note": "Synthetic contract test.",
        "source_conditions": ["synthetic test condition"],
        "subject": "Test cable",
        "constituents": [
            {
                "constituent_id": "center",
                "cross_section": _quantity(1.0, "mm^2"),
                "material": _material(),
            }
        ],
    }
    data.update(updates)
    return _from_json(InlineCableRecord, data)


@pytest.mark.parametrize(
    "resource_path",
    ["../outside.json", "C:/outside.json", r"C:\outside.json", "//server/share"],
)
def test_catalog_paths_cannot_escape_project_boundary(resource_path: str) -> None:
    with pytest.raises(ValidationError, match="project boundary"):
        _from_json(
            CatalogManifestReference,
            {
                "catalog_id": "materials",
                "catalog_version": "1.0.0",
                "content_hash": "sha256:" + "0" * 64,
                "source_kind": "project_relative",
                "resource_path": resource_path,
                "expected_evidence_status": "not_assessed",
                "expected_licensing_status": "user_supplied",
            },
        )


def test_tabulated_records_require_ordered_physical_knots() -> None:
    with pytest.raises(ValidationError, match="temperatures must increase"):
        _from_json(
            TabulatedCapacity,
            {
                "knots": [
                    {"temperature": _quantity(4.0, "K"), "capacity": _quantity(1, "W")},
                    {"temperature": _quantity(3.0, "K"), "capacity": _quantity(2, "W")},
                ]
            },
        )
    with pytest.raises(ValidationError, match="must be positive"):
        _from_json(
            TabulatedConductivity,
            {
                "knots": [
                    {
                        "temperature": _quantity(1.0, "K"),
                        "conductivity": _quantity(0.1, "W/(m*K)"),
                    },
                    {
                        "temperature": _quantity(2.0, "K"),
                        "conductivity": _quantity(0.0, "W/(m*K)"),
                    },
                ]
            },
        )


def test_cable_contract_validates_metrics_constituents_and_anchor_order() -> None:
    with pytest.raises(ValidationError, match="attenuation rate"):
        _cable_record(attenuation_rate=_quantity(-1.0, "dB/m"))
    with pytest.raises(ValidationError, match="source conditions"):
        _cable_record(attenuation_rate=_quantity(1.0, "dB/m"))

    duplicate = _material()
    with pytest.raises(ValidationError, match="constituent IDs"):
        _cable_record(
            constituents=[
                {
                    "constituent_id": "center",
                    "cross_section": _quantity(1.0, "mm^2"),
                    "material": duplicate,
                },
                {
                    "constituent_id": "center",
                    "cross_section": _quantity(2.0, "mm^2"),
                    "material": duplicate,
                },
            ]
        )

    with pytest.raises(ValidationError, match="positions must increase"):
        _from_json(
            CableAssembly,
            {
                "cable_id": "cable-1",
                "count": 1,
                "construction": _cable_record().model_dump(mode="json"),
                "anchors": [
                    {
                        "node_id": "ambient",
                        "path_position": _quantity(0.0, "m"),
                    },
                    {
                        "node_id": "stage-4k",
                        "path_position": _quantity(0.0, "m"),
                    },
                ],
            },
        )


def test_heat_sources_reject_invalid_power_and_deposition() -> None:
    with pytest.raises(ValidationError, match="cannot be negative"):
        _from_json(
            FixedHeatSource,
            {
                "source_id": "load-1",
                "receiving_stage_id": "stage-4k",
                "power": _quantity(-1.0, "W"),
                "category": "payload",
                "origin_kind": "engineering_assumption",
                "source_note": "Synthetic contract test.",
            },
        )

    with pytest.raises(ValidationError, match="Extra inputs are not permitted"):
        _from_json(
            DcI2RSource,
            {
                "source_id": "wire-2",
                "deposition": [{"stage_id": "stage-4k", "fraction": 1.0}],
                "origin_kind": "engineering_assumption",
                "source_note": "Synthetic contract test.",
                "current": _quantity(1.0, "A"),
                "resistance": _quantity(1.0, "ohm"),
                "voltage": _quantity(1.0, "V"),
                "duty_factor": 1.0,
            },
        )
    with pytest.raises(ValidationError, match="sum to one"):
        _from_json(
            DcI2RSource,
            {
                "source_id": "wire-1",
                "deposition": [{"stage_id": "stage-4k", "fraction": 0.9}],
                "origin_kind": "engineering_assumption",
                "source_note": "Synthetic contract test.",
                "current": _quantity(1.0, "A"),
                "resistance": _quantity(1.0, "ohm"),
                "duty_factor": 1.0,
            },
        )


def test_duplicate_two_surface_radiation_exchange_is_rejected(
    reference_bytes: bytes,
) -> None:
    document = variant_document(reference_bytes)
    paths = document["scenarios"][0]["system"]["thermal_paths"]
    duplicate = deepcopy(paths[-1])
    duplicate["path_id"] = "radiation-2"
    paths.append(duplicate)

    with pytest.raises(ValidationError, match="declared twice"):
        SystemProject.model_validate_json(json.dumps(document))


def test_radiation_surface_cannot_enter_multiple_pairwise_exchanges(
    reference_bytes: bytes,
) -> None:
    document = variant_document(reference_bytes)
    paths = document["scenarios"][0]["system"]["thermal_paths"]
    duplicate = deepcopy(paths[-1])
    duplicate["path_id"] = "radiation-2"
    duplicate["enclosure_id"] = "shield-2"
    paths.append(duplicate)

    with pytest.raises(ValidationError, match="radiation surfaces declared twice"):
        SystemProject.model_validate_json(json.dumps(document))


def test_metadata_and_migrations_require_ordered_utc_time() -> None:
    start = datetime(2026, 1, 2, tzinfo=UTC)
    with pytest.raises(ValidationError, match="cannot precede"):
        ProjectMetadata(
            title="Test",
            created_at=start,
            modified_at=start - timedelta(1),
        )
    with pytest.raises(ValidationError, match="sequential"):
        MigrationRecord(
            from_version=1,
            to_version=3,
            migration_id="migration-1-3",
            applied_at=start,
        )


def test_system_and_curve_resource_limits_are_enforced() -> None:
    boundary = _from_json(
        ThermalNode,
        {
            "node_id": "ambient",
            "name": "Ambient",
            "role": NodeRole.BOUNDARY_RESERVOIR,
            "temperature": {"value": 300.0, "unit": "K"},
        }
    )
    stage = _from_json(
        ThermalNode,
        {
            "node_id": "stage",
            "name": "Stage",
            "role": NodeRole.REFRIGERATED_STAGE,
            "temperature": {"value": 4.0, "unit": "K"},
        }
    )
    source = _from_json(
        FixedHeatSource,
        {
            "source_id": "load",
            "receiving_stage_id": "stage",
            "power": {"value": 0.0, "unit": "W"},
            "category": "payload",
            "origin_kind": "engineering_assumption",
            "source_note": "Synthetic contract test.",
        }
    )

    with pytest.raises(ValidationError):
        SystemDefinition(nodes=(boundary,) * MAX_NODES_PER_SCENARIO + (stage,))
    with pytest.raises(ValidationError, match="component limit"):
        SystemDefinition(
            nodes=(boundary, stage),
            heat_sources=(source,) * (MAX_COMPONENTS_PER_SCENARIO + 1),
        )
    knots = [
        {
            "temperature": _quantity(float(index + 1), "K"),
            "capacity": _quantity(1.0, "W"),
        }
        for index in range(MAX_CURVE_POINTS + 1)
    ]
    with pytest.raises(ValidationError):
        _from_json(TabulatedCapacity, {"knots": knots})
