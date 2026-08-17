"""Canonical SI identity for measured response datasets."""

from cryoopt.contracts.response_datasets import (
    MxcResponseDataset,
    PlateResponseDataset,
)
from cryoopt.domain.project import CanonicalObject, CanonicalValue
from cryoopt.units import to_si


def normalize_response_dataset(
    dataset: PlateResponseDataset | MxcResponseDataset,
) -> CanonicalObject:
    fields: dict[str, CanonicalValue] = {
        "kind": dataset.kind,
        "dataset_id": dataset.dataset_id,
        "dataset_version": dataset.dataset_version,
        "installation_id": dataset.installation_id,
        "operating_configuration_id": dataset.operating_configuration_id,
        "operating_state_id": dataset.operating_state_id,
        "target_stage_id": dataset.target_stage_id,
        "load_reference": dataset.load_reference,
        "load_zero_reference": dataset.load_zero_reference,
        "held_constant_conditions": tuple(sorted(dataset.held_constant_conditions)),
        "temperature_unit": "K",
    }
    if isinstance(dataset, PlateResponseDataset):
        fields.update(
            q50_unit="W",
            q4_unit="W",
            domain=_object(
                q50_min=_power(dataset.domain.q50_min, dataset.q50_unit),
                q50_max=_power(dataset.domain.q50_max, dataset.q50_unit),
                q4_min=_power(dataset.domain.q4_min, dataset.q4_unit),
                q4_max=_power(dataset.domain.q4_max, dataset.q4_unit),
            ),
            points=tuple(
                _object(
                    point_id=point.point_id,
                    role=point.role,
                    q50=_power(point.q50, dataset.q50_unit),
                    q4=_power(point.q4, dataset.q4_unit),
                    temperature=to_si(
                        float(point.temperature), dataset.temperature_unit, "K"
                    ),
                )
                for point in sorted(dataset.points, key=lambda item: item.point_id)
            ),
        )
    else:
        fields.update(
            power_unit="W",
            domain=_object(
                power_min=_power(dataset.domain.power_min, dataset.power_unit),
                power_max=_power(dataset.domain.power_max, dataset.power_unit),
            ),
            points=tuple(
                _object(
                    point_id=point.point_id,
                    role=point.role,
                    applied_power=_power(point.applied_power, dataset.power_unit),
                    temperature=to_si(
                        float(point.temperature), dataset.temperature_unit, "K"
                    ),
                )
                for point in sorted(dataset.points, key=lambda item: item.point_id)
            ),
        )
    return _object(**fields)


def _power(value: float, unit: str) -> float:
    return to_si(float(value), unit, "W")


def _object(**fields: CanonicalValue) -> CanonicalObject:
    return CanonicalObject(tuple(sorted(fields.items())))
