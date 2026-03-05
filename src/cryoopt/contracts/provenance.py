"""Scientific evidence and review metadata contracts."""

from datetime import date
from enum import StrEnum

from pydantic import Field

from cryoopt.contracts.base import CheckedRecord
from cryoopt.contracts.identifiers import (
    EvidenceId,
    Identifier,
    Version,
)


class EvidenceStatus(StrEnum):
    VALIDATED = "validated"
    VERIFIED = "verified"
    UNREVIEWED = "unreviewed"
    NOT_ASSESSED = "not_assessed"


class ReviewDecision(StrEnum):
    APPROVED = "approved"
    PENDING = "pending"
    QUARANTINED = "quarantined"
    REJECTED = "rejected"


class ReviewReference(CheckedRecord):
    review_id: Identifier
    checklist_version: Version
    decision: ReviewDecision
    reviewer: str = Field(min_length=1, max_length=200)
    review_date: date


class EvidenceReference(CheckedRecord):
    evidence_id: EvidenceId
    version: Version
    status: EvidenceStatus
    applicability_note: str = Field(min_length=1, max_length=1000)
