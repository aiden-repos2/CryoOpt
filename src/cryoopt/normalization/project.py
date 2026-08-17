"""SystemProject to deeply immutable canonical SI snapshot mapping."""

from collections.abc import Mapping, Sequence
from enum import Enum

from cryoopt.contracts.base import FrozenContract
from cryoopt.contracts.catalog import CatalogManifestReference
from cryoopt.contracts.model_selections import (
    SYSTEM_MODEL_IDS,
    selected_model_versions,
)
from cryoopt.contracts.project import ModelPolicy, Scenario, SystemProject
from cryoopt.contracts.quantities import QuantityValue
from cryoopt.contracts.record_references import record_references
from cryoopt.contracts.response_datasets import MxcResponseDataset, PlateResponseDataset
from cryoopt.contracts.thermal_paths import ConductiveSupport
from cryoopt.domain.project import (
    CanonicalObject,
    CanonicalValue,
    NormalizedProject,
    NormalizedScenario,
)
from cryoopt.json_types import JsonValue
from cryoopt.normalization.policy import field_policy
from cryoopt.normalization.response_datasets import normalize_response_dataset
from cryoopt.units import UnitConversionError, normalize_to_supported_si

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
    "dataset_id",
    "point_id",
    "case_id",
    "channel_kind",
    "item_id",
)


def normalize_project(project: SystemProject) -> NormalizedProject:
    content = _normalize_model(project)
    return NormalizedProject(project_id=project.project_id, scientific_content=content)


def normalize_authored_project(project: SystemProject) -> NormalizedProject:
    """Identify parsed author intent even when one scenario has invalid units."""
    content = _normalize_model(project, retain_invalid_units=True)
    return NormalizedProject(project_id=project.project_id, scientific_content=content)


def normalize_scenario_snapshot(
    source_project: SystemProject,
    calculation_project: SystemProject,
    scenario_id: str,
) -> NormalizedScenario:
    """Normalize one resolved scenario with its applicable source pins."""
    if source_project.project_id != calculation_project.project_id:
        raise ValueError("source and calculation project IDs do not match")
    source_scenario = _select_scenario(source_project, scenario_id, "source")
    calculation_scenario = _select_scenario(
        calculation_project, scenario_id, "calculation"
    )
    if tuple(record_references(calculation_scenario.system)):
        raise ValueError("calculation scenario contains unresolved catalog references")
    manifests = _applicable_manifests(source_project, source_scenario)
    model_policy = _applicable_model_policy(source_project, source_scenario)
    pairs = [
        ("catalog_manifests", _normalize_value(manifests)),
        ("model_policy", _normalize_model(model_policy)),
        ("project_id", source_project.project_id),
        ("scenario", _normalize_model(calculation_scenario)),
    ]
    fit = getattr(getattr(source_scenario, "study", None), "fit", None)
    if fit is not None:
        datasets = getattr(source_project, "response_datasets", ())
        dataset = next(item for item in datasets if item.dataset_id == fit.dataset_id)
        pairs.append(("response_dataset", _normalize_model(dataset)))
    content = CanonicalObject(tuple(sorted(pairs)))
    return NormalizedScenario(
        project_id=source_project.project_id,
        scenario_id=scenario_id,
        scientific_content=content,
    )


def canonical_json_value(value: CanonicalValue) -> JsonValue:
    if isinstance(value, CanonicalObject):
        return {key: canonical_json_value(item) for key, item in value.items}
    if isinstance(value, tuple):
        return [canonical_json_value(item) for item in value]
    return value


def _select_scenario(
    project: SystemProject, scenario_id: str, project_role: str
) -> Scenario:
    matches = tuple(
        scenario
        for scenario in project.scenarios
        if scenario.scenario_id == scenario_id
    )
    if not matches:
        raise ValueError(f"{project_role} scenario {scenario_id!r} was not found")
    if len(matches) != 1:
        raise ValueError(f"{project_role} scenario {scenario_id!r} is duplicated")
    return matches[0]


def _applicable_manifests(
    source_project: SystemProject, source_scenario: Scenario
) -> tuple[CatalogManifestReference, ...]:
    referenced_ids = {
        reference.catalog_id for reference in record_references(source_scenario.system)
    }
    manifests = {
        manifest.catalog_id: manifest for manifest in source_project.catalog_manifests
    }
    missing = sorted(referenced_ids - manifests.keys())
    if missing:
        raise ValueError(f"selected scenario references undeclared catalogs: {missing}")
    return tuple(manifests[catalog_id] for catalog_id in sorted(referenced_ids))


def _applicable_model_policy(
    source_project: SystemProject, source_scenario: Scenario
) -> ModelPolicy:
    model_ids = set(SYSTEM_MODEL_IDS)
    model_ids.update(
        model_id for model_id, _ in selected_model_versions(source_scenario.system)
    )
    study = getattr(source_scenario, "study", None)
    if study is not None:
        for request in (
            study.device,
            study.fit,
            study.circulation,
            study.envelope,
            study.cost,
        ):
            if request is not None:
                model_ids.add(request.model_id)
    pinned_versions = source_project.model_policy.model_versions
    missing = sorted(model_ids - pinned_versions.keys())
    if missing:
        raise ValueError(f"selected scenario models are not pinned: {missing}")
    versions = {model_id: pinned_versions[model_id] for model_id in sorted(model_ids)}
    return source_project.model_policy.model_copy(update={"model_versions": versions})


def _normalize_model(
    model: FrozenContract,
    *,
    retain_invalid_units: bool = False,
) -> CanonicalObject:
    if isinstance(model, (PlateResponseDataset, MxcResponseDataset)):
        return normalize_response_dataset(model)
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
        pairs.append(
            (
                name,
                _normalize_value(
                    value,
                    name in policy.ordered,
                    retain_invalid_units=retain_invalid_units,
                ),
            )
        )
    return CanonicalObject(tuple(sorted(pairs)))


def _normalize_value(
    value: object,
    preserve_order: bool = False,
    *,
    retain_invalid_units: bool = False,
) -> CanonicalValue:
    if isinstance(value, QuantityValue):
        try:
            magnitude, unit = normalize_to_supported_si(float(value.value), value.unit)
        except UnitConversionError:
            if not retain_invalid_units:
                raise
            return (
                ("unit_authored", value.unit),
                ("unit_status", "invalid"),
                ("value_authored", float(value.value)),
            )
        return (("unit_canonical", unit), ("value_canonical", magnitude))
    if isinstance(value, FrozenContract):
        return _normalize_model(value, retain_invalid_units=retain_invalid_units)
    if isinstance(value, Enum):
        return str(value.value)
    if isinstance(value, Mapping):
        return CanonicalObject(
            tuple(
                sorted(
                    (
                        str(key),
                        _normalize_value(
                            item,
                            retain_invalid_units=retain_invalid_units,
                        ),
                    )
                    for key, item in value.items()
                )
            )
        )
    if isinstance(value, Sequence) and not isinstance(value, (str, bytes)):
        items = tuple(
            _normalize_value(item, retain_invalid_units=retain_invalid_units)
            for item in value
        )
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
