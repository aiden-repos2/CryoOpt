"""Invalid or changing notice inputs fail before an output tree is created."""

import json
from pathlib import Path

import pytest
from tools.desktop import qtbase_notices as collector
from tools.desktop import qtbase_notices_inputs as inputs
from tools.desktop import qtbase_notices_metadata as decoder


@pytest.fixture
def source(tmp_path: Path) -> Path:
    root = tmp_path / "source"
    (root / "LICENSES").mkdir(parents=True)
    (root / ".cmake.conf").write_text('set(QT_REPO_MODULE_VERSION "6.11.2")\n')
    (root / "LICENSES/MIT.txt").write_text("Full license\n")
    (root / "qt_attribution.json").write_text(
        json.dumps(
            {
                "Id": "test",
                "Name": "Test",
                "LicenseId": "MIT",
                "License": "MIT",
            }
        )
    )
    return root


def change(source: Path, key: str, value: object) -> None:
    path = source / "qt_attribution.json"
    record = json.loads(path.read_text())
    record[key] = value
    path.write_text(json.dumps(record))


@pytest.mark.parametrize(
    "key",
    [
        "Id",
        "Name",
        "License",
        "LicenseId",
        "LicenseFile",
        "LicenseFiles",
        "CopyrightFile",
        "Path",
        "Files",
    ],
)
def test_critical_duplicates_are_rejected(
    source: Path, tmp_path: Path, key: str
) -> None:
    path = source / "qt_attribution.json"
    suffix = f', "{key}": "first", "{key}": "second"}}'
    path.write_text(path.read_text().removesuffix("}") + suffix)
    output = tmp_path / "out"
    with pytest.raises(ValueError, match="Duplicate critical"):
        collector.collect_qtbase_notices(source, output)
    assert not output.exists()


@pytest.mark.parametrize(
    ("key", "value"),
    [
        ("Id", None),
        ("Name", 4),
        ("LicenseId", []),
        ("License", ""),
        ("LicenseFile", []),
        ("LicenseFiles", "LICENSE"),
        ("LicenseFiles", []),
        ("CopyrightFile", False),
        ("Path", []),
        ("Copyright", [12]),
        ("Files", {"name": "a"}),
        ("QtParts", "tools"),
        ("SecurityCritical", 1),
        ("Comment", False),
        ("PURL", [False]),
    ],
)
def test_invalid_field_types_are_rejected(
    source: Path,
    tmp_path: Path,
    key: str,
    value: object,
) -> None:
    change(source, key, value)
    with pytest.raises(ValueError):
        collector.collect_qtbase_notices(source, tmp_path / "out")
    assert not (tmp_path / "out").exists()


@pytest.mark.parametrize("payload", [b"[]", b"null", b"[1]", b"{", b"\xff", b"NaN"])
def test_invalid_metadata_roots_fail(
    source: Path, tmp_path: Path, payload: bytes
) -> None:
    (source / "qt_attribution.json").write_bytes(payload)
    with pytest.raises(ValueError):
        collector.collect_qtbase_notices(source, tmp_path / "out")
    assert not (tmp_path / "out").exists()


@pytest.mark.parametrize(
    "value",
    [
        "../outside",
        "/etc/hosts",
        "sub/../../outside",
        "C:\\outside",
        "bad\nname",
    ],
)
def test_unsafe_reference_paths_fail(source: Path, tmp_path: Path, value: str) -> None:
    change(source, "LicenseFile", value)
    with pytest.raises(ValueError):
        collector.collect_qtbase_notices(source, tmp_path / "out")


@pytest.mark.parametrize("location", ["reference", "metadata", "license", "directory"])
def test_escaping_symlinks_fail(source: Path, tmp_path: Path, location: str) -> None:
    outside = tmp_path / "external"
    outside.mkdir()
    (outside / "notice").write_text("External bytes")
    if location == "reference":
        change(source, "LicenseFile", "redirect")
        (source / "redirect").symlink_to(outside / "notice")
    elif location == "metadata":
        metadata = source / "qt_attribution.json"
        metadata.rename(outside / "qt_attribution.json")
        metadata.symlink_to(outside / "qt_attribution.json")
    elif location == "license":
        (source / "LICENSES/extra.txt").symlink_to(outside / "notice")
    else:
        (source / "nested").symlink_to(outside, target_is_directory=True)
    with pytest.raises(ValueError, match="escapes"):
        collector.collect_qtbase_notices(source, tmp_path / "out")
    assert not (tmp_path / "out").exists()


