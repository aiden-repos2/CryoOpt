"""Result references to normalized scientific records."""

from cryoopt.contracts.contributions import ResolvedDataReference
from cryoopt.domain.cables import CableRecord
from cryoopt.domain.records import CapacityRecord, MaterialRecord, RadiationRecord

type NormalizedRecord = (
    CableRecord | CapacityRecord | MaterialRecord | RadiationRecord
)


def data_reference(record: NormalizedRecord) -> ResolvedDataReference:
    return ResolvedDataReference(
        record_id=record.record_id,
        record_version=record.record_version,
        content_hash=record.content_hash,
    )
