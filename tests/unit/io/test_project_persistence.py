import json
import os
from pathlib import Path
from typing import Any, cast

import pytest

from cryoopt.io.project_json import (
    ProjectJsonError,
    canonical_project_json,
    load_system_project,
    read_system_project,
    write_system_project,
)


def _document(reference_bytes: bytes) -> dict[str, Any]:
    return cast(dict[str, Any], json.loads(reference_bytes))


def test_public_project_load_and_canonical_bytes_round_trip(
    reference_bytes: bytes,
) -> None:
    project = load_system_project(reference_bytes)

    serialized = canonical_project_json(project)
    restored = load_system_project(serialized)

    assert restored == project
    assert canonical_project_json(restored) == serialized
    assert serialized.endswith(b"\n")


@pytest.mark.parametrize("location", ["root", "scenario"])
def test_unknown_ordinary_fields_are_rejected(
    location: str, reference_bytes: bytes
) -> None:
    document = _document(reference_bytes)
    target = document if location == "root" else document["scenarios"][0]
    target["unexpected_field"] = "not an extension"

    with pytest.raises(ProjectJsonError, match="strict project schema"):
        load_system_project(json.dumps(document).encode())


def test_namespaced_extensions_survive_public_persistence(
    reference_bytes: bytes,
) -> None:
    document = _document(reference_bytes)
    document["extensions"] = {
        "org.example": {"nested": {"enabled": True, "values": [1, "two"]}}
    }
    document["scenarios"][0]["extensions"] = {
        "lab.example": {"instrument_revision": "A"}
    }

    project = load_system_project(json.dumps(document).encode())
    restored = load_system_project(canonical_project_json(project))

    assert restored.extensions == project.extensions
    assert restored.scenarios[0].extensions == project.scenarios[0].extensions


def test_public_load_requires_an_explicit_schema_version(
    reference_bytes: bytes,
) -> None:
    document = _document(reference_bytes)
    del document["schema_version"]

    with pytest.raises(ProjectJsonError, match="version 1 or 2 must be explicit"):
        load_system_project(json.dumps(document).encode())


def test_atomic_project_write_is_publicly_readable(
    tmp_path: Path, reference_bytes: bytes
) -> None:
    project = load_system_project(reference_bytes)
    destination = tmp_path / "nested" / "project.json"

    write_system_project(destination, project)

    assert read_system_project(destination) == project
    assert destination.read_bytes() == canonical_project_json(project)


def test_failed_replace_preserves_previous_project_and_cleans_staging(
    tmp_path: Path,
    reference_bytes: bytes,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    project = load_system_project(reference_bytes)
    destination = tmp_path / "project.json"
    destination.write_bytes(b"previous project bytes")

    def fail_replace(_source: str, _destination: Path) -> None:
        raise OSError("synthetic replacement failure")

    monkeypatch.setattr(os, "replace", fail_replace)
    with pytest.raises(OSError, match="synthetic replacement failure"):
        write_system_project(destination, project)

    assert destination.read_bytes() == b"previous project bytes"
    assert tuple(tmp_path.iterdir()) == (destination,)
