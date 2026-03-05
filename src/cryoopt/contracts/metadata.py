"""Descriptive project metadata and migration records."""

from datetime import UTC, datetime

from pydantic import Field, JsonValue, model_validator

from cryoopt.contracts.base import FrozenContract
from cryoopt.contracts.identifiers import ExtensionKey, Identifier
from cryoopt.contracts.immutable_mapping import FrozenMapping

Extensions = FrozenMapping[ExtensionKey, FrozenMapping[str, JsonValue]]


class Author(FrozenContract):
    name: str = Field(min_length=1, max_length=200)
    author_id: Identifier | None = None
    affiliation: str | None = Field(default=None, max_length=300)


class ProjectMetadata(FrozenContract):
    title: str = Field(min_length=1, max_length=300)
    description: str = Field(default="", max_length=5000)
    authors: tuple[Author, ...] = ()
    tags: tuple[Identifier, ...] = ()
    created_at: datetime | None = None
    modified_at: datetime | None = None
    source_note: str | None = Field(default=None, max_length=2000)

    @model_validator(mode="after")
    def require_utc_timestamps(self) -> "ProjectMetadata":
        for timestamp in (self.created_at, self.modified_at):
            if (
                timestamp is not None
                and timestamp.utcoffset() != UTC.utcoffset(timestamp)
            ):
                raise ValueError("project timestamps must use UTC")
        if self.created_at and self.modified_at and self.modified_at < self.created_at:
            raise ValueError("modified_at cannot precede created_at")
        return self


class MigrationRecord(FrozenContract):
    from_version: int = Field(ge=1)
    to_version: int = Field(ge=1)
    migration_id: Identifier
    applied_at: datetime

    @model_validator(mode="after")
    def require_sequential_utc_migration(self) -> "MigrationRecord":
        if self.to_version != self.from_version + 1:
            raise ValueError("schema migrations must be sequential")
        if self.applied_at.utcoffset() != UTC.utcoffset(self.applied_at):
            raise ValueError("migration timestamp must use UTC")
        return self
