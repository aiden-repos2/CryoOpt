import json
from copy import deepcopy

from cryoopt.application.validate_project import validate_project_bytes


def _validate(document: dict[str, object]) -> str:
    data = json.dumps(document, allow_nan=False).encode()
    fingerprint = validate_project_bytes(data).input_fingerprint
    assert fingerprint is not None
    return fingerprint


def test_metadata_does_not_change_scientific_identity(reference_bytes: bytes) -> None:
    original = json.loads(reference_bytes)
    changed = json.loads(reference_bytes)
    changed["metadata"]["title"] = "A renamed project"
    changed["display_preferences"] = {"power_unit": "mW"}

    assert _validate(original) == _validate(changed)


def test_reference_project_retains_existing_digest(reference_bytes: bytes) -> None:
    document = json.loads(reference_bytes)

    assert _validate(document) == (
        "sha256:5e1a7410abcbcca0e142fe210f4e236d1b29c26a7b634a760588b5474b5bea29"
    )


def test_equivalent_units_have_same_identity(reference_bytes: bytes) -> None:
    original = json.loads(reference_bytes)
    changed = json.loads(reference_bytes)
    path = changed["scenarios"][0]["system"]["thermal_paths"][0]
    path["length"] = {"value": 100.0, "unit": "cm"}
    path["area"] = {"value": 1.0, "unit": "cm^2"}
    source = changed["scenarios"][0]["system"]["heat_sources"][0]
    source["power"] = {"value": 1.04, "unit": "mW"}

    assert _validate(original) == _validate(changed)


def test_scientific_change_changes_identity(reference_bytes: bytes) -> None:
    original = json.loads(reference_bytes)
    changed = json.loads(reference_bytes)
    changed["scenarios"][0]["system"]["heat_sources"][0]["power"]["value"] = 0.002

    assert _validate(original) != _validate(changed)


def test_unordered_components_use_semantic_ids(reference_bytes: bytes) -> None:
    original = json.loads(reference_bytes)
    paths = original["scenarios"][0]["system"]["thermal_paths"]
    second_path = deepcopy(paths[0])
    second_path["path_id"] = "support-2"
    second_path["area"] = {"value": 0.5, "unit": "cm^2"}
    paths.append(second_path)

    reordered = deepcopy(original)
    reordered_paths = reordered["scenarios"][0]["system"]["thermal_paths"]
    reordered_paths.reverse()

    assert _validate(original) == _validate(reordered)


def test_conductive_endpoint_order_does_not_change_identity(
    reference_bytes: bytes,
) -> None:
    original = json.loads(reference_bytes)
    swapped = deepcopy(original)
    path = swapped["scenarios"][0]["system"]["thermal_paths"][0]
    path["node_a"], path["node_b"] = path["node_b"], path["node_a"]

    assert _validate(original) == _validate(swapped)
