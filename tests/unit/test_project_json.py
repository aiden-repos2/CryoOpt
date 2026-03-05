from pathlib import Path

import pytest

from cryoopt.io.project_json import (
    ProjectJsonError,
    load_project_json,
    read_project_bytes,
)
from cryoopt.validation_limits import (
    MAX_FREE_TEXT_LENGTH,
    MAX_PROJECT_BYTES,
    MAX_PROJECT_DEPTH,
)


@pytest.mark.parametrize(
    "document",
    [
        b'{"value": NaN}',
        b'{"value": 1e309}',
        b'{"value": 1, "value": 2}',
        b"[1, 2, 3]",
        b"\xff",
    ],
)
def test_invalid_json_forms_are_rejected(document: bytes) -> None:
    with pytest.raises(ProjectJsonError):
        load_project_json(document)


def test_valid_json_object_is_loaded() -> None:
    assert load_project_json(b'{"schema_version": 1}') == {"schema_version": 1}


def test_project_size_and_depth_limits_fail_closed() -> None:
    oversized = b" " * (MAX_PROJECT_BYTES + 1)
    too_deep = b'{"value":' + b"[" * (MAX_PROJECT_DEPTH + 1)
    too_deep += b"0" + b"]" * (MAX_PROJECT_DEPTH + 1) + b"}"

    with pytest.raises(ProjectJsonError, match="exceeds"):
        load_project_json(oversized)
    with pytest.raises(ProjectJsonError, match="nesting exceeds"):
        load_project_json(too_deep)


def test_parser_recursion_failure_is_an_input_error() -> None:
    pathological = b'{"value":' + b"[" * 2000 + b"0" + b"]" * 2000 + b"}"

    with pytest.raises(ProjectJsonError):
        load_project_json(pathological)


def test_project_file_reader_rejects_oversized_input(tmp_path: Path) -> None:
    project = tmp_path / "oversized.json"
    project.write_bytes(b" " * (MAX_PROJECT_BYTES + 1))

    with pytest.raises(ProjectJsonError, match="exceeds"):
        read_project_bytes(project)


def test_project_text_limit_is_enforced() -> None:
    oversized_text = b'{"value":"' + b"x" * (MAX_FREE_TEXT_LENGTH + 1) + b'"}'

    with pytest.raises(ProjectJsonError, match="character limit"):
        load_project_json(oversized_text)
