"""Preview one atomic addition of cable assemblies to a selected scenario."""

import json
from copy import deepcopy
from dataclasses import dataclass
from pathlib import Path

from cryoopt.application.wiring_records import (
    CableTemperatureError,
    Draft,
    DraftCatalogs,
    WiringRecords,
    check_route,
    objects,
    resolve_capacity,
    validate_cable_temperatures,
)
from cryoopt.application.wiring_tables import (
    Row,
    custom_constructions,
    field,
    identifier,
    positive_int,
    table,
)
from cryoopt.contracts.cables import (
    CableAnchor,
    CableAssembly,
    CableRecord,
    InlineCableRecord,
)
from cryoopt.contracts.material_records import (
    InlineMaterialRecord,
    TabulatedConductivity,
)
from cryoopt.contracts.quantities import QuantityValue
from cryoopt.io.measurement_csv import ImportPreview, number, read_rows, scenario
from cryoopt.io.project_json import load_project_json
from cryoopt.validation_limits import MAX_COMPONENTS_PER_SCENARIO, MAX_PROJECT_BYTES


@dataclass(frozen=True, slots=True)
class _Cable:
    line: int
    count: int
    row: Row


def _cables(path: Path, system: Draft) -> dict[str, _Cable]:
    used = {
        item[key]
        for section, key in (
            ("nodes", "node_id"),
            ("cable_assemblies", "cable_id"),
            ("thermal_paths", "path_id"),
            ("heat_sources", "source_id"),
        )
        for item in objects(system.get(section))
        if isinstance(item.get(key), str)
    }
    components = sum(
        len(system[key])
        for key in ("cable_assemblies", "thermal_paths", "heat_sources")
        if isinstance(system.get(key), list)
    )
    result: dict[str, _Cable] = {}
    with table(path):
        rows = read_rows(
            path,
            {"cable_id", "count", "construction_id"},
            {"catalog_id", "record_version"},
        )
        for line, row in rows:
            key = identifier(row, line, "cable_id")
            identifier(row, line, "construction_id")
            if key in used or key in result:
                raise ValueError(f"Line {line}, cable_id: '{key}' is already in use.")
            if components + len(result) >= MAX_COMPONENTS_PER_SCENARIO:
                raise ValueError(
                    f"Line {line}, cable_id: scenario component limit reached."
                )
            result[key] = _Cable(line, positive_int(row, line, "count"), row)
    return result


def _construction(
    cable: _Cable, custom: dict[str, InlineCableRecord], records: WiringRecords
) -> CableRecord:
    row = cable.row
    key = row["construction_id"]
    with field(cable.line, "construction_id"):
        if key not in custom:
            return records.find("construction", key, InlineCableRecord, row)
        if row.get("catalog_id") or row.get("record_version") not in (
            None,
            "",
            custom[key].record_version,
        ):
            raise ValueError(
                "Construction reference conflicts with the geometry table."
            )
        return custom[key]


@dataclass(frozen=True, slots=True)
class _Anchor:
    line: int
    anchor: CableAnchor
    temperature_k: float


def _routes(
    path: Path, system: Draft, cables: dict[str, _Cable]
) -> dict[str, dict[str, _Anchor]]:
    nodes: dict[str, list[Draft]] = {}
    for node in objects(system.get("nodes")):
        if isinstance(node.get("node_id"), str):
            nodes.setdefault(node["node_id"], []).append(node)
    routes: dict[str, dict[str, _Anchor]] = {key: {} for key in cables}
    with table(path):
        rows = read_rows(path, {"cable_id", "stage_id", "distance_m"})
        for line, row in rows:
            key, stage = row["cable_id"], identifier(row, line, "stage_id")
            if key not in routes:
                raise ValueError(f"Line {line}, cable_id: unknown cable '{key}'.")
            route = routes[key]
            if len(nodes.get(stage, [])) != 1:
                raise ValueError(
                    f"Line {line}, stage_id: expected one existing stage '{stage}'."
                )
            if stage in route:
                raise ValueError(f"Line {line}, stage_id: repeated anchor '{stage}'.")
            try:
                temp = QuantityValue.model_validate(nodes[stage][0].get("temperature"))
                kelvin = temp.to_temperature_k()
            except ValueError as exc:
                raise ValueError(
                    f"Line {line}, stage_id: set a valid temperature on '{stage}'."
                ) from exc
            distance = number(row["distance_m"], line, "distance_m")
            if distance < 0 or (
                route
                and distance
                <= next(reversed(route.values())).anchor.path_position.value
            ):
                raise ValueError(
                    f"Line {line}, distance_m: '{key}' positions must be nonnegative "
                    "and increase strictly along the cable."
                )
            anchor = CableAnchor(
                node_id=stage, path_position=QuantityValue(value=distance, unit="m")
            )
            route[stage] = _Anchor(line, anchor, kelvin)
    return routes


