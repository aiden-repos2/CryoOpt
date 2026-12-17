"""Source notice collection preserves upstream bytes and declared attribution."""

import hashlib
import json
from pathlib import Path
from typing import cast

import pytest
from tools.desktop.qtbase_notices import collect_qtbase_notices, portable_inventory


def test_portable_inventory_requires_an_object() -> None:
    with pytest.raises(ValueError, match="inventory object"):
        portable_inventory(b"[]")


@pytest.fixture
def source(tmp_path: Path) -> Path:
    root = tmp_path / "qtbase"
    root.mkdir()
    (root / ".cmake.conf").write_text('set(QT_REPO_MODULE_VERSION "6.11.2")\n')
    (root / "LICENSES").mkdir()
    (root / "LICENSES/MIT.txt").write_bytes(b"MIT full text\n")
    (root / "LICENSES/BSD-3-Clause.txt").write_bytes(b"BSD full text\n")
    return root


def entry(**fields: object) -> dict[str, object]:
    return {
        "Id": "alpha",
        "Name": "Alpha",
        "License": "MIT License",
        "LicenseId": "MIT",
        "Copyright": "Copyright © contributor",
        **fields,
    }


def metadata(source: Path, value: object, directory: str = "src/alpha") -> Path:
    path = source / directory / "qt_attribution.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, ensure_ascii=False), encoding="utf-8")
    return path


def entries(record: dict[str, object]) -> list[dict[str, object]]:
    return cast(list[dict[str, object]], record["entries"])


@pytest.mark.parametrize("array", [False, True])
def test_root_forms_raw_bytes_and_written_inventory(
    source: Path,
    tmp_path: Path,
    array: bool,
) -> None:
    data = entry(LicenseFile="LICENSE")
    path = metadata(source, [data] if array else data)
    (path.parent / "LICENSE").write_bytes(b"Copyright exact bytes\r\nMIT\r\n")
    output = tmp_path / "notices"
    record = collect_qtbase_notices(source, output)
    assert record["status"] == "collected"
    assert record["version"] == "6.11.2"
    assert record["scope"] == "qtbase_source_attribution_superset"
    assert record["attribution_count"] == record["entry_count"] == 1
    assert entries(record)[0]["metadata"] == data
    assert json.loads((output / "inventory.json").read_text()) == record
    files = cast(dict[str, dict[str, object]], record["files"])
    assert set(files) == {
        "source/.cmake.conf",
        "source/LICENSES/MIT.txt",
        "source/LICENSES/BSD-3-Clause.txt",
        "source/src/alpha/qt_attribution.json",
        "source/src/alpha/LICENSE",
    }
    for name, information in files.items():
        original = Path(cast(str, information["source_path"]))
        payload = (output / name).read_bytes()
        assert payload == original.read_bytes()
        assert information["sha256"] == "sha256:" + hashlib.sha256(payload).hexdigest()
        assert information["bytes"] == len(payload)
        assert (
            information["source_relative_path"]
            == original.relative_to(source).as_posix()
        )
    assert record["limitations"]


def test_references_are_beside_metadata_not_path_field(
    source: Path, tmp_path: Path
) -> None:
    path = metadata(source, entry(Path="src/gzip", LicenseFile="ZLIB-LICENSE.txt"))
    (path.parent / "ZLIB-LICENSE.txt").write_bytes(b"Correct license\n")
    (path.parent / "src/gzip").mkdir(parents=True)
    (path.parent / "src/gzip/ZLIB-LICENSE.txt").write_bytes(b"Wrong location\n")
    output = tmp_path / "notices"
    collect_qtbase_notices(source, output)
    assert (
        output / "source/src/alpha/ZLIB-LICENSE.txt"
    ).read_bytes() == b"Correct license\n"
    assert not (output / "source/src/alpha/src").exists()


def test_plural_copyright_parent_references_and_deduplication(
    source: Path,
    tmp_path: Path,
) -> None:
    path = metadata(
        source,
        [
            entry(
                LicenseFiles=["LICENSE", "../shared.txt"], CopyrightFile="COPYRIGHT.txt"
            ),
            entry(Id="beta", LicenseFile="../shared.txt"),
        ],
    )
    (path.parent / "LICENSE").write_bytes(b"License\n")
    (path.parent / "COPYRIGHT.txt").write_bytes(b"Copyright\n")
    (path.parent.parent / "shared.txt").write_bytes(b"Shared license\n")
    record = collect_qtbase_notices(source, tmp_path / "notices")
    files = cast(dict[str, dict[str, object]], record["files"])
    assert files["source/src/shared.txt"]["kinds"] == ["LicenseFile", "LicenseFiles"]
    assert record["entry_count"] == 2
    assert len(cast(list[object], entries(record)[0]["references"])) == 3


