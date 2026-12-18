import json
import os
import stat
from pathlib import Path
from unittest.mock import patch
from uuid import uuid4

import pytest

from cryoopt.gui.recovery_store import (
    RecoveryStore,
    make_recovery,
    read_recovery,
    write_draft,
)


def test_recovery_round_trip_preserves_invalid_text_without_source_write(
    tmp_path: Path,
) -> None:
    source = tmp_path / "project.json"
    source.write_bytes(b"original")
    record = make_recovery(str(uuid4()), b'{"temperature":"1e-"}', str(source), "hash")
    store = RecoveryStore(tmp_path / "recovery")
    path = store.save(record)
    assert read_recovery(path) == record
    # Windows exposes the read-only attribute here, not its ACL.
    if os.name == "posix":
        assert stat.S_IMODE(path.stat().st_mode) == 0o600
    else:
        assert not path.stat().st_file_attributes & stat.FILE_ATTRIBUTE_READONLY
    assert source.read_bytes() == b"original"
    assert store.entries() == (path,)
    store.discard(record.session_id)
    assert not store.entries()
    assert source.read_bytes() == b"original"


def test_failed_recovery_write_preserves_previous_copy(tmp_path: Path) -> None:
    store = RecoveryStore(tmp_path)
    first = make_recovery(str(uuid4()), b'{"value":1}', None, None)
    path = store.save(first)
    second = make_recovery(first.session_id, b'{"value":2}', None, None)
    with (
        patch(
            "cryoopt.gui.recovery_store.os.replace", side_effect=OSError("disk full")
        ),
        pytest.raises(OSError, match="disk full"),
    ):
        store.save(second)
    assert read_recovery(path) == first
    assert tuple(tmp_path.iterdir()) == (path,)


def test_named_draft_requires_distinct_extension_and_overwrite_consent(
    tmp_path: Path,
) -> None:
    record = make_recovery(str(uuid4()), b'{"value":"-"}', None, None)
    with pytest.raises(ValueError, match="extension"):
        write_draft(tmp_path / "project.json", record)
    path = tmp_path / "project.cryodraft"
    write_draft(path, record)
    with pytest.raises(FileExistsError):
        write_draft(path, record)
    assert read_recovery(path) == record


def test_recovery_does_not_guess_future_formats(tmp_path: Path) -> None:
    path = tmp_path / "future.cryodraft"
    path.write_text(json.dumps({"kind": "cryoopt-local-draft", "draft_version": 2}))
    with pytest.raises(ValueError, match="supported"):
        read_recovery(path)


def test_recovery_rejects_duplicate_keys_before_unwrapping(tmp_path: Path) -> None:
    record = make_recovery(str(uuid4()), b'{"value":"-"}', None, None)
    path = tmp_path / "invalid.cryodraft"
    write_draft(path, record)
    data = path.read_bytes().replace(b'"value": "-"', b'"value": "-", "value": 2')
    path.write_bytes(data)
    with pytest.raises(ValueError, match="Malformed"):
        read_recovery(path)
