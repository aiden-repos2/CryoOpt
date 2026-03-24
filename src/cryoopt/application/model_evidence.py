"""Build run evidence snapshots from the packaged draft manifest."""

from collections.abc import Mapping
from importlib.resources import files
from typing import Literal, Self

from pydantic import BaseModel, ConfigDict, Field, ValidationError, model_validator

from cryoopt.contracts.identifiers import (
    EvidenceId,
    ModelId,
    Sha256Digest,
    Version,
)
from cryoopt.contracts.provenance import EvidenceReference, EvidenceStatus
from cryoopt.contracts.run import ModelEvidenceSnapshot

_RESOURCE_NAME = "model_evidence.v1.json"
_NOTE = "Packaged evidence manifest is invalid."


class ModelEvidenceUnavailableError(ValueError):
    """A selected model/version has no exact packaged evidence record."""


class PackagedEvidenceError(RuntimeError):
    """The trusted packaged evidence resource is absent or malformed."""


class _ResourceModel(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True, strict=True)


class _ModelCardEntry(_ResourceModel):
    model_id: ModelId
    model_version: Version
    card_version: Version
    card_hash: Sha256Digest
    applicability_note: str = Field(min_length=1, max_length=1000)


class _EvidenceManifest(_ResourceModel):
    resource_schema_version: Literal[1]
    source_manifest_id: EvidenceId
    source_manifest_version: Version
    source_hash: Sha256Digest
    evidence_status: Literal["not_assessed"]
    review_decision: Literal["pending"]
    models: tuple[_ModelCardEntry, ...] = Field(min_length=1)

    @model_validator(mode="after")
    def require_canonical_models(self) -> Self:
        model_ids = tuple(item.model_id for item in self.models)
        if model_ids != tuple(sorted(set(model_ids))):
            raise ValueError("packaged evidence models must be unique and sorted")
        return self


def load_model_evidence_snapshots(
    model_versions: Mapping[str, str],
) -> tuple[ModelEvidenceSnapshot, ...]:
    """Return exact, ordered draft evidence for the selected model versions."""
    manifest = _load_manifest()
    available = {item.model_id: item for item in manifest.models}
    snapshots = []
    for model_id, model_version in sorted(model_versions.items()):
        entry = available.get(model_id)
        if entry is None or entry.model_version != model_version:
            raise ModelEvidenceUnavailableError(
                f"No packaged evidence for {model_id}@{model_version}."
            )
        snapshots.append(
            ModelEvidenceSnapshot(
                model_id=entry.model_id,
                model_version=entry.model_version,
                model_card=EvidenceReference(
                    evidence_id=entry.model_id,
                    version=entry.card_version,
                    artifact_hash=entry.card_hash,
                    status=EvidenceStatus.NOT_ASSESSED,
                    applicability_note=entry.applicability_note,
                ),
                validation_evidence=(),
            )
        )
    return tuple(snapshots)


def _load_manifest() -> _EvidenceManifest:
    try:
        payload = files("cryoopt").joinpath("resources", _RESOURCE_NAME).read_bytes()
    except OSError as exc:
        message = "Packaged evidence manifest is unavailable."
        raise PackagedEvidenceError(message) from exc
    try:
        return _EvidenceManifest.model_validate_json(payload, strict=True)
    except ValidationError as exc:
        raise PackagedEvidenceError(_NOTE) from exc
