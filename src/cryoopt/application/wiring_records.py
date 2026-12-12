"""Resolve only records touched by an import, even in a partial project."""

import json
from collections.abc import Iterator
from pathlib import Path
from typing import Any, TypeVar

from pydantic import TypeAdapter

from cryoopt.application.catalog_resources import load_catalog_manifests
from cryoopt.catalogs.registry import CatalogRegistry, CatalogResolutionError
from cryoopt.contracts.cables import CableRecord, InlineCableRecord
from cryoopt.contracts.capacity import InlineCapacityRecord
from cryoopt.contracts.catalog import (
    CatalogManifestReference,
    RecordReference,
    SourceKind,
)
from cryoopt.contracts.material_records import (
    ConductivityModel,
    InlineMaterialRecord,
    conductivity_curve_contains,
)
from cryoopt.contracts.quantities import QuantityValue

type Draft = dict[str, Any]
type Curves = Iterator[tuple[str, ConductivityModel]]
_CURVE: TypeAdapter[ConductivityModel] = TypeAdapter(ConductivityModel)
_T = TypeVar("_T", InlineCableRecord, InlineCapacityRecord, InlineMaterialRecord)


def objects(items: object) -> Iterator[Draft]:
    if isinstance(items, list):
        yield from (item for item in items if isinstance(item, dict))


class DraftCatalogs:
    """Keep catalog references in the draft. Expand them only to check coverage."""

    def __init__(self, draft: Draft, project_path: str | Path | None):
        self.draft = draft
        self.project_path = project_path
        self._pins: dict[str, CatalogManifestReference] = {}
        self._registry = CatalogRegistry()

    def resolve(self, record: RecordReference, expected: type[_T]) -> _T:
        key = record.catalog_id
        try:
            if key not in self._pins:
                pins = [
                    pin
                    for pin in objects(self.draft.get("catalog_manifests"))
                    if pin.get("catalog_id") == key
                ]
                if len(pins) != 1:
                    raise ValueError(f"Expected one catalog manifest for '{key}'.")
                pin = CatalogManifestReference.model_validate_json(json.dumps(pins[0]))
                if pin.source_kind != SourceKind.BUNDLED and not self.project_path:
                    raise ValueError(f"Save the project before using catalog '{key}'.")
                self._registry = load_catalog_manifests(
                    self.project_path or "draft.json",
                    (pin,),
                    bundled_registry=self._registry,
                )
                self._pins[key] = pin
            return self._registry.resolve(self._pins[key], record, expected)
        except CatalogResolutionError as exc:
            raise ValueError(f"Catalog '{key}', {record.record_id}: {exc}") from exc

    def curves(self, construction: CableRecord) -> Curves:
        if isinstance(construction, RecordReference):
            construction = self.resolve(construction, InlineCableRecord)
        for part in construction.constituents:
            material = part.material
            if isinstance(material, RecordReference):
                material = self.resolve(material, InlineMaterialRecord)
            yield material.record_id, material.conductivity_model

    def draft_curves(self, raw: object) -> Curves:
        """Unfinished geometry or notes do not prevent checking a known curve."""
        if not isinstance(raw, dict):
            return
        if raw.get("source_kind") == "catalog":
            yield from self.curves(RecordReference.model_validate(raw))
            return
        for part in objects(raw.get("constituents")):
            material = part.get("material")
            if not isinstance(material, dict):
                continue
            if material.get("source_kind") == "catalog":
                ref = RecordReference.model_validate(material)
                resolved = self.resolve(ref, InlineMaterialRecord)
                yield ref.record_id, resolved.conductivity_model
            elif material.get("conductivity_model"):
                curve = _CURVE.validate_json(json.dumps(material["conductivity_model"]))
                yield str(material.get("record_id", "unnamed")), curve


def resolve_capacity(
    draft: Draft, record: Draft, project_path: str | Path | None = None
) -> InlineCapacityRecord:
    """Get the data domain of a capacity without requiring other stage inputs."""
    if record.get("source_kind") == "catalog":
        reference = RecordReference.model_validate(record)
        return DraftCatalogs(draft, project_path).resolve(
            reference, InlineCapacityRecord
        )
    return InlineCapacityRecord.model_validate_json(json.dumps(record))


