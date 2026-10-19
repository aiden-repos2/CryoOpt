"""Heat-source contract to SI-domain mappings."""

from cryoopt.contracts.heat_sources import (
    CountedEmpiricalHeatSource as CountedEmpiricalHeatSourceContract,
)
from cryoopt.contracts.heat_sources import (
    DcI2RSource as DcI2RSourceContract,
)
from cryoopt.contracts.heat_sources import DcViSource as DcViSourceContract
from cryoopt.contracts.heat_sources import (
    EmpiricalHeatSource as EmpiricalHeatSourceContract,
)
from cryoopt.contracts.heat_sources import FixedHeatSource as FixedHeatSourceContract
from cryoopt.contracts.heat_sources import HeatSource as HeatSourceContract
from cryoopt.domain.sources import (
    CountedEmpiricalHeatSource,
    DcI2RSource,
    DcViSource,
    DepositionFraction,
    EmpiricalHeatSource,
    FixedHeatSource,
    HeatSource,
    MeasuredRealPowerSource,
    OriginKind,
)


def normalize_heat_source(source: HeatSourceContract) -> HeatSource:
    origin = OriginKind(source.origin_kind.value)
    if isinstance(source, FixedHeatSourceContract):
        return FixedHeatSource(
            source_id=source.source_id,
            model_id=source.model_id,
            model_version=source.model_version,
            receiving_stage_id=source.receiving_stage_id,
            power_w=source.power.to_si("W"),
            category=source.category,
            origin_kind=origin,
            source_note=source.source_note,
        )
    if isinstance(source, EmpiricalHeatSourceContract):
        return EmpiricalHeatSource(
            source_id=source.source_id,
            model_id=source.model_id,
            model_version=source.model_version,
            receiving_stage_id=source.receiving_stage_id,
            power_w=source.power.to_si("W"),
            category=source.category,
            origin_kind=origin,
            source_note=source.source_note,
            validity_conditions=tuple(sorted(source.validity_conditions)),
        )
    if isinstance(source, CountedEmpiricalHeatSourceContract):
        return CountedEmpiricalHeatSource(
            source_id=source.source_id,
            model_id=source.model_id,
            model_version=source.model_version,
            receiving_stage_id=source.receiving_stage_id,
            power_per_line_w=source.power_per_line.to_si("W"),
            count=int(source.count),
            category=source.category,
            origin_kind=origin,
            source_note=source.source_note,
            validity_conditions=tuple(sorted(source.validity_conditions)),
        )
    deposition = tuple(
        sorted(
            (
                DepositionFraction(
                    stage_id=item.stage_id,
                    fraction=float(item.fraction),
                )
                for item in source.deposition
            ),
            key=lambda item: item.stage_id,
        )
    )
    if isinstance(source, DcI2RSourceContract):
        return DcI2RSource(
            source_id=source.source_id,
            model_id=source.model_id,
            model_version=source.model_version,
            deposition=deposition,
            origin_kind=origin,
            source_note=source.source_note,
            current_a=source.current.to_si("A"),
            resistance_ohm=source.resistance.to_si("ohm"),
            duty_factor=float(source.duty_factor),
        )
    if isinstance(source, DcViSourceContract):
        return DcViSource(
            source_id=source.source_id,
            model_id=source.model_id,
            model_version=source.model_version,
            deposition=deposition,
            origin_kind=origin,
            source_note=source.source_note,
            voltage_v=source.voltage.to_si("V"),
            current_a=source.current.to_si("A"),
            duty_factor=float(source.duty_factor),
        )
    return MeasuredRealPowerSource(
        source_id=source.source_id,
        model_id=source.model_id,
        model_version=source.model_version,
        deposition=deposition,
        origin_kind=origin,
        source_note=source.source_note,
        average_power_w=source.average_power.to_si("W"),
    )
