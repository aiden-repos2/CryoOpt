"""Fingerprint model inputs and verify saved files."""

from collections.abc import Mapping

from cryoopt.io.fingerprint_encoding import canonical_json_fingerprint


def scientific_payload_fingerprint(payload: object) -> str:
    """Hash calculation-affecting content with canonical binary64 encoding."""
    return canonical_json_fingerprint(payload)


def document_checksum(
    payload: Mapping[str, object], *, integrity_field: str = "artifact_hash"
) -> str:
    """Exclude the checksum itself when hashing a document."""
    if not integrity_field:
        raise ValueError("integrity_field must be nonempty")
    content = {key: value for key, value in payload.items() if key != integrity_field}
    return canonical_json_fingerprint(content)
