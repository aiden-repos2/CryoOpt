"""Map sourced material curves and cable geometry to existing inline contracts."""

from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

from pydantic import TypeAdapter

from cryoopt.application.wiring_records import WiringRecords
from cryoopt.catalogs.cable_templates import CUSTOM_COMPOSITE, get_cable_template
from cryoopt.contracts.cables import CableConstituent, InlineCableRecord
from cryoopt.contracts.identifiers import Identifier
from cryoopt.contracts.material_records import (
    ConductivityKnot,
    InlineMaterialRecord,
    MaterialRecord,
    TabulatedConductivity,
)
from cryoopt.contracts.quantities import QuantityValue
from cryoopt.io.measurement_csv import number, read_rows
from cryoopt.validation_limits import MAX_CURVE_POINTS, MAX_PROJECT_BYTES

type Row = dict[str, str]
type Rows = list[tuple[int, Row]]
_ID = TypeAdapter(Identifier)
_DETAILS = {"source", "conditions"}
_OPTIONAL_DETAILS = {"subject", "record_version"}


@contextmanager
def table(path: Path) -> Iterator[None]:
    try:
        yield
    except ValueError as exc:
        raise ValueError(f"{path.name} — {exc}") from exc


@contextmanager
def field(line: int, name: str) -> Iterator[None]:
    try:
        yield
    except ValueError as exc:
        raise ValueError(f"Line {line}, {name}: {exc}") from exc


def identifier(row: Row, line: int, name: str) -> str:
    with field(line, name):
        return _ID.validate_python(row[name])


def positive_int(row: Row, line: int, name: str) -> int:
    value = row[name]
    if value.isascii() and value.isdecimal() and len(value) <= 18 and int(value) > 0:
        return int(value)
    raise ValueError(f"Line {line}, {name}: use a positive whole number.")


def _positive(row: Row, line: int, name: str, unit: str) -> QuantityValue:
    value = number(row[name], line, name)
    if value <= 0:
        raise ValueError(f"Line {line}, {name}: must be positive.")
    return QuantityValue(value=value, unit=unit)


def _groups(
    rows: Rows, key: str, used: set[str], consistent: set[str]
) -> Iterator[tuple[str, Rows]]:
    groups: dict[str, Rows] = {}
    for line, row in rows:
        record_id = identifier(row, line, key)
        if record_id not in used:
            raise ValueError(f"Line {line}, {key}: '{record_id}' is unused.")
        group = groups.setdefault(record_id, [])
        for name in sorted(_DETAILS | _OPTIONAL_DETAILS | consistent):
            if name in _DETAILS and not row[name]:
                raise ValueError(f"Line {line}, {name}: enter the {name}.")
            if group and row.get(name) != group[0][1].get(name):
                raise ValueError(
                    f"Line {line}, {name}: must match line {group[0][0]} for "
                    f"'{record_id}'."
                )
        group.append((line, row))
    yield from groups.items()


def _material(key: str, rows: Rows) -> InlineMaterialRecord:
    knots: list[ConductivityKnot] = []
    for line, row in rows:
        temp = _positive(row, line, "temperature_K", "K")
        value = _positive(row, line, "conductivity_W_per_m_K", "W/(m*K)")
        if len(knots) == MAX_CURVE_POINTS:
            raise ValueError(
                f"Line {line}, material_id: '{key}' exceeds {MAX_CURVE_POINTS} points."
            )
        if knots and temp.value <= knots[-1].temperature.value:
            raise ValueError(
                f"Line {line}, temperature_K: increase temperatures for '{key}'."
            )
        knots.append(ConductivityKnot(temperature=temp, conductivity=value))
    first, details = rows[0]
    if len(knots) < 2:
        raise ValueError(
            f"Line {first}, material_id: '{key}' needs at least two points."
        )
    with field(first, "material_id"):
        return InlineMaterialRecord(
            record_id=key,
            record_version=details.get("record_version") or "1.0.0",
            subject=details.get("subject") or key,
            material_grade=details.get("grade") or None,
            origin_note=details["source"],
            source_conditions=(details["conditions"],),
            conductivity_model=TabulatedConductivity(knots=tuple(knots)),
        )