def test_exact_fallback_retains_unexpanded_files_and_inline_copyright(
    source: Path,
    tmp_path: Path,
) -> None:
    data = entry(Files=["*.h", "not-materialized.cpp"], Path="unexpanded")
    path = metadata(source, data)
    (path.parent / "not-materialized.cpp").write_bytes(b"Source belongs in the archive")
    output = tmp_path / "notices"
    record = collect_qtbase_notices(source, output)
    assert record["status"] == "collected"
    item = entries(record)[0]
    assert item["metadata"] == data
    assert item["fallback"] == {
        "field": "license_id_fallback",
        "value": "LICENSES/MIT.txt",
        "source_relative_path": "LICENSES/MIT.txt",
        "status": "collected",
    }
    assert not (output / "source/src/alpha/not-materialized.cpp").exists()


@pytest.mark.parametrize("license_id", ["Unknown-License", "MIT OR BSD-3-Clause"])
def test_missing_or_compound_fallback_is_partial(
    source: Path,
    tmp_path: Path,
    license_id: str,
) -> None:
    metadata(source, entry(LicenseId=license_id))
    record = collect_qtbase_notices(source, tmp_path / "notices")
    assert record["status"] == "partial"
    assert record["missing"]
    assert entries(record)[0]["fallback"]


def test_missing_explicit_file_does_not_silently_use_fallback(
    source: Path,
    tmp_path: Path,
) -> None:
    metadata(
        source, entry(LicenseFile="missing.txt", CopyrightFile="missing-copyright")
    )
    record = collect_qtbase_notices(source, tmp_path / "notices")
    assert record["status"] == "partial"
    assert "fallback" not in entries(record)[0]
    assert len(cast(list[object], record["missing"])) == 2


def test_empty_explicit_file_is_preserved_and_reported(
    source: Path, tmp_path: Path
) -> None:
    path = metadata(source, entry(LicenseFile="empty.txt"))
    (path.parent / "empty.txt").write_bytes(b"")
    output = tmp_path / "notices"
    record = collect_qtbase_notices(source, output)
    assert record["status"] == "partial"
    assert (output / "source/src/alpha/empty.txt").read_bytes() == b""
    assert cast(list[dict[str, object]], record["missing"])[0]["status"] == "empty"


def test_multiline_and_duplicate_descriptive_fields_preserve_raw_bytes(
    source: Path,
    tmp_path: Path,
) -> None:
    path = metadata(source, entry())
    payload = (
        json.dumps(entry()).removesuffix("}")
        + ', "Description": "first\nsecond", "Version": "old", "Version": "new"}'
    )
    path.write_bytes(payload.encode())
    output = tmp_path / "notices"
    record = collect_qtbase_notices(source, output)
    assert record["status"] == "partial"
    assert (
        output / "source/src/alpha/qt_attribution.json"
    ).read_bytes() == payload.encode()
    warnings = cast(list[dict[str, object]], record["warnings"])
    assert {warning["code"] for warning in warnings} == {
        "nonstandard_json_strings",
        "duplicate_metadata_key",
    }
    parsed = cast(dict[str, object], entries(record)[0]["metadata"])
    assert parsed["Description"] == "first\nsecond"
    assert parsed["Version"] == "new"


def test_confined_file_symlink_copies_bytes_not_a_link(
    source: Path, tmp_path: Path
) -> None:
    path = metadata(source, entry(LicenseFile="LICENSE"))
    (path.parent / "LICENSE").symlink_to("../../LICENSES/MIT.txt")
    output = tmp_path / "notices"
    record = collect_qtbase_notices(source, output)
    copied = output / "source/src/alpha/LICENSE"
    assert copied.read_bytes() == b"MIT full text\n" and not copied.is_symlink()
    info = cast(dict[str, dict[str, object]], record["files"])[
        "source/src/alpha/LICENSE"
    ]
    assert info["resolved_source_path"] == str(source / "LICENSES/MIT.txt")


def test_missing_license_directory_and_attribution_are_reported(tmp_path: Path) -> None:
    source = tmp_path / "source"
    source.mkdir()
    (source / ".cmake.conf").write_text('set(QT_REPO_MODULE_VERSION "6.11.2")\n')
    record = collect_qtbase_notices(source, tmp_path / "notices")
    assert record["status"] == "partial"
    assert record["entry_count"] == record["attribution_count"] == 0
    assert len(cast(list[object], record["missing"])) == 2
