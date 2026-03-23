"""Project-level canonical scientific-input identity."""

from cryoopt.domain.project import CanonicalObject, CanonicalValue, NormalizedProject
from cryoopt.io.run_fingerprints import scientific_payload_fingerprint
from cryoopt.json_types import JsonValue
from cryoopt.version import FINGERPRINT_POLICY


def input_fingerprint(project: NormalizedProject) -> str:
    payload = _json_value(project.scientific_content)
    return scientific_payload_fingerprint(payload)


def fingerprint_document(project: NormalizedProject) -> dict[str, str]:
    return {"algorithm": FINGERPRINT_POLICY, "sha256": input_fingerprint(project)}


def _json_value(value: CanonicalValue) -> JsonValue:
    if isinstance(value, CanonicalObject):
        return {key: _json_value(item) for key, item in value.items}
    if isinstance(value, tuple):
        return [_json_value(item) for item in value]
    return value