def test_reference_cycle_fails(source: Path, tmp_path: Path) -> None:
    change(source, "LicenseFile", "cycle")
    (source / "cycle").symlink_to("cycle")
    with pytest.raises(ValueError, match="cycle"):
        collector.collect_qtbase_notices(source, tmp_path / "out")


def test_reference_directory_is_not_a_text_file(source: Path, tmp_path: Path) -> None:
    change(source, "LicenseFile", "LICENSES")
    with pytest.raises(ValueError, match="regular file"):
        collector.collect_qtbase_notices(source, tmp_path / "out")


@pytest.mark.parametrize("kind", ["directory", "dangling_link", "source_child"])
def test_output_does_not_overwrite_or_modify_source(
    source: Path,
    tmp_path: Path,
    kind: str,
) -> None:
    output = tmp_path / "out"
    if kind == "directory":
        output.mkdir()
        (output / "keep").write_bytes(b"Keep")
    elif kind == "dangling_link":
        output.symlink_to(tmp_path / "absent")
    else:
        output = source / "out"
    with pytest.raises((FileExistsError, ValueError)):
        collector.collect_qtbase_notices(source, output)
    if kind == "directory":
        assert (output / "keep").read_bytes() == b"Keep"


@pytest.mark.parametrize(
    "payload",
    [
        'set(OTHER_VERSION "6.11.2")',
        'set(QT_REPO_MODULE_VERSION "bad")',
        'set(QT_REPO_MODULE_VERSION "6.11.2")\nset(QT_REPO_MODULE_VERSION "6.11.3")',
    ],
)
def test_ambiguous_source_version_fails(
    source: Path, tmp_path: Path, payload: str
) -> None:
    (source / ".cmake.conf").write_text(payload)
    with pytest.raises(ValueError, match="module version"):
        collector.collect_qtbase_notices(source, tmp_path / "out")


@pytest.mark.parametrize(
    "limit", ["METADATA_LIMIT", "TOTAL_LIMIT", "FILE_LIMIT", "SCAN_LIMIT"]
)
def test_input_limits_fail_before_copy(
    source: Path,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    limit: str,
) -> None:
    module = collector if limit == "METADATA_LIMIT" else inputs
    monkeypatch.setattr(module, limit, 1)
    with pytest.raises(ValueError, match="limit"):
        collector.collect_qtbase_notices(source, tmp_path / "out")
    assert not (tmp_path / "out").exists()


def test_entry_limit_and_repeated_identity(source: Path, tmp_path: Path) -> None:
    path = source / "qt_attribution.json"
    entry = json.loads(path.read_text())
    path.write_text(json.dumps([entry, entry]))
    with pytest.raises(ValueError, match="identity"):
        collector.collect_qtbase_notices(source, tmp_path / "out")
    with pytest.raises(ValueError, match="entry count"):
        decoder.parse_attributions(b"[]", "qt_attribution.json")


def test_permission_failure_propagates(
    source: Path,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    original = inputs.read_bytes

    def denied(path: Path, limit: int) -> bytes:
        if path.name == "MIT.txt":
            raise PermissionError("Denied by owner")
        return original(path, limit)

    monkeypatch.setattr(inputs, "read_bytes", denied)
    with pytest.raises(PermissionError, match="Denied by owner"):
        collector.collect_qtbase_notices(source, tmp_path / "out")
    assert not (tmp_path / "out").exists()


def test_changed_input_is_rejected_before_copy(
    source: Path,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    original = inputs.read_bytes

    def changed(path: Path, limit: int) -> bytes:
        result = original(path, limit)
        if path.name == "qt_attribution.json":
            (source / "LICENSES/MIT.txt").write_text("Changed")
        return result

    monkeypatch.setattr(inputs, "read_bytes", changed)
    with pytest.raises(ValueError, match="changed during"):
        collector.collect_qtbase_notices(source, tmp_path / "out")
    assert not (tmp_path / "out").exists()