def _part(
    row: Row,
    line: int,
    records: WiringRecords,
    materials: dict[str, InlineMaterialRecord],
) -> CableConstituent:
    key = identifier(row, line, "material_id")
    with field(line, "material_id"):
        material: MaterialRecord
        if key in materials:
            material = materials[key]
            if row.get("material_catalog_id") or row.get("material_version") not in (
                None,
                "",
                material.record_version,
            ):
                raise ValueError(
                    "Material reference conflicts with the supplied curve."
                )
        else:
            material = records.find(
                "material",
                key,
                InlineMaterialRecord,
                {
                    "catalog_id": row.get("material_catalog_id", ""),
                    "record_version": row.get("material_version", ""),
                },
            )
    area = _positive(row, line, "area_mm2", "mm^2")
    density = (
        _positive(row, line, "density_kg_m3", "kg/m^3")
        if row.get("density_kg_m3")
        else None
    )
    part_id = identifier(row, line, "constituent_id")
    count = positive_int(row, line, "multiplicity")
    with field(line, "area_mm2"):
        return CableConstituent(
            constituent_id=part_id,
            multiplicity=count,
            cross_section=area,
            material=material,
            density=density,
        )


def _construction(
    key: str,
    rows: Rows,
    records: WiringRecords,
    materials: dict[str, InlineMaterialRecord],
) -> InlineCableRecord:
    first, details = rows[0]
    try:
        template = get_cable_template(details["template_id"])
    except KeyError as exc:
        raise ValueError(
            f"Line {first}, template_id: unknown construction template."
        ) from exc
    required = {item.slot_id for item in template.required_constituents}
    allowed = required | {item.slot_id for item in template.optional_constituents}
    parts: dict[str, CableConstituent] = {}
    size = 0
    for line, row in rows:
        part_id = row["constituent_id"]
        if part_id in parts:
            raise ValueError(f"Line {line}, constituent_id: duplicate '{part_id}'.")
        if template != CUSTOM_COMPOSITE and part_id not in allowed:
            raise ValueError(
                f"Line {line}, constituent_id: use {', '.join(sorted(allowed))}."
            )
        parts[part_id] = _part(row, line, records, materials)
        size += len(parts[part_id].model_dump_json(exclude_none=True).encode())
        if size > MAX_PROJECT_BYTES:
            raise ValueError(f"Line {line}, construction_id: exceeds 10 MiB.")
    if template != CUSTOM_COMPOSITE and required - parts.keys():
        missing = ", ".join(sorted(required - parts.keys()))
        raise ValueError(f"Line {first}, constituent_id: '{key}' is missing {missing}.")
    with field(first, "construction_id"):
        return InlineCableRecord(
            record_id=key,
            record_version=details.get("record_version") or "1.0.0",
            subject=details.get("subject") or key,
            origin_note=details["source"],
            source_conditions=(details["conditions"],),
            constituents=tuple(parts.values()),
        )


def custom_constructions(
    geometry_path: Path | None,
    conductivity_path: Path | None,
    needed: set[str],
    records: WiringRecords,
) -> dict[str, InlineCableRecord]:
    if geometry_path is None:
        if conductivity_path is not None:
            raise ValueError("Supply a geometry table to link the conductivity data.")
        return {}
    with table(geometry_path):
        geometry = read_rows(
            geometry_path,
            _DETAILS
            | {
                "construction_id",
                "template_id",
                "constituent_id",
                "multiplicity",
                "area_mm2",
                "material_id",
            },
            _OPTIONAL_DETAILS
            | {"density_kg_m3", "material_catalog_id", "material_version"},
        )
    materials = {}
    if conductivity_path is not None:
        with table(conductivity_path):
            curves = read_rows(
                conductivity_path,
                _DETAILS | {"material_id", "temperature_K", "conductivity_W_per_m_K"},
                _OPTIONAL_DETAILS | {"grade"},
            )
            used = {row["material_id"] for _, row in geometry}
            materials = {
                key: _material(key, rows)
                for key, rows in _groups(curves, "material_id", used, {"grade"})
            }
    with table(geometry_path):
        return {
            key: _construction(key, rows, records, materials)
            for key, rows in _groups(
                geometry, "construction_id", needed, {"template_id"}
            )
        }
