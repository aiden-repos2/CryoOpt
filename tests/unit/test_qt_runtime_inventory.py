import io
import json
from pathlib import Path

import pytest
from tests.unit._qt_runtime_manifest_fixture import RuntimeFixture, digest
from tests.unit._qt_runtime_manifest_fixture import runtime_fixture as runtime_fixture

from cryoopt.gui import qt_runtime_records as records
from cryoopt.gui.qt_runtime_manifest import (
    QtRuntimeError,
    load_runtime_manifest,
    runtime_file_sha256,
)


def write_inventory(fixture: RuntimeFixture, value: object) -> Path:
    fixture.write_inventory(json.dumps(value).encode())
    return fixture.write()


@pytest.mark.parametrize(
    "name",
    (
        "../escape",
        "/absolute",
        "python//other",
        "python/./other",
        "python\\other",
        "bad\x00name",
        "bad\x7fname",
        "bad\ud800name",
        "",
        ".",
        "x" * 1025,
    ),
)
def test_inventory_paths_are_canonical(
    runtime_fixture: RuntimeFixture, name: str
) -> None:
    runtime_fixture.files[name] = {"sha256": digest(b""), "bytes": 0}
    runtime_fixture.write_inventory()
    with pytest.raises(QtRuntimeError):
        load_runtime_manifest(runtime_fixture.write())


@pytest.mark.parametrize(
    "item",
    (
        {},
        [],
        {"bytes": 0},
        {"sha256": "bad", "bytes": 0},
        {"sha256": digest(b""), "bytes": True},
        {"sha256": digest(b""), "bytes": -1},
        {"sha256": digest(b""), "bytes": 2 * 1024**3 + 1},
        {"sha256": digest(b""), "bytes": 0, "extra": 1},
        {"sha256": digest(b""), "bytes": 0, "symlink": "other"},
    ),
)
def test_file_records_have_exact_fields_and_bounds(
    runtime_fixture: RuntimeFixture, item: object
) -> None:
    value = {"files": {"other": item}, "bytes": 0}
    with pytest.raises(QtRuntimeError):
        load_runtime_manifest(write_inventory(runtime_fixture, value))


@pytest.mark.parametrize("total", (True, -1, 0, 1.0, "0"))
def test_declared_totals_must_equal_file_bytes(
    runtime_fixture: RuntimeFixture, total: object
) -> None:
    with pytest.raises(QtRuntimeError):
        load_runtime_manifest(
            write_inventory(
                runtime_fixture, {"files": runtime_fixture.files, "bytes": total}
            )
        )


@pytest.mark.parametrize(
    "data",
    (
        b'{"files":{},"files":{},"bytes":0}',
        b'{"files":{"a":{"bytes":0,"bytes":0,"sha256":"bad"}},"bytes":0}',
        b"\xff",
        b"[]",
        b"{",
        b"[" * 2000 + b"]" * 2000,
    ),
)
def test_inventory_json_is_bounded_and_deduplicated(
    runtime_fixture: RuntimeFixture, data: bytes
) -> None:
    runtime_fixture.write_inventory(data)
    with pytest.raises(QtRuntimeError):
        load_runtime_manifest(runtime_fixture.write())


@pytest.mark.parametrize("limit", ("INVENTORY_LIMIT", "INVENTORY_ENTRIES"))
def test_inventory_limits_apply_before_provider_hashing(
    runtime_fixture: RuntimeFixture,
    monkeypatch: pytest.MonkeyPatch,
    limit: str,
) -> None:
    monkeypatch.setattr(records, limit, 1)
    with pytest.raises(QtRuntimeError, match="limit"):
        load_runtime_manifest(runtime_fixture.path)


@pytest.mark.parametrize("name", ("qt-runtime-files.json", "qt-runtime.json"))
def test_inventory_never_hashes_itself_or_manifest(
    runtime_fixture: RuntimeFixture, name: str
) -> None:
    runtime_fixture.files[name] = {"sha256": digest(b""), "bytes": 0}
    runtime_fixture.write_inventory()
    with pytest.raises(QtRuntimeError, match="include itself"):
        load_runtime_manifest(runtime_fixture.write())


@pytest.mark.parametrize("name", ("qt-runtime-files.json", "qt-runtime.json"))
def test_frozen_inventory_keeps_self_exclusion_relative_to_contents(
    tmp_path: Path, name: str
) -> None:
    fixture = RuntimeFixture(tmp_path / "Contents", "frozen")
    fixture.files[f"Resources/{name}"] = {"sha256": digest(b""), "bytes": 0}
    fixture.write_inventory()
    with pytest.raises(QtRuntimeError, match="include itself"):
        load_runtime_manifest(fixture.write())


