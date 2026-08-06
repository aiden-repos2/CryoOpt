"""Exercise byte limits, source changes and bounded metadata independently."""

import json
from pathlib import Path

import pytest
from tools.desktop import qtbase_notices as collector
from tools.desktop import qtbase_notices_inputs as inputs
from tools.desktop import qtbase_notices_metadata as decoder


def test_byte_reader_accepts_boundary_and_rejects_oversize(tmp_path: Path) -> None:
    path = tmp_path / "LICENSE"
    path.write_bytes(b"1234")
    assert inputs.read_bytes(path, 4) == b"1234"
    with pytest.raises(ValueError, match="byte limit"):
        inputs.read_bytes(path, 3)


def test_reused_reference_cannot_bypass_stricter_limit(tmp_path: Path) -> None:
    path = tmp_path / "notice"
    path.write_bytes(b"12345")
    planned = inputs.QtBaseInputs(tmp_path)
    assert planned.add(path, "notice", 5) == "notice"
    with pytest.raises(ValueError, match="byte limit"):
        planned.add(path, "metadata", 4)


def test_duplicate_references_do_not_consume_extra_budget(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    path = tmp_path / "notice"
    path.write_bytes(b"1234")
    monkeypatch.setattr(inputs, "TOTAL_LIMIT", 4)
    monkeypatch.setattr(inputs, "FILE_LIMIT", 1)
    planned = inputs.QtBaseInputs(tmp_path)
    assert planned.add(path, "LicenseFile") == "notice"
    assert planned.add(path, "CopyrightFile") == "notice"
    assert planned.total == 4
    assert planned.items["notice"].kinds == {"LicenseFile", "CopyrightFile"}


def test_symlink_target_change_is_detected_even_when_bytes_match(
    tmp_path: Path,
) -> None:
    for name in ("first", "second"):
        (tmp_path / name).write_bytes(b"same")
    link = tmp_path / "alias"
    link.symlink_to("first")
    planned = inputs.QtBaseInputs(tmp_path)
    planned.add(link, "LicenseFile")
    link.unlink()
    link.symlink_to("second")
    with pytest.raises(ValueError, match="changed during"):
        planned.verify()


def test_missing_file_does_not_consume_copy_budget(tmp_path: Path) -> None:
    planned = inputs.QtBaseInputs(tmp_path)
    assert planned.add(tmp_path / "missing", "LicenseFile") is None
    assert planned.total == 0 and not planned.items


def test_total_entries_are_bounded_across_metadata_files(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    source = tmp_path / "source"
    source.mkdir()
    (source / ".cmake.conf").write_text('set(QT_REPO_MODULE_VERSION "6.11.2")\n')
    (source / "LICENSES").mkdir()
    (source / "LICENSES/MIT.txt").write_text("MIT")
    for name in ("first", "second"):
        directory = source / name
        directory.mkdir()
        (directory / "qt_attribution.json").write_text(
            json.dumps(
                {
                    "Id": name,
                    "Name": name,
                    "License": "MIT",
                    "LicenseId": "MIT",
                }
            )
        )
    monkeypatch.setattr(collector, "ENTRY_LIMIT", 1)
    with pytest.raises(ValueError, match="entry limit"):
        collector.collect_qtbase_notices(source, tmp_path / "out")
    assert not (tmp_path / "out").exists()


def test_per_file_entry_limit_is_enforced(monkeypatch: pytest.MonkeyPatch) -> None:
    record = {"Id": "a", "Name": "A", "License": "MIT", "LicenseId": "MIT"}
    monkeypatch.setattr(decoder, "ENTRY_LIMIT", 1)
    with pytest.raises(ValueError, match="entry count"):
        decoder.parse_attributions(json.dumps([record, record]).encode(), "source")


def test_nested_descriptive_duplicates_remain_warnings() -> None:
    raw = (
        b'{"Id":"a","Name":"A","License":"MIT","LicenseId":"MIT",'
        b'"Comment":{"General":"first","General":"second"}}'
    )
    records, warnings = decoder.parse_attributions(raw, "source")
    assert records[0]["Comment"] == {"General": "second"}
    assert warnings == [
        {"file": "source", "code": "duplicate_metadata_key", "key": "General"}
    ]


def test_module_version_allows_whitespace_without_executing_cmake() -> None:
    assert (
        decoder.module_version(
            b'# retained as text\nset (IGNORED "not executed")\n'
            b'  set( QT_REPO_MODULE_VERSION "6.11.2" )\n'
        )
        == "6.11.2"
    )
