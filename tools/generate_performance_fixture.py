"""Generate the canonical 10-stage, 200-path performance project."""

import json
from pathlib import Path
from typing import Any

ROOT = Path(__file__).parents[1]
DESTINATION = ROOT / "examples/performance/reference_10_stage_200_paths/project.json"
TEMPERATURES_K = (100.0, 50.0, 20.0, 10.0, 4.0, 1.0, 0.3, 0.1, 0.05, 0.02)
PATHS_PER_STAGE = 20


def performance_project_document() -> dict[str, Any]:
    stages = tuple(
        _stage(index, temperature)
        for index, temperature in enumerate(TEMPERATURES_K, start=1)
    )
    paths = tuple(
        _support(stage_index, path_index)
        for stage_index, _ in enumerate(TEMPERATURES_K, start=1)
        for path_index in range(1, PATHS_PER_STAGE + 1)
    )
    return {
        "schema_version": 1,
        "project_id": "performance-10-stage-200-path",
        "metadata": {
            "title": "Synthetic 10-stage, 200-path performance reference",
            "description": "Ten stages and 200 heat paths.",
            "authors": [],
            "tags": ["performance", "synthetic"],
            "source_note": "Deterministically generated; no physical claim is made.",
        },
        "catalog_manifests": [],
        "scenarios": [
            {
                "scenario_id": "reference-200-paths",
                "name": "Reference 200-path calculation",
                "description": "Ten stages with twenty direct supports per stage.",
                "system": {
                    "nodes": [
                        {
                            "node_id": "ambient",
                            "name": "Ambient boundary",
                            "role": "boundary_reservoir",
                            "temperature": {"value": 300.0, "unit": "K"},
                        },
                        *stages,
                    ],
                    "thermal_paths": list(paths),
                    "cable_assemblies": [],
                    "heat_sources": [],
                },
                "analysis_settings": {
                    "reserve_threshold": 0.15,
                    "stage_reserve_overrides": {},
                },
                "assumption_notes": [
                    "Synthetic constant properties for timing only.",
                    "No physical performance claim is made.",
                ],
                "extensions": {},
            }
        ],
        "model_policy": {
            "numerical_policy": {"policy_id": "NUM-001", "version": 1},
            "physical_constants_version": "0.1.0-draft.1",
            "model_versions": {
                "SM-BAL-001": "1.0.0",
                "SM-CAP-001": "1.0.0",
                "SM-CND-001": "1.0.0",
                "SM-NET-001": "1.0.0",
            },
        },
        "migration_history": [],
        "display_preferences": {},
        "extensions": {},
    }


def performance_project_json() -> bytes:
    return (
        json.dumps(
            performance_project_document(),
            indent=2,
            ensure_ascii=False,
            sort_keys=True,
        )
        + "\n"
    ).encode()


def _stage(index: int, temperature_k: float) -> dict[str, Any]:
    stage_id = f"stage-{index:02d}"
    return {
        "node_id": stage_id,
        "name": f"Synthetic stage {index:02d}",
        "role": "refrigerated_stage",
        "temperature": {"value": temperature_k, "unit": "K"},
        "capacity": {
            "model_id": "SM-CAP-001",
            "model_version": "1.0.0",
            "operating_configuration_id": f"performance-config-{index:02d}",
            "record": {
                "source_kind": "inline",
                "record_id": f"performance-capacity-{index:02d}",
                "record_version": "1.0.0",
                "origin_note": "Synthetic constant capacity for timing only.",
                "source_conditions": ["performance fixture only"],
                "capacity_basis": "total_heat_lift",
                "baseline_configuration_id": f"performance-config-{index:02d}",
                "held_constant_conditions": ["independent synthetic capacity"],
                "capacity_model": {
                    "model_kind": "constant",
                    "capacity": {"value": 1.0, "unit": "W"},
                    "temperature_domain": {
                        "minimum": {"value": temperature_k * 0.75, "unit": "K"},
                        "maximum": {"value": temperature_k * 1.25, "unit": "K"},
                    },
                },
            },
            "contribution_accounting": {},
        },
    }


def _support(
    stage_index: int,
    path_index: int,
) -> dict[str, Any]:
    serial = ((stage_index - 1) * PATHS_PER_STAGE) + path_index
    return {
        "kind": "conductive_support",
        "path_id": f"support-{serial:03d}",
        "node_a": "ambient",
        "node_b": f"stage-{stage_index:02d}",
        "model_id": "SM-CND-001",
        "model_version": "1.0.0",
        "count": 1,
        "length": {"value": 1.0, "unit": "m"},
        "area": {"value": 1e-10, "unit": "m^2"},
        "material": {
            "source_kind": "inline",
            "record_id": "performance-constant-k",
            "record_version": "1.0.0",
            "origin_note": "Synthetic constant conductivity for timing only.",
            "source_conditions": ["performance fixture only"],
            "subject": "Synthetic performance material",
            "material_grade": "not a real material",
            "conductivity_model": {
                "model_kind": "constant",
                "conductivity": {"value": 1e-4, "unit": "W/(m*K)"},
                "temperature_domain": {
                    "minimum": {"value": 0.02, "unit": "K"},
                    "maximum": {"value": 300.0, "unit": "K"},
                },
            },
        },
    }


def main() -> None:
    DESTINATION.write_bytes(performance_project_json())


if __name__ == "__main__":
    main()
