"""Translate measured loads to the same typed sources used by manual entry."""

import json
from collections import Counter
from copy import deepcopy
from pathlib import Path
from typing import Any

from pydantic import TypeAdapter, ValidationError

from cryoopt.contracts.heat_sources import HeatSource
from cryoopt.domain.sources import (
    CountedEmpiricalHeatSource,
    EmpiricalHeatSource,
    FixedHeatSource,
)
from cryoopt.io.measurement_csv import ImportPreview, number, read_rows, scenario
from cryoopt.normalization.sources import normalize_heat_source
from cryoopt.physics.counted_load import counted_heat_w
from cryoopt.physics.electrical import electrical_power_w
from cryoopt.validation_limits import MAX_COMPONENTS_PER_SCENARIO

_REQUIRED = {"source_id", "kind", "stage_id", "source", "conditions"}
_POWER = {"power", "unit"}
_DC = {"current", "current_unit", "duty_factor"}
_FIELDS = {
    "fixed": _POWER,
    "measured": _POWER,
    "per_line": _POWER | {"count"},
    "electrical": _POWER,
    "dc_i2r": _DC | {"resistance", "resistance_unit"},
    "dc_vi": _DC | {"voltage", "voltage_unit"},
}
_UNITS = {
    "power": {"W", "mW", "uW", "nW", "pW", "fW"},
    "current": {"A", "mA", "uA", "nA", "pA"},
    "voltage": {"V", "mV", "uV", "nV"},
    "resistance": {"ohm", "kohm", "Mohm", "mohm", "uohm"},
}
_SOURCE: TypeAdapter[HeatSource] = TypeAdapter(HeatSource)


def _quantity(row: dict[str, str], line: int, key: str) -> dict[str, Any]:
    field = "unit" if key == "power" else key + "_unit"
    unit = row[field].replace("µ", "u").replace("μ", "u").replace("Ω", "ohm")
    if unit not in _UNITS[key]:
        raise ValueError(f"Line {line}, {field}: use {', '.join(sorted(_UNITS[key]))}.")
    value = number(row[key], line, key)
    if value < 0:
        raise ValueError(f"Line {line}, {key}: enter a nonnegative value.")
    return {"value": value, "unit": unit}


def _load(row: dict[str, str], line: int, stages: set[str]) -> tuple[HeatSource, str]:
    kind = row["kind"]
    if kind not in _FIELDS:
        raise ValueError(f"Line {line}, kind: use {', '.join(_FIELDS)}.")
    for field in sorted(_REQUIRED | _FIELDS[kind]):
        if not row.get(field):
            raise ValueError(f"Line {line}, {field}: required for {kind}.")
    local = kind in {"fixed", "measured", "per_line"}
    allowed = _REQUIRED | _FIELDS[kind] | {"origin_kind"}
    for field in row.keys() - allowed - ({"category"} if local else set()):
        if row[field]:
            raise ValueError(f"Line {line}, {field}: leave blank for {kind}.")
    source = row["source"]
    conditions = row["conditions"]
    measured = kind in {"measured", "electrical"}
    origin = row.get("origin_kind") or (
        "measured" if measured else "engineering_assumption"
    )
    if kind == "measured" and origin != "measured":
        raise ValueError(f"Line {line}, origin_kind: measured loads must be measured.")
    body: dict[str, Any] = {
        "source_id": row["source_id"],
        "origin_kind": origin,
        "kind": {
            "measured": "empirical",
            "per_line": "counted_empirical",
            "electrical": "measured_real_power",
        }.get(kind, kind),
        "source_note": source,
    }
    stage = row["stage_id"]
    if local:
        if stage not in stages:
            raise ValueError(
                f"Line {line}, stage_id: use one unique refrigerated stage ID."
            )
        body.update(receiving_stage_id=stage, category=row.get("category") or "payload")
        if kind == "per_line":
            if (
                not row["count"].isascii()
                or not row["count"].isdigit()
                or len(row["count"]) > 18
                or int(row["count"]) < 1
            ):
                raise ValueError(f"Line {line}, count: expected a positive integer.")
            body.update(
                count=int(row["count"]), power_per_line=_quantity(row, line, "power")
            )
        else:
            body["power"] = _quantity(row, line, "power")
    else:
        deposition = []
        for item in stage.split("|"):
            target, separator, fraction = item.strip().partition(":")
            if target not in stages or (not separator and "|" in stage):
                raise ValueError(
                    f"Line {line}, stage_id: supply a unique refrigerated stage or "
                    "a split such as 4k:0.75|mxc:0.25."
                )
            share = number(fraction, line, "stage_id fraction") if separator else 1.0
            deposition.append({"stage_id": target, "fraction": share})
        body["deposition"] = deposition
        if kind == "electrical":
            body["average_power"] = _quantity(row, line, "power")
        else:
            other = "resistance" if kind == "dc_i2r" else "voltage"
            body[other] = _quantity(row, line, other)
            body["current"] = _quantity(row, line, "current")
            body["duty_factor"] = number(row["duty_factor"], line, "duty_factor")
            if not 0 <= body["duty_factor"] <= 1:
                raise ValueError(
                    f"Line {line}, duty_factor: enter a value from 0 to 1."
                )
    if kind in {"measured", "per_line"}:
        body["validity_conditions"] = [conditions]
    else:
        body["source_note"] = f"{source} (conditions: {conditions})"
    try:
        typed = _SOURCE.validate_json(json.dumps(body))
        normalized = normalize_heat_source(typed)
        if isinstance(normalized, CountedEmpiricalHeatSource):
            total = counted_heat_w(normalized.power_per_line_w, normalized.count)
        elif isinstance(normalized, FixedHeatSource | EmpiricalHeatSource):
            total = normalized.power_w
        else:
            total = electrical_power_w(normalized)
    except ValidationError as exc:
        error = exc.errors()[0]
        fields = {
            "source_note": "source and conditions",
            "validity_conditions": "conditions",
            "deposition": "stage_id",
            "power_per_line": "power",
            "average_power": "power",
        }
        field = str(error["loc"][1]) if len(error["loc"]) > 1 else "stage_id"
        raise ValueError(
            f"Line {line}, {fields.get(field, field)}: {error['msg']}."
        ) from exc
    except ValueError as exc:
        raise ValueError(f"Line {line}, {kind} load (stage_id {stage}): {exc}") from exc
    description = f"{row['source_id']}   {kind}   {total:.9g} W → {stage}"
    if kind == "per_line":
        description += f" ({row['count']} x {row['power']} {row['unit']})"
    return typed, f"{description}\n    {source} · {conditions}"


