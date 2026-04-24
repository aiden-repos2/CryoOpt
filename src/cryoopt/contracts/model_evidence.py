"""Typed shape of the packaged model-evidence manifest."""

from typing import Literal, Self

from pydantic import Field, model_validator

from cryoopt.contracts.base import FrozenContract
from cryoopt.contracts.identifiers import EvidenceId, ModelId, Sha256Digest, Version


class PackagedModelCard(FrozenContract):
    model_id: ModelId
    model_version: Version
    card_version: Version
    card_hash: Sha256Digest
    applicability_note: str = Field(min_length=1, max_length=1000)


class ModelEvidenceManifest(FrozenContract):
    resource_schema_version: Literal[1]
    source_manifest_id: EvidenceId
    source_manifest_version: Version
    evidence_status: Literal["not_assessed"]
    review_decision: Literal["pending"]
    models: tuple[PackagedModelCard, ...] = Field(min_length=1)

    @model_validator(mode="after")
    def require_canonical_models(self) -> Self:
        model_ids = tuple(item.model_id for item in self.models)
        if model_ids != tuple(sorted(set(model_ids))):
            raise ValueError("packaged evidence models must be unique and sorted")
        return self


__all__ = ["ModelEvidenceManifest", "PackagedModelCard"]
