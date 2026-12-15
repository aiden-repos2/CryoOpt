import json
from collections.abc import Callable
from copy import deepcopy
from typing import Any

import pytest
from pydantic import ValidationError

from cryoopt.constants import PHYSICAL_CONSTANTS_VERSION_V2
from cryoopt.contracts.project import SystemProject
from cryoopt.contracts.project_v2 import SystemProjectV2
from cryoopt.contracts.study_requests import OperatingCase


def _v2(reference_bytes: bytes) -> dict[str, Any]:
    document: dict[str, Any] = json.loads(reference_bytes)
    document["schema_version"] = 2
    return document


def _validate(document: dict[str, Any]) -> SystemProjectV2:
    return SystemProjectV2.model_validate_json(json.dumps(document), strict=True)


def _plate_dataset() -> dict[str, Any]:
    return {
        "kind": "plate",
        "dataset_id": "plate-measurements",
        "dataset_version": "1.0.0",
        "installation_id": "installation-a",
        "operating_configuration_id": "configuration-a",
        "operating_state_id": "state-a",
        "target_stage_id": "stage-4k",
        "load_reference": "applied_incremental",
        "load_zero_reference": "Heaters off at the stated operating state.",
        "temperature_unit": "K",
        "q50_unit": "W",
        "q4_unit": "W",
        "source_note": "Synthetic contract fixture.",
        "held_constant_conditions": ["same installed cold hardware"],
        "domain": {
            "q50_min": 0.0,
            "q50_max": 2.0,
            "q4_min": 0.0,
            "q4_max": 1.0,
        },
        "points": [
            {
                "point_id": "p0",
                "role": "calibration",
                "q50": 0.0,
                "q4": 0.0,
                "temperature": 4.0,
            },
            {
                "point_id": "p1",
                "role": "calibration",
                "q50": 1.0,
                "q4": 0.5,
                "temperature": 4.1,
            },
            {
                "point_id": "p2",
                "role": "holdout",
                "q50": 1.5,
                "q4": 0.5,
                "temperature": 4.2,
            },
        ],
    }


def _with_fit(reference_bytes: bytes) -> dict[str, Any]:
    document = _v2(reference_bytes)
    document["response_datasets"] = [_plate_dataset()]
    scenario = document["scenarios"][0]
    scenario.update(
        installation_id="installation-a",
        operating_configuration_id="configuration-a",
        operating_state_id="state-a",
        study={
            "fit": {
                "dataset_id": "plate-measurements",
                "candidate_families": [
                    "plate_isolated_50",
                    "plate_isolated_4",
                    "plate_additive",
                ],
                "criterion": {
                    "intended_use": "Predict this plate over the measured load domain.",
                    "metric": "rmse",
                    "tolerance": {"value": 0.01, "unit": "K"},
                    "declared_before_evaluation": True,
                    "source_note": "Synthetic predeclared criterion.",
                },
            }
        },
    )
    document["model_policy"]["model_versions"]["SM-FIT-001"] = "1.0.0"
    document["model_policy"]["physical_constants_version"] = (
        PHYSICAL_CONSTANTS_VERSION_V2
    )
    return document


def test_v2_without_studies_preserves_v1_scientific_intent(
    reference_bytes: bytes,
) -> None:
    v1 = SystemProject.model_validate_json(reference_bytes, strict=True)
    v2 = _validate(_v2(reference_bytes))
    assert v2.schema_version == 2
    assert v2.scenarios[0].study is None
    assert v2.scenarios[0].system == v1.scenarios[0].system
    assert dict(v2.model_policy.model_versions) == dict(v1.model_policy.model_versions)
    with pytest.raises(ValidationError):
        SystemProject.model_validate_json(v2.model_dump_json(), strict=True)


def test_fit_dataset_links_and_model_pin_are_typed(reference_bytes: bytes) -> None:
    document = _with_fit(reference_bytes)
    project = _validate(document)
    study = project.scenarios[0].study
    assert study is not None and study.fit is not None
    assert study.fit.dataset_id == "plate-measurements"
    assert project.response_datasets[0].points[-1].role == "holdout"
    assert study.fit.criterion is not None
    assert study.fit.criterion.declared_before_evaluation
    assert project.model_json_schema()["properties"]["schema_version"]["const"] == 2


@pytest.mark.parametrize(
    "change",
    [
        lambda p: p["response_datasets"].append(deepcopy(p["response_datasets"][0])),
        lambda p: p["scenarios"][0].update(operating_state_id="other-state"),
        lambda p: p["scenarios"][0]["study"]["fit"].update(dataset_id="missing"),
        lambda p: p["scenarios"][0]["study"]["fit"].update(
            candidate_families=["mxc_sqrt"]
        ),
        lambda p: p["scenarios"][0]["study"]["fit"].update(
            candidate_families=["plate_isolated_affine"]
        ),
        lambda p: p["model_policy"]["model_versions"].update({"SM-FIT-001": "2.0.0"}),
        lambda p: p["model_policy"].update(physical_constants_version="0.1.0-draft.1"),
        lambda p: p["response_datasets"][0]["points"][1].update(point_id="p0"),
        lambda p: p["response_datasets"][0]["points"][1].update(q50=3.0),
        lambda p: p["scenarios"][0]["study"].update(thermalization_intervals={}),
    ],
)
def test_invalid_fit_or_deferred_fields_are_rejected(
    reference_bytes: bytes, change: Callable[[dict[str, Any]], object]
) -> None:
    document = _with_fit(reference_bytes)
    change(document)
    with pytest.raises(ValidationError):
        _validate(document)


