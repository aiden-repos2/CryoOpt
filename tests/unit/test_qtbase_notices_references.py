"""Regressions from retained QtBase metadata and symlink-parent references."""

import json
from pathlib import Path

import pytest
from tools.desktop import qtbase_notices as collector
from tools.desktop.qtbase_notices_metadata import parse_attributions


@pytest.fixture
def source(tmp_path: Path) -> Path:
    root = tmp_path / "source"
    (root / "LICENSES").mkdir(parents=True)
    (root / ".cmake.conf").write_text('set(QT_REPO_MODULE_VERSION "6.11.2")\n')
    (root / "LICENSES/MIT.txt").write_text("MIT full text")
    return root


@pytest.mark.parametrize(
    ("identity", "name", "field"),
    [
        (
            "wayland-pointer-gestures-protocol",
            "Wayland Pointer Gestures Protocol",
            "Description",
        ),
        (
            "wayland-pointer-warp-protocol",
            "Wayland Pointer Warp Protocol",
            "Description",
        ),
        ("wayland-tablet-protocol", "Wayland Tablet Protocol", "Description"),
        ("xdg-dialog-v1", "Wayland Dialog Protocol", "DownloadLocation"),
    ],
)
def test_actual_qtbase_empty_optional_fields(
    source: Path,
    tmp_path: Path,
    identity: str,
    name: str,
    field: str,
) -> None:
    # These four empty fields occur in the retained QtBase 6.11.2 Wayland records.
    directory = source / "protocols" / identity
    directory.mkdir(parents=True)
    (directory.parent / "MIT_LICENSE.txt").write_text("Protocol MIT license")
    record = {
        "Id": identity,
        "Name": name,
        "LicenseId": "MIT",
        "License": "MIT License",
        "LicenseFile": "../MIT_LICENSE.txt",
        field: "",
    }
    raw = json.dumps([record]).encode()
    (directory / "qt_attribution.json").write_bytes(raw)
    output = tmp_path / "notices"
    result = collector.collect_qtbase_notices(source, output)
    assert result["status"] == "collected"
    assert result["missing"] == result["warnings"] == []
    assert (
        output / "source/protocols" / identity / "qt_attribution.json"
    ).read_bytes() == raw
    assert json.loads((output / "inventory.json").read_text()) == result


@pytest.mark.parametrize(
    "field",
    [
        "QDocModule",
        "QtUsage",
        "Description",
        "Homepage",
        "Version",
        "DownloadLocation",
        "PackageComment",
        "Copyright",
        "PURL",
        "CPE",
    ],
)
def test_optional_empty_strings_are_valid_but_wrong_types_are_not(field: str) -> None:
    record: dict[str, object] = {
        "Id": "a",
        "Name": "A",
        "LicenseId": "MIT",
        "License": "MIT",
    }
    record[field] = ""
    parsed, warnings = parse_attributions(json.dumps(record).encode(), "metadata")
    assert parsed == [record] and not warnings
    record[field] = 7
    with pytest.raises(ValueError):
        parse_attributions(json.dumps(record).encode(), "metadata")


@pytest.mark.parametrize(
    "field",
    [
        "Id",
        "Name",
        "License",
        "LicenseId",
        "LicenseFile",
        "CopyrightFile",
        "Path",
        "Files",
    ],
)
def test_critical_identity_and_reference_strings_cannot_be_empty(field: str) -> None:
    record = {"Id": "a", "Name": "A", "LicenseId": "MIT", "License": "MIT", field: ""}
    with pytest.raises(ValueError):
        parse_attributions(json.dumps(record).encode(), "metadata")


@pytest.mark.parametrize("outside", [False, True])
def test_symlink_parent_traversal_never_copies_lexical_substitute(
    source: Path,
    tmp_path: Path,
    outside: bool,
) -> None:
    directory = source / "src/alpha"
    directory.mkdir(parents=True)
    target = (tmp_path if outside else source) / "other"
    (target / "nested").mkdir(parents=True)
    (target / "LICENSE").write_bytes(b"RIGHT actual target")
    (directory / "LICENSE").write_bytes(b"WRONG lexical substitute")
    (directory / "alias").symlink_to(target / "nested", target_is_directory=True)
    (directory / "qt_attribution.json").write_text(
        json.dumps(
            {
                "Id": "a",
                "Name": "A",
                "LicenseId": "MIT",
                "License": "MIT",
                "LicenseFile": "alias/../LICENSE",
            }
        )
    )
    output = tmp_path / "notices"
    with pytest.raises(ValueError, match=r"escapes|parent traversal"):
        collector.collect_qtbase_notices(source, output)
    assert not output.exists()


@pytest.mark.parametrize("number", ["1e999", "-1e999", "NaN", "Infinity", "-Infinity"])
def test_nested_nonfinite_metadata_fails_before_output(
    source: Path,
    tmp_path: Path,
    number: str,
) -> None:
    raw = (
        '{"Id":"a","Name":"A","LicenseId":"MIT","License":"MIT",'
        '"Comment":{"nested":{"value":' + number + "}}}"
    )
    (source / "qt_attribution.json").write_text(raw)
    output = tmp_path / "notices"
    with pytest.raises(ValueError, match=r"finite|constant"):
        collector.collect_qtbase_notices(source, output)
    assert not output.exists()


def test_nested_finite_numbers_survive_metadata_parsing() -> None:
    record = {
        "Id": "a",
        "Name": "A",
        "LicenseId": "MIT",
        "License": "MIT",
        "Comment": {"value": 1.25e20},
    }
    parsed, warnings = parse_attributions(json.dumps(record).encode(), "metadata")
    assert parsed == [record] and not warnings
