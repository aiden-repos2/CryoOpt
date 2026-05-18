from pathlib import Path
from unittest.mock import patch

import pytest

from cryoopt.gui.project_storage import (
    SaveConflictError,
    SaveValidationError,
    content_hash,
    open_project,
    save_project,
)
from cryoopt.gui.version_handling import check_version
from cryoopt.json_types import JsonValue


def test_save_and_open_valid_project(tmp_path: Path, reference_bytes: bytes) -> None:
    path = tmp_path / "project.json"
    saved = save_project(reference_bytes, path)
    opened = open_project(path)
    assert opened.version.supported
    assert opened.source_hash == saved.source_hash
    assert opened.data == saved.written_data
    assert saved.draft_data == reference_bytes


def test_save_needs_consent_and_rejects_external_edit(
    tmp_path: Path,
    reference_bytes: bytes,
) -> None:
    path = tmp_path / "project.json"
    saved = save_project(reference_bytes, path)
    with pytest.raises(SaveConflictError, match="consent"):
        save_project(reference_bytes, path)
    path.write_bytes(b"external edit")
    with pytest.raises(SaveConflictError, match="changed on disk"):
        save_project(
            reference_bytes, path, expected_hash=saved.source_hash, overwrite=True
        )
    assert path.read_bytes() == b"external edit"


def test_atomic_failure_preserves_destination(
    tmp_path: Path,
    reference_bytes: bytes,
) -> None:
    path = tmp_path / "project.json"
    path.write_bytes(reference_bytes)
    with (
        patch("cryoopt.io.project_json.os.replace", side_effect=OSError("disk error")),
        pytest.raises(OSError, match="disk error"),
    ):
        save_project(
            reference_bytes,
            path,
            expected_hash=content_hash(reference_bytes),
            overwrite=True,
        )
    assert path.read_bytes() == reference_bytes
    assert tuple(tmp_path.iterdir()) == (path,)


def test_invalid_draft_cannot_masquerade_as_saved_project(tmp_path: Path) -> None:
    path = tmp_path / "project.json"
    with pytest.raises(SaveValidationError) as raised:
        save_project(b'{"schema_version":1,"value":"1e-"}', path)
    assert raised.value.report.diagnostics
    assert not path.exists()


@pytest.mark.parametrize(
    ("document", "status"),
    [
        ({}, "missing"),
        ({"schema_version": True}, "malformed"),
        ({"schema_version": "1"}, "malformed"),
        ({"schema_version": 0}, "malformed"),
        ({"schema_version": 2}, "unsupported"),
        ({"schema_version": 1}, "current"),
    ],
)
def test_versions_are_explicit(document: dict[str, JsonValue], status: str) -> None:
    assert check_version(document).status == status
