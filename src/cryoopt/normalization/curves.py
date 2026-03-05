"""Curve contract to SI-domain mappings."""

from cryoopt.contracts.capacity import (
    ConstantCapacity as CapacityConstantContract,
)
from cryoopt.contracts.capacity import (
    TabulatedCapacity as CapacityTableContract,
)
from cryoopt.contracts.material_records import (
    ConstantConductivity as ConductivityConstantContract,
)
from cryoopt.contracts.material_records import (
    TabulatedConductivity as ConductivityTableContract,
)
from cryoopt.contracts.material_records import TemperatureDomain
from cryoopt.domain.curves import (
    CapacityCurve,
    CapacityKnot,
    ConductivityCurve,
    ConductivityKnot,
    ConstantCapacity,
    ConstantConductivity,
    TabulatedCapacity,
    TabulatedConductivity,
    TemperatureRange,
)


def normalize_temperature_range(domain: TemperatureDomain) -> TemperatureRange:
    return TemperatureRange(
        minimum_k=domain.minimum.to_temperature_k(),
        maximum_k=domain.maximum.to_temperature_k(),
    )


def normalize_capacity_curve(
    curve: CapacityConstantContract | CapacityTableContract,
) -> CapacityCurve:
    if isinstance(curve, CapacityConstantContract):
        return ConstantCapacity(
            capacity_w=curve.capacity.to_si("W"),
            temperature_range=normalize_temperature_range(curve.temperature_domain),
        )
    return TabulatedCapacity(
        knots=tuple(
            CapacityKnot(
                temperature_k=knot.temperature.to_temperature_k(),
                capacity_w=knot.capacity.to_si("W"),
            )
            for knot in curve.knots
        )
    )


def normalize_conductivity_curve(
    curve: ConductivityConstantContract | ConductivityTableContract,
) -> ConductivityCurve:
    if isinstance(curve, ConductivityConstantContract):
        return ConstantConductivity(
            conductivity_w_m_k=curve.conductivity.to_si("W/(m*K)"),
            temperature_range=normalize_temperature_range(curve.temperature_domain),
        )
    return TabulatedConductivity(
        knots=tuple(
            ConductivityKnot(
                temperature_k=knot.temperature.to_temperature_k(),
                conductivity_w_m_k=knot.conductivity.to_si("W/(m*K)"),
            )
            for knot in curve.knots
        )
    )