def test_component_model_versions_must_agree_across_scenarios(
    reference_bytes: bytes,
) -> None:
    document = _v2(reference_bytes)
    second = deepcopy(document["scenarios"][0])
    second["scenario_id"] = "second"
    second["system"]["thermal_paths"][0]["model_version"] = "2.0.0"
    document["scenarios"].append(second)
    with pytest.raises(ValidationError, match="different versions"):
        _validate(document)


def test_device_temperature_and_case_requirements(reference_bytes: bytes) -> None:
    document = _v2(reference_bytes)
    document["scenarios"][0]["study"] = {
        "device": {
            "qubit": {
                "stage_id": "stage-4k",
                "frequency": {"value": 5.0, "unit": "GHz"},
                "temperature": {
                    "kind": "offset_floor",
                    "offset": {"value": 5.0, "unit": "mK"},
                    "floor": {"value": 15.0, "unit": "mK"},
                },
                "max_excited_population": 0.01,
            },
            "readout": {
                "stage_id": "stage-4k",
                "frequency": {"value": 6.0, "unit": "GHz"},
                "temperature": {
                    "kind": "measured",
                    "temperature": {"value": 20.0, "unit": "mK"},
                    "source_note": "Measured separately.",
                },
            },
        }
    }
    document["scenarios"][0]["operating_case"] = {
        "case_id": "readout-busy",
        "workload_id": "two-channel-study",
        "kind": "adverse",
        "required_for_design": True,
        "required_channels": [{"channel_kind": "readout", "count": 2}],
        "required_stage_ids": ["stage-4k"],
        "required_study_constraints": ["qubit_population"],
    }
    document["model_policy"]["model_versions"]["SM-QUB-001"] = "1.0.0"
    document["model_policy"]["physical_constants_version"] = (
        PHYSICAL_CONSTANTS_VERSION_V2
    )
    project = _validate(document)
    case, study = project.scenarios[0].operating_case, project.scenarios[0].study
    assert case is not None
    assert case.workload_id == "two-channel-study"
    assert study is not None and study.device is not None
    assert study.device.qubit is not None
    assert study.device.qubit.max_excited_population == 0.01
    document["scenarios"][0]["study"]["device"]["qubit"]["temperature"]["offset"][
        "unit"
    ] = "m"
    with pytest.raises(ValidationError):
        _validate(document)


def test_operating_case_cannot_double_count_cable_assemblies() -> None:
    with pytest.raises(ValidationError, match="multiple channel kinds"):
        OperatingCase.model_validate_json(
            json.dumps(
                {
                    "case_id": "shared-cable-case",
                    "workload_id": "synthetic-workload",
                    "kind": "nominal",
                    "required_for_design": True,
                    "required_channels": [
                        {
                            "channel_kind": "drive",
                            "count": 8,
                            "cable_assembly_ids": ["shared-assembly"],
                        },
                        {
                            "channel_kind": "readout",
                            "count": 8,
                            "cable_assembly_ids": ["shared-assembly"],
                        },
                    ],
                }
            )
        )


def test_all_optional_request_types_and_exact_policy(reference_bytes: bytes) -> None:
    document = _v2(reference_bytes)
    document["scenarios"][0]["study"] = {
        "circulation": {
            "mxc_stage_id": "stage-4k",
            "model_kind": "full_95_11",
            "inlet_temperature": {"value": 0.01, "unit": "K"},
            "heat_load_source": "specified_heat",
            "heat_load_basis": "total_heat",
            "specified_heat": {"value": 10.0, "unit": "uW"},
            "study_domain": {
                "minimum": {"value": 10.0, "unit": "mK"},
                "maximum": {"value": 100.0, "unit": "mK"},
            },
            "reference_flow": {"value": 1.0, "unit": "mmol/s"},
        },
        "envelope": {
            "study_domain": {
                "minimum": {"value": 10.0, "unit": "mK"},
                "maximum": {"value": 100.0, "unit": "mK"},
            },
            "enabled_constraints": ["circulation"],
        },
        "cost": {
            "currency": "USD",
            "price_year": 2026,
            "horizon_years": 5,
            "equipment_power": {"value": 12.0, "unit": "kW"},
            "equipment_power_source": "measured",
            "equipment_power_note": "Metered at the compressor.",
            "operating_hours_per_year": 8000.0,
            "tariff_per_kwh": 0.15,
            "line_items": [
                {
                    "item_id": "pump",
                    "category": "capital",
                    "amount": 1000.0,
                    "description": "Pump",
                    "source_kind": "sourced_estimate",
                    "source_note": "Supplier quote.",
                }
            ],
        },
    }
    policy = document["model_policy"]["model_versions"]
    policy.update({"SM-CIR-001": "1.0.0", "SM-ENV-001": "1.0.0", "SM-CST-001": "1.0.0"})
    document["model_policy"]["physical_constants_version"] = (
        PHYSICAL_CONSTANTS_VERSION_V2
    )
    project = _validate(document)
    study = project.scenarios[0].study
    assert study is not None and study.circulation is not None
    assert study.circulation.reference_flow is not None
    assert study.circulation.reference_flow.unit == "mmol/s"
    assert study.cost is not None
    assert study.cost.line_items[0].amount == 1000.0
    policy["SM-QUB-001"] = "1.0.0"
    with pytest.raises(ValidationError):
        _validate(document)
