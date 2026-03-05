"""Canonical scientific-input encoding and stable SHA-256 identity."""

import hashlib
import json
import struct
import unicodedata

from cryoopt.domain.project import CanonicalObject, CanonicalValue, NormalizedProject
from cryoopt.version import FINGERPRINT_POLICY


def input_fingerprint(project: NormalizedProject) -> str:
    payload = _encode(project.scientific_content).encode("utf-8")
    return f"sha256:{hashlib.sha256(payload).hexdigest()}"


def fingerprint_document(project: NormalizedProject) -> dict[str, str]:
    return {"algorithm": FINGERPRINT_POLICY, "sha256": input_fingerprint(project)}


def _encode(value: CanonicalValue) -> str:
    if value is None:
        return "null"
    if value is True:
        return "true"
    if value is False:
        return "false"
    if isinstance(value, str):
        return json.dumps(unicodedata.normalize("NFC", value), ensure_ascii=False)
    if isinstance(value, int):
        return str(value)
    if isinstance(value, float):
        normalized = 0.0 if value == 0.0 else value
        bits = struct.pack(">d", normalized).hex()
        return json.dumps(f"f64:{bits}")
    if isinstance(value, CanonicalObject):
        return (
            "{"
            + ",".join(f"{_encode(key)}:{_encode(item)}" for key, item in value.items)
            + "}"
        )
    return "[" + ",".join(_encode(item) for item in value) + "]"
