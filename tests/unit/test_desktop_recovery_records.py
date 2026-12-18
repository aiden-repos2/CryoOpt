import json
from pathlib import Path
from uuid import uuid4

import pytest
from tests.unit._recovery_fixture import prepared, recovered
from tools.desktop.recovery_records import (
    CASES,
    RecoveryCase,
    check_source,
    load_request,
    read_object,
    setup_case,
    verify_ready,
)
from tools.desktop.recovery_results import verify_recovered


@pytest.mark.parametrize("case", CASES)
def test_exact_recovery_records_and_explicit_saves(
    case: RecoveryCase, tmp_path: Path
) -> None:
    request = setup_case(tmp_path / case, case)
    assert load_request(request.directory, request.token) == request
    before = prepared(request)
    assert verify_ready(request, frozen=True, pid=101) == before
    after = recovered(request, before)
    assert verify_recovered(request, before, frozen=True, pid=102) == after
    check_source(request)


@pytest.mark.parametrize(
    "field,value",
    [
        ("token", "unrelated"),
        ("frozen", False),
        ("frozen", 1),
        ("pid", True),
        ("source_path", "/other.json"),
        ("source_hash", "false"),
        ("draft_hash", "false"),
        ("recovery_hash", "false"),
        ("status", "passed"),
        ("session_id", str(uuid4())),
        ("extra", True),
    ],
)
def test_false_preparation_is_not_readiness(
    tmp_path: Path, field: str, value: object
) -> None:
    request = setup_case(tmp_path / "case", "valid")
    before = prepared(request)
    before[field] = value
    (request.directory / "prepared.json").write_text(json.dumps(before))
    with pytest.raises((OSError, ValueError)):
        verify_ready(request, frozen=True, pid=101)
    check_source(request)


@pytest.mark.parametrize(
    "field,value",
    [
        ("cancel_preserved_session_and_copy", False),
        ("restored_dirty", False),
        ("saved_dirty", False),
        ("saved_dirty", 1),
        ("no_restored_results", False),
        ("source_unchanged", False),
        ("frozen", 1),
        ("restored_source_hash", "wrong"),
        ("restored_draft_hash", "wrong"),
        ("saved_path", "/other.cryodraft"),
        ("saved_hash", "wrong"),
        ("validation_status", "valid"),
        ("dialog_actions", []),
        ("pid", 5),
        ("errors", ["failure"]),
        ("status", "running"),
    ],
)
def test_misleading_recovery_outcome_is_rejected(
    tmp_path: Path, field: str, value: object
) -> None:
    request = setup_case(tmp_path / "case", "invalid-text")
    before = prepared(request)
    after = recovered(request, before)
    after[field] = value
    (request.directory / "recovered.json").write_text(json.dumps(after))
    with pytest.raises(ValueError):
        verify_recovered(request, before, frozen=True, pid=102)
    check_source(request)


@pytest.mark.parametrize(
    "payload",
    (
        b"{broken",
        b"[]",
        b'{"pid":1,"pid":2}',
        pytest.param(b" " * 65537, id="oversized"),
    ),
)
def test_corrupt_or_oversized_evidence_rejected(tmp_path: Path, payload: bytes) -> None:
    path = tmp_path / "record.json"
    path.write_bytes(payload)
    with pytest.raises(ValueError):
        read_object(path)


def test_changed_source_or_copy_cannot_be_recovered(tmp_path: Path) -> None:
    request = setup_case(tmp_path / "case", "valid")
    before = prepared(request)
    copy = Path(str(before["recovery_path"]))
    original = copy.read_bytes()
    copy.write_bytes(b"{broken")
    with pytest.raises(ValueError):
        verify_ready(request, frozen=True)
    assert copy.read_bytes() == b"{broken"
    copy.write_bytes(original)
    request.project.write_bytes(request.project.read_bytes() + b" ")
    with pytest.raises(ValueError, match="Original"):
        verify_ready(request, frozen=True)


def test_symlink_and_existing_cases_preserve_targets(tmp_path: Path) -> None:
    request = setup_case(tmp_path / "case", "valid")
    with pytest.raises(FileExistsError):
        setup_case(request.directory, "valid")
    alias = tmp_path / "alias"
    alias.symlink_to(request.directory, target_is_directory=True)
    with pytest.raises(ValueError, match="symbolic"):
        load_request(alias, request.token)
    check_source(request)