def project_records(draft: Draft) -> Iterator[tuple[str, Draft]]:
    """Offer constructions and individually reusable materials in the project."""
    for entry in objects(draft.get("scenarios")):
        system = entry.get("system")
        if not isinstance(system, dict):
            continue
        for cable in objects(system.get("cable_assemblies")):
            construction = cable.get("construction")
            if isinstance(construction, dict):
                yield "construction", construction
                for part in objects(construction.get("constituents")):
                    if isinstance(part.get("material"), dict):
                        yield "material", part["material"]
        for path in objects(system.get("thermal_paths")):
            if isinstance(path.get("material"), dict):
                yield "material", path["material"]


class WiringRecords:
    def __init__(self, draft: Draft):
        self._records: dict[tuple[str, str], list[Draft]] = {}
        for kind, record in project_records(draft):
            key = record.get("record_id")
            if isinstance(key, str):
                self._records.setdefault((kind, key), []).append(record)

    def find(
        self, kind: str, key: str, expected: type[_T], row: dict[str, str]
    ) -> _T | RecordReference:
        catalog = row.get("catalog_id")
        version = row.get("record_version")
        if catalog:
            if not version:
                raise ValueError("Supply record_version with catalog_id.")
            return RecordReference(
                catalog_id=catalog, record_id=key, record_version=version
            )
        matches = [
            record
            for record in self._records.get((kind, key), ())
            if not version or version == record.get("record_version")
        ]
        if not matches:
            detail = (
                "geometry and material data"
                if kind == "construction"
                else "a conductivity curve"
            )
            raise ValueError(f"Unknown {kind} '{key}'. Supply {detail}.")
        if any(value != matches[0] for value in matches[1:]):
            raise ValueError(
                f"Ambiguous {kind} '{key}'. Use a unique ID or specify the version."
            )
        first = matches[0]
        if first.get("source_kind") == "catalog":
            return RecordReference.model_validate(first)
        return expected.model_validate_json(json.dumps(first))


class CableTemperatureError(ValueError):
    def __init__(self, stage_id: str, message: str):
        self.stage_id = stage_id
        super().__init__(message)


def check_route(
    cable_id: str,
    temperatures: dict[str, float],
    changed_ids: set[str],
    curves: Curves,
) -> None:
    """Compare ordered anchor temperatures and test every affected material."""
    previous: str | None = None
    for key, temp in temperatures.items():
        if (
            previous is not None
            and (previous in changed_ids or key in changed_ids)
            and temperatures[previous] <= temp
        ):
            raise CableTemperatureError(
                key if key in changed_ids else previous,
                f"Cable '{cable_id}' temperatures must descend strictly. "
                f"'{previous}' must be warmer than '{key}'.",
            )
        previous = key
    for name, model in curves:
        for key, temp in temperatures.items():
            if key in changed_ids and not conductivity_curve_contains(
                model, temp, temp
            ):
                raise CableTemperatureError(
                    key,
                    f"Cable '{cable_id}' material '{name}' does not "
                    f"cover {temp:g} K at '{key}'. Supply a curve covering this route.",
                )


def validate_cable_temperatures(
    draft: Draft,
    system: Draft,
    changed_ids: set[str],
    project_path: str | Path | None = None,
) -> None:
    """Test edited temperatures against connected anchors and known properties."""
    catalogs = DraftCatalogs(draft, project_path)
    nodes = {
        node["node_id"]: node.get("temperature")
        for node in objects(system.get("nodes"))
        if isinstance(node.get("node_id"), str)
    }
    for cable in objects(system.get("cable_assemblies")):
        anchors = [
            a["node_id"]
            for a in objects(cable.get("anchors"))
            if isinstance(a.get("node_id"), str)
        ]
        affected = next((key for key in anchors if key in changed_ids), None)
        if affected is None:
            continue
        try:
            temperatures = {
                key: QuantityValue.model_validate(nodes[key]).to_temperature_k()
                for key in anchors
                if nodes.get(key)
            }
            check_route(
                str(cable.get("cable_id", "")),
                temperatures,
                changed_ids,
                catalogs.draft_curves(cable.get("construction")),
            )
        except CableTemperatureError:
            raise
        except ValueError as exc:
            raise CableTemperatureError(
                affected, f"Cannot check cable '{cable.get('cable_id')}': {exc}"
            ) from exc
