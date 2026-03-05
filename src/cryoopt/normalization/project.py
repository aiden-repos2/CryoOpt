"""SystemProject to deeply immutable canonical SI snapshot mapping."""

from collections.abc import Mapping, Sequence
from enum import Enum

from cryoopt.contracts.base import FrozenContract
from cryoopt.contracts.project import SystemProject
from cryoopt.contracts.quantities import QuantityValue
from cryoopt.contracts.thermal_paths import ConductiveSupport
from cryoopt.domain.project import CanonicalObject, CanonicalValue, NormalizedProject
from cryoopt.json_types import JsonValue
from cryoopt.normalization.inputs import normalize_project_inputs
from cryoopt.normalization.policy import field_policy
from cryoopt.units import normalize_to_supported_si

_SEMANTIC_ID_FIELDS = (
    "scenario_id",
    "catalog_id",
    "node_id",
    "path_id",
    "cable_id",
    "source_id",
    "constituent_id",
    "stage_id",
    "record_id",
    "enclosure_id",
    "model_id",
)


def normalize_project(project: SystemProject) -> NormalizedProject:
    normalize_project_inputs(project)
    content = _normalize_model(project)
    return NormalizedProject(project_id=project.project_id, scientific_content=content)


def canonical_json_value(value: CanonicalValue) -> JsonValue:
    if isinstance(value, CanonicalObject):
        return {key: canonical_json_value(item) for key, item in value.items}
    if isinstance(value, tuple):
        return [canonical_json_value(item) for item in value]
    return value


def _normalize_model(model: FrozenContract) -> CanonicalObject:
    pairs: list[tuple[str, CanonicalValue]] = []
    policy = field_policy(model)
    conductive_endpoints = (
        tuple(sorted((model.node_a, model.node_b)))
        if isinstance(model, ConductiveSupport)
        else None
    )
    for name in policy.included:
        if conductive_endpoints is not None and name in {"node_a", "node_b"}:
            value = conductive_endpoints[0 if name == "node_a" else 1]
        else:
            value = getattr(model, name)
        pairs.append((name, _normalize_value(value, name in policy.ordered)))
    return CanonicalObject(tuple(sorted(pairs)))


def _normalize_value(value: object, preserve_order: bool = False) -> CanonicalValue:
    if isinstance(value, QuantityValue):
        magnitude, unit = normalize_to_supported_si(float(value.value), value.unit)
        return (("unit_canonical", unit), ("value_canonical", magnitude))
    if isinstance(value, FrozenContract):
        return _normalize_model(value)
    if isinstance(value, Enum):
        return str(value.value)
    if isinstance(value, Mapping):
        return CanonicalObject(
            tuple(
                sorted(
                    (str(key), _normalize_value(item)) for key, item in value.items()
                )
            )
        )
    if isinstance(value, Sequence) and not isinstance(value, (str, bytes)):
        items = tuple(_normalize_value(item) for item in value)
        if not preserve_order:
            return _sort_semantic_items(items)
        return items
    if value is None or isinstance(value, (bool, int, float, str)):
        return value
    raise TypeError(f"unsupported canonical input type: {type(value).__name__}")


def _sort_semantic_items(
    items: tuple[CanonicalValue, ...],
) -> tuple[CanonicalValue, ...]:
    if all(isinstance(item, CanonicalObject) for item in items):
        return tuple(sorted(items, key=_semantic_key))
    if all(isinstance(item, str) for item in items):
        return tuple(sorted(item for item in items if isinstance(item, str)))
    return items


def _semantic_key(item: CanonicalValue) -> tuple[int, str]:
    if not isinstance(item, CanonicalObject):
        return len(_SEMANTIC_ID_FIELDS), ""
    values = dict(item.items)
    for priority, field_name in enumerate(_SEMANTIC_ID_FIELDS):
        value = values.get(field_name)
        if isinstance(value, str):
            return priority, value
    return len(_SEMANTIC_ID_FIELDS), repr(item)