def preview_heat_loads(
    draft: dict[str, Any], scenario_id: str, path: Path
) -> ImportPreview:
    fields = {"category", "origin_kind"}.union(*_FIELDS.values())
    rows = read_rows(path, _REQUIRED, fields)
    result = deepcopy(draft)
    system = scenario(result, scenario_id).get("system")
    if not isinstance(system, dict) or not isinstance(system.get("nodes"), list):
        raise ValueError("Line 2, stage_id: add the destination stages first.")
    sections = ("thermal_paths", "cable_assemblies", "heat_sources")
    if any(not isinstance(system.get(key, []), list) for key in sections):
        raise ValueError("Repair the lists of components in this scenario first.")
    existing = sum(len(system.get(key, [])) for key in sections)
    nodes = [node for node in system["nodes"] if isinstance(node, dict)]
    counts = Counter(
        node["node_id"] for node in nodes if isinstance(node.get("node_id"), str)
    )
    stages = {
        str(node.get("node_id"))
        for node in nodes
        if node.get("role") == "refrigerated_stage"
        and isinstance(node.get("node_id"), str)
        and counts[node["node_id"]] == 1
    }
    used = {str(node.get("node_id")) for node in nodes}
    for key, identifier in zip(
        sections, ("path_id", "cable_id", "source_id"), strict=True
    ):
        used.update(
            str(x.get(identifier)) for x in system.get(key, []) if isinstance(x, dict)
        )
    policy = result.setdefault("model_policy", {})
    if not isinstance(policy, dict) or not isinstance(
        policy.setdefault("model_versions", {}), dict
    ):
        raise ValueError("Repair model_policy.model_versions first.")
    changes = []
    for index, (line, row) in enumerate(rows):
        if existing + index >= MAX_COMPONENTS_PER_SCENARIO:
            raise ValueError(
                f"Line {line}, source_id: scenario component limit reached."
            )
        if row["source_id"] in used:
            raise ValueError(
                f"Line {line}, source_id: duplicate ID '{row['source_id']}'."
            )
        used.add(row["source_id"])
        load, description = _load(row, line, stages)
        versions = policy["model_versions"]
        if versions.setdefault(load.model_id, load.model_version) != load.model_version:
            raise ValueError(
                f"Line {line}, kind: conflicting version for {load.model_id}."
            )
        system.setdefault("heat_sources", []).append(load.model_dump(mode="json"))
        changes.append(description)
    return ImportPreview(result, scenario_id, "\n".join(changes))
