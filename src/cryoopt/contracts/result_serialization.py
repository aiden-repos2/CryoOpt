"""Keep required result nulls while retaining the optional-field omission policy."""

from collections.abc import Mapping, Sequence
from typing import cast

from cryoopt.contracts.base import FrozenContract
from cryoopt.json_types import JsonValue


def result_json_payload(result: FrozenContract) -> dict[str, JsonValue]:
    payload = cast(
        dict[str, JsonValue], result.model_dump(mode="json", exclude_none=False)
    )
    _omit_optional_nulls(result, payload)
    return payload


def _omit_optional_nulls(source: object, payload: JsonValue) -> None:
    if isinstance(source, FrozenContract) and isinstance(payload, dict):
        for name, field in type(source).model_fields.items():
            if name not in payload:
                continue
            if payload[name] is None and not field.is_required():
                del payload[name]
            else:
                _omit_optional_nulls(getattr(source, name), payload[name])
    elif isinstance(source, Mapping) and isinstance(payload, dict):
        # Keep explicit nulls in user-provided JSON.
        for key, value in payload.items():
            _omit_optional_nulls(source.get(key), value)
    elif isinstance(source, Sequence) and isinstance(payload, list):
        for original, value in zip(source, payload, strict=True):
            _omit_optional_nulls(original, value)
