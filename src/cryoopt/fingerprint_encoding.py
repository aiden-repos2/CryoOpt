"""Strict canonical JSON encoding for stable SHA-256 identities."""

import hashlib
import json
import math
import struct
import unicodedata
from collections.abc import Mapping


def canonical_json_bytes(value: object) -> bytes:
    """Encode a JSON value using CryoOpt's exact binary64 rules."""
    return _encode(value).encode("utf-8")


def canonical_json_fingerprint(value: object) -> str:
    digest = hashlib.sha256(canonical_json_bytes(value)).hexdigest()
    return f"sha256:{digest}"


def _encode(value: object) -> str:
    if value is None:
        return "null"
    if type(value) is bool:
        return "true" if value else "false"
    if type(value) is str:
        return _encode_string(value)
    if type(value) is int:
        return str(value)
    if type(value) is float:
        return _encode_float(value)
    if isinstance(value, Mapping):
        return _encode_mapping(value)
    if isinstance(value, list):
        return "[" + ",".join(_encode(item) for item in value) + "]"
    raise TypeError(f"unsupported canonical JSON type: {type(value).__name__}")


def _encode_string(value: str) -> str:
    normalized = unicodedata.normalize("NFC", value)
    return json.dumps(normalized, ensure_ascii=False)


def _encode_float(value: float) -> str:
    if not math.isfinite(value):
        raise ValueError("canonical JSON requires finite binary64 values")
    normalized = 0.0 if value == 0.0 else value
    bits = struct.pack(">d", normalized).hex()
    return _encode_string(f"f64:{bits}")


def _encode_mapping(value: Mapping[object, object]) -> str:
    items: list[tuple[str, object]] = []
    normalized_keys: set[str] = set()
    for key, item in value.items():
        if type(key) is not str:
            raise TypeError("canonical JSON object keys must be strings")
        normalized_key = unicodedata.normalize("NFC", key)
        if normalized_key in normalized_keys:
            message = "canonical JSON object keys collide after NFC normalization"
            raise ValueError(message)
        normalized_keys.add(normalized_key)
        items.append((normalized_key, item))
    items.sort(key=lambda pair: pair[0])
    encoded = (f"{_encode_string(key)}:{_encode(item)}" for key, item in items)
    return "{" + ",".join(encoded) + "}"


__all__ = ["canonical_json_bytes", "canonical_json_fingerprint"]
