"""Freeze nested values when creating or copying a saved record."""

from collections.abc import Mapping
from typing import Any, Self

from pydantic import BaseModel, ConfigDict, Field

from cryoopt.contracts.identifiers import Sha256Digest
from cryoopt.immutable import deep_freeze


class FrozenContract(BaseModel):
    model_config = ConfigDict(
        extra="forbid",
        frozen=True,
        strict=True,
        validate_default=True,
    )

    def model_post_init(self, context: Any) -> None:
        for field_name in type(self).model_fields:
            value = getattr(self, field_name)
            object.__setattr__(self, field_name, deep_freeze(value))

    def model_copy(
        self,
        *,
        update: Mapping[str, Any] | None = None,
        deep: bool = False,
    ) -> Self:
        if update is None:
            return super().model_copy(deep=deep)
        values = {
            field_name: getattr(self, field_name)
            for field_name in type(self).model_fields
        }
        values.update(update)
        return type(self).model_validate(values)


class CheckedRecord(FrozenContract):
    # Existing JSON files use this field name in the checksum policy.
    artifact_hash: Sha256Digest = Field(title="Checksum")

    @property
    def checksum(self) -> str:
        return self.artifact_hash
