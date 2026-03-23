from cryoopt.io.run_fingerprints import (
    document_checksum,
    scientific_payload_fingerprint,
)
from cryoopt.version import (
    CATALOG_HASH_POLICY,
    DIFF_FINGERPRINT_POLICY,
    DOCUMENT_HASH_POLICY,
    FINGERPRINT_POLICY,
    PROJECT_FINGERPRINT_POLICY,
    RESULT_FINGERPRINT_POLICY,
    SCENARIO_FINGERPRINT_POLICY,
)


def test_identity_policies_are_explicit_and_compatibility_alias_is_project() -> None:
    assert PROJECT_FINGERPRINT_POLICY == "sha256-f64-project-v1"
    assert SCENARIO_FINGERPRINT_POLICY == "sha256-f64-scenario-v1"
    assert RESULT_FINGERPRINT_POLICY == "sha256-f64-result-v1"
    assert DIFF_FINGERPRINT_POLICY == "sha256-f64-comparison-v1"
    assert DOCUMENT_HASH_POLICY == "sha256-json-artifact-v1"
    assert CATALOG_HASH_POLICY == "sha256-json-catalog-v1"
    assert FINGERPRINT_POLICY == PROJECT_FINGERPRINT_POLICY


def test_scientific_payload_hash_ignores_mapping_insertion_order() -> None:
    first = {"stage": "mixing", "power_w": 0.001}
    second = {"power_w": 0.001, "stage": "mixing"}

    assert scientific_payload_fingerprint(first) == scientific_payload_fingerprint(
        second
    )


def test_document_hash_excludes_only_named_integrity_field_without_mutation() -> None:
    payload = {
        "artifact_hash": "sha256:" + "0" * 64,
        "nested": {"artifact_hash": "scientific-content"},
        "value": 1.0,
    }
    original = dict(payload)
    expected = scientific_payload_fingerprint(
        {"nested": {"artifact_hash": "scientific-content"}, "value": 1.0}
    )

    assert document_checksum(payload) == expected
    assert payload == original


def test_document_hash_can_name_an_alternate_integrity_field() -> None:
    payload = {"content_hash": "pending", "record": {"id": "copper"}}

    assert document_checksum(
        payload, integrity_field="content_hash"
    ) == scientific_payload_fingerprint({"record": {"id": "copper"}})