def _description(cable: CableAssembly) -> str:
    route = " → ".join(
        f"{a.node_id} ({a.path_position.value:g} m)" for a in cable.anchors
    )
    record = cable.construction
    identity = f"{record.record_id} v{record.record_version}"
    if not isinstance(record, InlineCableRecord):
        identity += f" from catalog {record.catalog_id}"
    return f"Add {cable.cable_id} • {cable.count} x {identity}\n{route}"


def _geometry(record: InlineCableRecord) -> str:
    lines = [f"{record.record_id} • {record.subject}"]
    for part in record.constituents:
        material = part.material
        label = f"{material.record_id} v{material.record_version}"
        if isinstance(material, InlineMaterialRecord):
            curve = material.conductivity_model
            if isinstance(curve, TabulatedConductivity):
                low = curve.knots[0].temperature.to_temperature_k()
                high = curve.knots[-1].temperature.to_temperature_k()
                label += f" ({len(curve.knots)} points, {low:g} to {high:g} K)"
        lines.append(
            f"{part.constituent_id} • {part.multiplicity} x "
            f"{part.cross_section.value:g} mm² of {label}"
        )
    return "\n".join(lines)


def preview_wiring_csv(
    draft: Draft,
    scenario_id: str,
    cables_path: Path,
    anchors_path: Path,
    geometry_path: Path | None = None,
    conductivity_path: Path | None = None,
    *,
    project_path: str | Path | None = None,
) -> ImportPreview:
    """Validate complete routes without requiring an otherwise finished model."""
    result = deepcopy(draft)
    system = scenario(result, scenario_id).setdefault("system", {})
    if not isinstance(system, dict) or not isinstance(
        system.get("cable_assemblies", []), list
    ):
        raise ValueError("Repair the scenario's system or cable assemblies first.")
    target = system.setdefault("cable_assemblies", [])
    cables = _cables(cables_path, system)
    routes = _routes(anchors_path, system, cables)
    catalogs = DraftCatalogs(result, project_path)
    records = WiringRecords(result)
    custom = custom_constructions(
        geometry_path,
        conductivity_path,
        {cable.row["construction_id"] for cable in cables.values()},
        records,
    )
    changes = []
    size = 0
    for key, item in cables.items():
        route = routes[key]
        with table(cables_path):
            if len(route) < 2:
                raise ValueError(
                    f"Line {item.line}, cable_id: '{key}' needs at least two anchors."
                )
            construction = _construction(item, custom, records)
        try:
            check_route(
                key,
                {s: a.temperature_k for s, a in route.items()},
                set(route),
                catalogs.curves(construction),
            )
        except CableTemperatureError as exc:
            raise ValueError(
                f"{anchors_path.name} — Line {route[exc.stage_id].line}, "
                f"stage_id: {exc}"
            ) from exc
        except ValueError as exc:
            raise ValueError(
                f"{cables_path.name} — Line {item.line}, construction_id: {exc}"
            ) from exc
        cable = CableAssembly(
            cable_id=key,
            count=item.count,
            anchors=tuple(a.anchor for a in route.values()),
            construction=construction,
        )
        size += len(cable.model_dump_json(exclude_none=True).encode())
        if size > MAX_PROJECT_BYTES:
            raise ValueError(f"Line {item.line}, cable_id: wiring exceeds 10 MiB.")
        target.append(cable.model_dump(mode="json", exclude_none=True))
        changes.append(_description(cable))
    changes.extend(_geometry(record) for record in custom.values())
    policy = result.setdefault("model_policy", {})
    if not isinstance(policy, dict) or not isinstance(
        policy.get("model_versions", {}), dict
    ):
        raise ValueError("Repair the project's model policy first.")
    versions = policy.setdefault("model_versions", {})
    if versions.setdefault("SM-CBL-001", "1.0.0") != "1.0.0":
        raise ValueError("The cable model version conflicts with the current project.")
    load_project_json(json.dumps(result, ensure_ascii=False, allow_nan=False).encode())
    return ImportPreview(result, scenario_id, "\n\n".join(changes))


__all__ = [
    "CableTemperatureError",
    "preview_wiring_csv",
    "resolve_capacity",
    "validate_cable_temperatures",
]
