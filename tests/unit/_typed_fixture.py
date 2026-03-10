"""Representative inline-only normalization fixture variants."""

import json
from typing import Any, cast


def variant_document(
    reference_bytes: bytes, *, variants: bool = True
) -> dict[str, Any]:
    document = cast(dict[str, Any], json.loads(reference_bytes))
    if not variants:
        return document
    system = document["scenarios"][0]["system"]
    capacity = system["nodes"][1]["capacity"]["record"]
    capacity["capacity_model"] = {
        "model_kind": "pchip_table",
        "knots": [
            {"temperature": _q(3.5, "K"), "capacity": _q(4, "mW")},
            {"temperature": _q(4.5, "K"), "capacity": _q(6, "mW")},
        ],
    }
    material = system["thermal_paths"][0]["material"]
    material["conductivity_model"] = {
        "model_kind": "log_log_table",
        "knots": [
            {"temperature": _q(4, "K"), "conductivity": _q(0.1, "W/(m*K)")},
            {"temperature": _q(300, "K"), "conductivity": _q(0.2, "W/(m*K)")},
        ],
    }
    system["thermal_paths"].append(_radiation_path())
    system["cable_assemblies"] = [_cable(material)]
    system["heat_sources"].extend(_additional_sources())
    document["model_policy"]["model_versions"].update(
        {"SM-CBL-001": "1.0.0", "SM-ELC-001": "1.0.0", "SM-RAD-001": "1.0.0"}
    )
    return document


def _q(value: float, unit: str) -> dict[str, float | str]:
    return {"value": value, "unit": unit}


def _radiation_path() -> dict[str, Any]:
    return {
        "kind": "radiation_enclosure",
        "path_id": "radiation-1",
        "node_a": "ambient",
        "node_b": "stage-4k",
        "enclosure_id": "shield-1",
        "surface_a": {
            "surface_id": "shield-outer",
            "area": _q(100, "cm^2"),
            "emissivity": 0.1,
        },
        "surface_b": {
            "surface_id": "shield-inner",
            "area": _q(0.02, "m^2"),
            "emissivity": 0.2,
        },
        "view_factor_a_to_b": 0.5,
        "evidence": {
            "source_kind": "inline",
            "record_id": "radiation-evidence",
            "record_version": "1.0.0",
            "origin_note": "Synthetic geometry evidence.",
            "source_conditions": ["fixture"],
            "subject": "nested shield",
            "geometry_description": "synthetic concentric surfaces",
            "temperature_domain": {"minimum": _q(4, "K"), "maximum": _q(300, "K")},
        },
    }


def _cable(material: dict[str, Any]) -> dict[str, Any]:
    return {
        "cable_id": "cable-1",
        "count": 2,
        "construction": {
            "source_kind": "inline",
            "record_id": "cable-record",
            "record_version": "1.0.0",
            "origin_note": "Synthetic cable record.",
            "source_conditions": ["fixture"],
            "subject": "test cable",
            "constituents": [
                {
                    "constituent_id": "conductor",
                    "cross_section": _q(0.01, "mm^2"),
                    "material": material,
                    "density": _q(8, "g/cm^3"),
                }
            ],
            "phase_velocity": _q(2e8, "m/s"),
            "attenuation_rate": _q(0.3, "dB/m"),
            "attenuation_reference_frequency": _q(5, "GHz"),
            "attenuation_reference_temperature": _q(4, "K"),
            "attenuation_conditions": ["synthetic 5 GHz reference condition"],
        },
        "anchors": [
            {"node_id": "ambient", "path_position": _q(0, "cm")},
            {"node_id": "stage-4k", "path_position": _q(100, "cm")},
        ],
        "electrical_metric": {
            "frequency": _q(5, "GHz"),
            "reference_temperature": _q(4, "K"),
        },
        "rf_trade_case": {
            "frequency": _q(5, "GHz"),
            "input_power": _q(1, "mW"),
        },
    }


def _additional_sources() -> list[dict[str, Any]]:
    base = {"origin_kind": "engineering_assumption", "source_note": "Synthetic."}
    deposition = [{"stage_id": "stage-4k", "fraction": 1.0}]
    return [
        {
            **base,
            "kind": "empirical",
            "source_id": "empirical-1",
            "receiving_stage_id": "stage-4k",
            "power": _q(2, "mW"),
            "category": "parasitic",
            "validity_conditions": ["fixture"],
        },
        {
            **base,
            "kind": "dc_i2r",
            "source_id": "i2r-1",
            "deposition": deposition,
            "current": _q(2, "mA"),
            "resistance": _q(1, "kohm"),
            "duty_factor": 0.5,
        },
        {
            **base,
            "kind": "dc_vi",
            "source_id": "vi-1",
            "deposition": deposition,
            "voltage": _q(10, "mV"),
            "current": _q(2, "mA"),
            "duty_factor": 0.25,
        },
        {
            **base,
            "kind": "measured_real_power",
            "source_id": "measured-1",
            "deposition": deposition,
            "average_power": _q(3, "mW"),
        },
    ]
