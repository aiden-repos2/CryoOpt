"""Cable contract to SI-domain mappings."""

from dataclasses import replace

from cryoopt.contracts.cables import CableAssembly as CableAssemblyContract
from cryoopt.contracts.cables import CableConstituent as CableConstituentContract
from cryoopt.contracts.cables import InlineCableRecord
from cryoopt.contracts.material_records import InlineMaterialRecord
from cryoopt.contracts.quantities import QuantityValue
from cryoopt.domain.cables import (
    CableAnchor,
    CableAssembly,
    CableConstituent,
    CableRecord,
    ElectricalMetric,
    RfTradeCase,
)
from cryoopt.normalization.errors import NormalizationError
from cryoopt.normalization.record_hashes import record_content_hash
from cryoopt.normalization.records import normalize_material_record


def normalize_cable(cable: CableAssemblyContract) -> CableAssembly:
    if not isinstance(cable.construction, InlineCableRecord):
        raise NormalizationError(f"cable record for {cable.cable_id} must be resolved")
    record = cable.construction
    construction = CableRecord(
        record_id=record.record_id,
        record_version=record.record_version,
        source_conditions=tuple(sorted(record.source_conditions)),
        constituents=tuple(
            sorted(
                (_normalize_constituent(item) for item in record.constituents),
                key=lambda item: item.constituent_id,
            )
        ),
        phase_velocity_m_s=_optional_si(record.phase_velocity, "m/s"),
        velocity_factor=(
            float(record.velocity_factor)
            if record.velocity_factor is not None
            else None
        ),
        attenuation_db_m=_optional_si(record.attenuation_rate, "dB/m"),
        attenuation_reference_frequency_hz=_optional_si(
            record.attenuation_reference_frequency, "Hz"
        ),
        attenuation_reference_temperature_k=(
            record.attenuation_reference_temperature.to_temperature_k()
            if record.attenuation_reference_temperature is not None
            else None
        ),
        attenuation_conditions=tuple(sorted(record.attenuation_conditions)),
    )
    construction = replace(
        construction, content_hash=record_content_hash(construction)
    )
    return CableAssembly(
        cable_id=cable.cable_id,
        model_id=cable.model_id,
        model_version=cable.model_version,
        count=int(cable.count),
        construction=construction,
        anchors=tuple(
            CableAnchor(
                node_id=anchor.node_id,
                path_position_m=anchor.path_position.to_si("m"),
            )
            for anchor in cable.anchors
        ),
        electrical_metric=(
            ElectricalMetric(
                frequency_hz=cable.electrical_metric.frequency.to_si("Hz"),
                reference_temperature_k=(
                    cable.electrical_metric.reference_temperature.to_temperature_k()
                ),
            )
            if cable.electrical_metric is not None
            else None
        ),
        rf_trade_case=(
            RfTradeCase(
                frequency_hz=cable.rf_trade_case.frequency.to_si("Hz"),
                input_power_w=_optional_si(cable.rf_trade_case.input_power, "W"),
            )
            if cable.rf_trade_case is not None
            else None
        ),
        connector_notes=tuple(sorted(cable.connector_notes)),
        omissions=tuple(sorted(cable.omissions)),
        thermalization_assumptions=tuple(sorted(cable.thermalization_assumptions)),
    )


def _normalize_constituent(item: CableConstituentContract) -> CableConstituent:
    if not isinstance(item.material, InlineMaterialRecord):
        raise NormalizationError(
            f"material record for {item.constituent_id} must be resolved"
        )
    return CableConstituent(
        constituent_id=item.constituent_id,
        multiplicity=int(item.multiplicity),
        cross_section_m2=item.cross_section.to_si("m^2"),
        material=normalize_material_record(item.material),
        density_kg_m3=_optional_si(item.density, "kg/m^3"),
    )


def _optional_si(quantity: QuantityValue | None, target_unit: str) -> float | None:
    if quantity is None:
        return None
    return quantity.to_si(target_unit)
