"""Build exact consumed-catalog snapshots for persisted runs."""

from cryoopt.catalogs.project_resolution import CatalogResolutionTraceEntry
from cryoopt.catalogs.registry import CatalogRegistry
from cryoopt.contracts.catalog import CatalogManifestReference
from cryoopt.contracts.project import SystemProject
from cryoopt.contracts.provenance import EvidenceStatus, ReviewDecision
from cryoopt.contracts.run import CatalogSnapshotEntry
from cryoopt.io.run_fingerprints import scientific_payload_fingerprint

_EVIDENCE_ORDER = {
    EvidenceStatus.NOT_ASSESSED: 0,
    EvidenceStatus.UNREVIEWED: 1,
    EvidenceStatus.VERIFIED: 2,
    EvidenceStatus.VALIDATED: 3,
}


class RunProvenanceError(RuntimeError):
    """A verified resolution trace cannot be reconstructed exactly."""


def build_catalog_snapshot(
    project: SystemProject,
    registry: CatalogRegistry,
    trace: tuple[CatalogResolutionTraceEntry, ...],
) -> tuple[CatalogSnapshotEntry, ...]:
    """Pin every consumed catalog record once in canonical order."""
    manifests = {item.catalog_id: item for item in project.catalog_manifests}
    keys = sorted(
        {
            (item.catalog_id, item.record_id, item.record_version)
            for item in trace
        }
    )
    entries = tuple(
        _snapshot_entry(registry, manifests, *key) for key in keys
    )
    return entries


def _snapshot_entry(
    registry: CatalogRegistry,
    manifests: dict[str, CatalogManifestReference],
    catalog_id: str,
    record_id: str,
    record_version: str,
) -> CatalogSnapshotEntry:
    manifest = manifests.get(catalog_id)
    if manifest is None:
        raise RunProvenanceError("resolution trace references an undeclared catalog")
    snapshot = registry.verify_manifest(manifest)
    matches = tuple(
        item
        for item in snapshot.records
        if item.record.record_id == record_id
        and item.record.record_version == record_version
    )
    if len(matches) != 1:
        raise RunProvenanceError("resolution trace record is not uniquely registered")
    catalog_entry = matches[0]
    record_payload = catalog_entry.record.model_dump(mode="json", exclude_none=True)
    return CatalogSnapshotEntry(
        catalog_id=catalog_id,
        catalog_version=manifest.catalog_version,
        manifest_hash=manifest.content_hash,
        record_id=record_id,
        record_version=record_version,
        record_hash=scientific_payload_fingerprint(record_payload),
        record_snapshot=record_payload,
        evidence_status=_record_evidence_status(
            manifest.expected_evidence_status,
            catalog_entry.review_decision,
        ),
        licensing_status=manifest.expected_licensing_status,
    )


def _record_evidence_status(
    expected: EvidenceStatus,
    review: ReviewDecision,
) -> EvidenceStatus:
    if review is ReviewDecision.APPROVED:
        return expected
    if review is ReviewDecision.PENDING:
        return min(
            expected,
            EvidenceStatus.UNREVIEWED,
            key=lambda value: _EVIDENCE_ORDER[value],
        )
    raise RunProvenanceError("blocked catalog records cannot enter a run")


__all__ = ["RunProvenanceError", "build_catalog_snapshot"]
