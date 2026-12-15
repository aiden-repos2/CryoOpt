import json
from copy import deepcopy
from typing import Any

import pytest

from cryoopt.constants import PHYSICAL_CONSTANTS_VERSION_V2
from cryoopt.contracts.project import SystemProject
from cryoopt.contracts.project_v2 import SystemProjectV2
from cryoopt.io.fingerprints import input_fingerprint
from cryoopt.io.run_fingerprints import scientific_payload_fingerprint
from cryoopt.normalization.project import (
    canonical_json_value,
    normalize_authored_project,
    normalize_scenario_snapshot,
)


def _dataset(kind: str, *, alternative_units: bool) -> dict[str, Any]:
    scale = 1000.0 if alternative_units else 1.0
    power_unit = "mW" if alternative_units else "W"
    temperature_unit = "mK" if alternative_units else "K"
    common = {
        "kind": kind,
        "dataset_id": "response-a",
        "dataset_version": "1.0.0",
        "installation_id": "installation-a",
        "operating_configuration_id": "configuration-a",
        "operating_state_id": "state-a",
        "target_stage_id": "stage-4k",
        "load_reference": "applied_incremental",
        "load_zero_reference": "Heaters off at the stated operating state.",
        "temperature_unit": temperature_unit,
        "source_note": "Synthetic data for normalization testing.",
        "held_constant_conditions": ["same mixture flow", "same pulse tubes"],
    }
    if kind == "plate":
        return {
            **common,
            "q50_unit": power_unit,
            "q4_unit": power_unit,
            "domain": {
                "q50_min": 0.0,
                "q50_max": 2.0 * scale,
                "q4_min": 0.0,
                "q4_max": 1.0 * scale,
            },
            "points": [
                {
                    "point_id": f"p{index}",
                    "role": "holdout" if index == 2 else "calibration",
                    "q50": q50 * scale,
                    "q4": q4 * scale,
                    "temperature": temperature * scale,
                }
                for index, (q50, q4, temperature) in enumerate(
                    ((0.0, 0.0, 4.0), (1.0, 0.5, 4.1), (1.5, 0.5, 4.2))
                )
            ],
        }
    return {
        **common,
        "power_unit": power_unit,
        "domain": {"power_min": 0.0, "power_max": 2.0 * scale},
        "points": [
            {
                "point_id": f"p{index}",
                "role": "holdout" if index == 2 else "calibration",
                "applied_power": power * scale,
                "temperature": temperature * scale,
            }
            for index, (power, temperature) in enumerate(
                ((0.0, 4.0), (1.0, 4.1), (1.5, 4.2))
            )
        ],
    }


def _project(
    reference_bytes: bytes, kind: str, *, alternative_units: bool
) -> SystemProjectV2:
    document: dict[str, Any] = json.loads(reference_bytes)
    document["schema_version"] = 2
    document["response_datasets"] = [
        _dataset(kind, alternative_units=alternative_units)
    ]
    scenario = document["scenarios"][0]
    scenario.update(
        installation_id="installation-a",
        operating_configuration_id="configuration-a",
        operating_state_id="state-a",
        study={
            "fit": {
                "dataset_id": "response-a",
                "candidate_families": [
                    "plate_additive" if kind == "plate" else "mxc_affine"
                ],
            }
        },
    )
    policy = document["model_policy"]
    policy["physical_constants_version"] = PHYSICAL_CONSTANTS_VERSION_V2
    policy["model_versions"]["SM-FIT-001"] = "1.0.0"
    return SystemProjectV2.model_validate_json(json.dumps(document), strict=True)


@pytest.mark.parametrize("kind", ["plate", "mxc"])
def test_dataset_unit_equivalence_in_project_and_selected_scenario(
    reference_bytes: bytes, kind: str
) -> None:
    si = _project(reference_bytes, kind, alternative_units=False)
    alternate = _project(reference_bytes, kind, alternative_units=True)
    project_si = normalize_authored_project(si)
    project_alternate = normalize_authored_project(alternate)
    assert project_si.scientific_content == project_alternate.scientific_content
    assert input_fingerprint(project_si) == input_fingerprint(project_alternate)
    scenario_si = normalize_scenario_snapshot(si, si, "baseline")
    scenario_alternate = normalize_scenario_snapshot(alternate, alternate, "baseline")
    assert scenario_si.scientific_content == scenario_alternate.scientific_content
    assert scientific_payload_fingerprint(
        canonical_json_value(scenario_si.scientific_content)
    ) == scientific_payload_fingerprint(
        canonical_json_value(scenario_alternate.scientific_content)
    )
    snapshot = canonical_json_value(scenario_si.scientific_content)
    assert isinstance(snapshot, dict)
    dataset = snapshot["response_dataset"]
    assert isinstance(dataset, dict)
    points = dataset["points"]
    assert isinstance(points, list) and isinstance(points[2], dict)
    assert dataset["temperature_unit"] == "K"
    assert points[2]["temperature"] == 4.2


def test_dataset_point_value_and_role_affect_identity(reference_bytes: bytes) -> None:
    project = _project(reference_bytes, "mxc", alternative_units=False)
    document = project.model_dump(mode="json")
    original = input_fingerprint(normalize_authored_project(project))
    changed_value = deepcopy(document)
    changed_value["response_datasets"][0]["points"][2]["temperature"] = 4.3
    changed_role = deepcopy(document)
    changed_role["response_datasets"][0]["points"][2]["role"] = "calibration"
    for changed in (changed_value, changed_role):
        parsed = SystemProjectV2.model_validate_json(json.dumps(changed), strict=True)
        assert input_fingerprint(normalize_authored_project(parsed)) != original


def test_point_order_and_source_note_do_not_change_science(
    reference_bytes: bytes,
) -> None:
    project = _project(reference_bytes, "plate", alternative_units=False)
    document = project.model_dump(mode="json")
    original = input_fingerprint(normalize_authored_project(project))
    document["response_datasets"][0]["points"].reverse()
    document["response_datasets"][0]["source_note"] = "Same data, revised citation."
    parsed = SystemProjectV2.model_validate_json(json.dumps(document), strict=True)
    assert input_fingerprint(normalize_authored_project(parsed)) == original


def test_v1_reference_project_fingerprint_is_unchanged(reference_bytes: bytes) -> None:
    project = SystemProject.model_validate_json(reference_bytes, strict=True)
    assert input_fingerprint(normalize_authored_project(project)) == (
        "sha256:5e1a7410abcbcca0e142fe210f4e236d1b29c26a7b634a760588b5474b5bea29"
    )
