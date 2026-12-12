"""Stage edits on detached drafts. Check connected routes after all rows change."""

import json
from copy import deepcopy
from pathlib import Path
from typing import Any

from pydantic import TypeAdapter

from cryoopt.application.wiring_records import (
    CableTemperatureError,
    objects,
    resolve_capacity,
    validate_cable_temperatures,
)
from cryoopt.contracts.capacity import CapacityModel, capacity_curve_contains
from cryoopt.contracts.identifiers import Identifier
from cryoopt.contracts.quantities import QuantityValue
from cryoopt.contracts.thermal_nodes import NodeRole
from cryoopt.io.measurement_csv import ImportPreview, number, read_rows, scenario
from cryoopt.validation_limits import MAX_NODES_PER_SCENARIO

_TEMPERATURES = {"temperature_K": "K", "temperature_mK": "mK"}
_ID = TypeAdapter(Identifier)
_CURVE: TypeAdapter[CapacityModel] = TypeAdapter(CapacityModel)


def preview_temperatures(
    draft: dict[str, Any],
    scenario_id: str,
    path: Path,
    *,
    add: bool = False,
    project_path: str | Path | None = None,
) -> ImportPreview:
    rows = read_rows(
        path, {"stage_id", "name", "role"} if add else {"stage_id"}, set(_TEMPERATURES)
    )
    columns = set(rows[0][1]) & _TEMPERATURES.keys()
    if len(columns) != 1:
        raise ValueError("Line 1: use one of temperature_K or temperature_mK.")
    column = columns.pop()
    result = deepcopy(draft)
    changes: list[str] = []
    if add and result.get("scenarios", []) == [] and not scenario_id:
        scenario_id = "nominal"
        result["scenarios"] = [{"scenario_id": scenario_id, "name": "Nominal"}]
        changes.append("Create scenario nominal.")
    target = scenario(result, scenario_id)
    system = target.setdefault("system", {})
    if not isinstance(system, dict) or not isinstance(system.get("nodes", []), list):
        raise ValueError("Repair the scenario's system or nodes list first.")
    nodes = system.setdefault("nodes", [])
    index: dict[str, list[dict[str, Any]]] = {}
    for node in nodes:
        if isinstance(node, dict) and isinstance(node.get("node_id"), str):
            index.setdefault(node["node_id"], []).append(node)
    owners = {
        str(entry.get(key))
        for section, key in (
            ("heat_sources", "source_id"),
            ("thermal_paths", "path_id"),
            ("cable_assemblies", "cable_id"),
        )
        for entry in objects(system.get(section))
    }
    lines: dict[str, int] = {}
    for line, row in rows:
        stage = row["stage_id"]
        try:
            _ID.validate_python(stage)
        except ValueError as exc:
            raise ValueError(f"Line {line}, stage_id: invalid ID '{stage}'.") from exc
        if stage in lines:
            raise ValueError(f"Line {line}, stage_id: duplicate '{stage}'.")
        lines[stage] = line
        temperature = QuantityValue(
            value=number(row[column], line, column), unit=_TEMPERATURES[column]
        )
        label = f"Line {line}, {column} ({stage})"
        try:
            kelvin = temperature.to_temperature_k()
        except ValueError as exc:
            raise ValueError(f"{label}: temperature must be above zero.") from exc
        value = f"{temperature.value:g} {temperature.unit}"
        if add:
            if stage in index or stage in owners:
                raise ValueError(f"Line {line}, stage_id: '{stage}' is in use.")
            if len(nodes) >= MAX_NODES_PER_SCENARIO:
                raise ValueError(
                    f"Line {line}, stage_id: scenario stage limit reached."
                )
            if not 1 <= len(row["name"]) <= 200:
                raise ValueError(f"Line {line}, name: enter 1 to 200 characters.")
            if row["role"] not in set(NodeRole):
                raise ValueError(
                    f"Line {line}, role: use refrigerated_stage or boundary_reservoir."
                )
            node = {"node_id": stage, "name": row["name"], "role": row["role"]}
            nodes.append(node)
            changes.append(f"Add {stage} ({row['name']}, {row['role']}) at {value}.")
        else:
            if len(index.get(stage, [])) != 1:
                raise ValueError(
                    f"Line {line}, stage_id: expected one existing stage '{stage}'."
                )
            node = index[stage][0]
            _check_capacity(result, node, kelvin, label, project_path)
            old = node.get("temperature")
            previous = (
                f"{old.get('value', '?')} {old.get('unit', '')}"
                if isinstance(old, dict)
                else "unset"
            )
            changes.append(f"{stage}   {previous} → {value}")
        node["temperature"] = temperature.model_dump(mode="json")
    try:
        validate_cable_temperatures(result, system, set(lines), project_path)
    except CableTemperatureError as exc:
        line = lines.get(exc.stage_id, next(iter(lines.values())))
        raise ValueError(f"Line {line}, {column}: {exc}") from exc
    return ImportPreview(result, scenario_id, "\n".join(changes))


def _check_capacity(
    draft: dict[str, Any],
    node: dict[str, Any],
    kelvin: float,
    label: str,
    project_path: str | Path | None,
) -> None:
    capacity = node.get("capacity")
    record = capacity.get("record") if isinstance(capacity, dict) else None
    if not isinstance(record, dict):
        return
    if record.get("source_kind") != "catalog" and not record.get("capacity_model"):
        return
    try:
        if record.get("source_kind") == "catalog":
            curve = resolve_capacity(draft, record, project_path).capacity_model
        else:
            # Curve data are sufficient even if the provenance is still a draft.
            curve = _CURVE.validate_json(json.dumps(record["capacity_model"]))
        covered = capacity_curve_contains(curve, kelvin)
    except ValueError as exc:
        raise ValueError(f"{label}: cannot check cooling curve. {exc}") from exc
    if not covered:
        raise ValueError(f"{label}: outside the cooling curve's temperature range.")
