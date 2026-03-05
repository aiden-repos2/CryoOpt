"""Catalog-record references nested inside project contracts."""

from collections.abc import Iterator

from cryoopt.contracts.base import FrozenContract
from cryoopt.contracts.catalog import RecordReference


def record_references(value: object) -> Iterator[RecordReference]:
    if isinstance(value, RecordReference):
        yield value
    elif isinstance(value, FrozenContract):
        for field_name in type(value).model_fields:
            yield from record_references(getattr(value, field_name))
    elif isinstance(value, dict):
        for item in value.values():
            yield from record_references(item)
    elif isinstance(value, (tuple, list)):
        for item in value:
            yield from record_references(item)
