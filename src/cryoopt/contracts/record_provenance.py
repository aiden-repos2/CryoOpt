"""Supplied source, rights, and review metadata for scientific records."""

from datetime import date
from typing import Annotated, Literal

from pydantic import Field, StringConstraints

from cryoopt.contracts.base import FrozenContract
from cryoopt.contracts.provenance import ReviewReference
from cryoopt.contracts.uncertainty import UncertaintyStatement

AuthorName = Annotated[str, StringConstraints(min_length=1, max_length=300)]


class SourceCitation(FrozenContract):
    citation: str = Field(min_length=1, max_length=10_000)
    source_type: Literal[
        "primary_literature", "thesis", "standard", "manufacturer", "repository",
        "laboratory", "secondary_compilation", "engineering_estimate", "unknown",
    ] = "unknown"
    title: str | None = Field(default=None, min_length=1, max_length=1000)
    authors: tuple[AuthorName, ...] = Field(default=(), max_length=100)
    organization: str | None = Field(default=None, min_length=1, max_length=1000)
    publisher: str | None = Field(default=None, min_length=1, max_length=1000)
    persistent_id: str | None = Field(default=None, min_length=1, max_length=1000)
    url: str | None = Field(default=None, min_length=1, max_length=2000)
    retrieved_date: date | None = None
    locator: str | None = Field(default=None, min_length=1, max_length=2000)


class SourceLicense(FrozenContract):
    identifier: str | None = Field(default=None, min_length=1, max_length=300)
    url: str | None = Field(default=None, min_length=1, max_length=2000)
    copyright_holder: str | None = Field(default=None, min_length=1, max_length=1000)
    attribution: str | None = Field(default=None, min_length=1, max_length=10_000)
    conditions: str | None = Field(default=None, min_length=1, max_length=10_000)
    note: str | None = Field(default=None, min_length=1, max_length=3000)
    redistribution: Literal[
        "allowed", "metadata_only", "user_supplied", "permission_required",
        "prohibited", "unknown",
    ] = "unknown"


class RecordProvenance(FrozenContract):
    citations: tuple[SourceCitation, ...] = Field(default=(), max_length=100)
    license: SourceLicense | None = None
    uncertainties: tuple[UncertaintyStatement, ...] = Field(default=(), max_length=1000)
    reviews: tuple[ReviewReference, ...] = Field(default=(), max_length=100)
    note: str | None = Field(default=None, min_length=1, max_length=3000)


__all__ = ["RecordProvenance", "SourceCitation", "SourceLicense"]