def test_resource_inventory_accepts_its_explicit_contents_root(tmp_path: Path) -> None:
    fixture = RuntimeFixture(tmp_path / "Contents", "frozen")
    manifest = load_runtime_manifest(fixture.path)
    assert (
        records.read_inventory(manifest.inventory, fixture.path, root=manifest.root)
        == fixture.files
    )
    assert manifest.root == fixture.path.parent.parent
    assert all(path.startswith("Frameworks/") for path in fixture.files)


def test_inventory_hash_must_match_manifest(runtime_fixture: RuntimeFixture) -> None:
    runtime_fixture.inventory_path.write_bytes(b"changed")
    with pytest.raises(QtRuntimeError, match="inventory SHA-256"):
        load_runtime_manifest(runtime_fixture.path)


@pytest.mark.parametrize("kind", ("missing", "hash", "size", "link"))
def test_provider_records_must_agree_with_inventory(
    runtime_fixture: RuntimeFixture, kind: str
) -> None:
    relative = str(runtime_fixture.providers("frameworks")["QtCore"]["path"])
    if kind == "missing":
        del runtime_fixture.files[relative]
    elif kind == "hash":
        runtime_fixture.files[relative]["sha256"] = digest(b"different")
    elif kind == "size":
        runtime_fixture.files[relative]["bytes"] = 0
    else:
        runtime_fixture.files[relative] = {"symlink": "other"}
    runtime_fixture.write_inventory()
    with pytest.raises(QtRuntimeError):
        load_runtime_manifest(runtime_fixture.write())


def test_internal_inventory_links_are_preserved(
    runtime_fixture: RuntimeFixture,
) -> None:
    relative = str(runtime_fixture.providers("frameworks")["QtCore"]["path"])
    link = runtime_fixture.root / "links/core"
    link.parent.mkdir()
    target = "../" + relative
    link.symlink_to(target)
    runtime_fixture.files["links/core"] = {"symlink": target}
    runtime_fixture.write_inventory()
    load_runtime_manifest(runtime_fixture.write())


@pytest.mark.parametrize("kind", ("escape", "mismatch", "missing", "absolute"))
def test_invalid_inventory_links_are_rejected(
    runtime_fixture: RuntimeFixture, kind: str
) -> None:
    relative = str(runtime_fixture.providers("frameworks")["QtCore"]["path"])
    target = relative
    if kind == "escape":
        target = "../outside"
        (runtime_fixture.root.parent / "outside").write_bytes(b"outside")
    elif kind == "absolute":
        target = str(runtime_fixture.root / relative)
    link = runtime_fixture.root / "alias"
    if kind != "missing":
        link.symlink_to(target)
    runtime_fixture.files["alias"] = {
        "symlink": "other" if kind == "mismatch" else target
    }
    runtime_fixture.write_inventory()
    with pytest.raises(QtRuntimeError):
        load_runtime_manifest(runtime_fixture.write())


def test_unrelated_inventory_bytes_are_not_rehashed(
    runtime_fixture: RuntimeFixture,
) -> None:
    path = runtime_fixture.root / "other-resource"
    path.write_bytes(b"before")
    runtime_fixture.files[path.name] = {"sha256": digest(b"before"), "bytes": 6}
    runtime_fixture.write_inventory()
    path.write_bytes(b"after!")
    load_runtime_manifest(runtime_fixture.write())


def test_runtime_hash_size_limit_and_boundary(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = tmp_path / "provider"
    monkeypatch.setattr(records, "BINARY_LIMIT", 4)
    path.write_bytes(b"1234")
    assert runtime_file_sha256(path) == digest(b"1234")
    path.write_bytes(b"12345")
    with pytest.raises(QtRuntimeError, match="oversized"):
        runtime_file_sha256(path)


def test_runtime_hash_detects_growth_during_read(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = tmp_path / "provider"
    path.write_bytes(b"")
    monkeypatch.setattr(records, "BINARY_LIMIT", 4)
    monkeypatch.setattr(Path, "open", lambda *args, **kwargs: io.BytesIO(b"12345"))
    with pytest.raises(QtRuntimeError, match="Oversized"):
        runtime_file_sha256(path)
