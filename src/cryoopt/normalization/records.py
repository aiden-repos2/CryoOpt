"""Inline record contract to SI-domain mappings."""

from dataclasses import replace

from cryoopt.contracts.capacity import (
    CapacitySelection as CapacitySelectionContract,
)
from cryoopt.contracts.capacity import InlineCapacityRecord
from cryoopt.contracts.material_records import InlineMaterialRecord
from cryoopt.contracts.thermal_paths import InlineRadiationRecord
from cryoopt.domain.records import (
    AccountingClass,
    CapacityBasis,
    CapacityRecord,
    CapacitySelection,
    MaterialRecord,
    RadiationRecord,
)
from cryoopt.normalization.curves import (
    normalize_capacity_curve,
    normalize_conductivity_curve,
    normalize_temperature_range,
)
from cryoopt.normalization.errors import NormalizationError
from cryoopt.normalization.record_hashes import record_content_hash


def normalize_capacity_selection(
    selection: CapacitySelectionContract,
) -> CapacitySelection:
    if not isinstance(selection.record, InlineCapacityRecord):
        raise NormalizationError(
            "capacity record must be resolved before normalization"
        )
    record = selection.record
    accounting = tuple(
        sorted(
            (owner_id, AccountingClass(value.value))
            for owner_id, value in selection.contribution_accounting.items()
        )
    )
    normalized_record = CapacityRecord(
        record_id=record.record_id,
        record_version=record.record_version,
        source_conditions=tuple(sorted(record.source_conditions)),
        capacity_basis=CapacityBasis(record.capacity_basis.value),
        baseline_configuration_id=record.baseline_configuration_id,
        held_constant_conditions=tuple(sorted(record.held_constant_conditions)),
        curve=normalize_capacity_curve(record.capacity_model),
    )
    normalized_record = replace(
        normalized_record, content_hash=record_content_hash(normalized_record)
    )
    return CapacitySelection(
        model_id=selection.model_id,
        model_version=selection.model_version,
        operating_configuration_id=selection.operating_configuration_id,
        record=normalized_record,
        contribution_accounting=accounting,
    )


def normalize_material_record(record: InlineMaterialRecord) -> MaterialRecord:
    normalized = MaterialRecord(
        record_id=record.record_id,
        record_version=record.record_version,
        source_conditions=tuple(sorted(record.source_conditions)),
        material_grade=record.material_grade,
        curve=normalize_conductivity_curve(record.conductivity_model),
    )
    return replace(normalized, content_hash=record_content_hash(normalized))


def normalize_radiation_record(record: InlineRadiationRecord) -> RadiationRecord:
    normalized = RadiationRecord(
        record_id=record.record_id,
        record_version=record.record_version,
        source_conditions=tuple(sorted(record.source_conditions)),
        temperature_range=normalize_temperature_range(record.temperature_domain),
    )
    return replace(normalized, content_hash=record_content_hash(normalized))
