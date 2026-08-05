import json
from pathlib import Path

import pytest
from tests.unit._frozen_runtime_fixture import FrozenFixture, make_frozen
from tools.desktop.frozen_runtime_audit import (
    audit_bundle_collection,
    read_bundle_audit,
)
from tools.desktop.frozen_runtime_manifest import emit_frozen_manifest

from cryoopt.gui.qt_runtime_manifest import QtRuntimeError


@pytest.fixture
def frozen(tmp_path: Path) -> FrozenFixture:
    return make_frozen(tmp_path)


def test_final_audit_retains_source_hashes_and_generated_links(
    frozen: FrozenFixture,
) -> None:
    entries, metadata = read_bundle_audit(frozen.context)
    assert len(metadata) == 4
    assert all(
        str(item["destination"]).startswith(("Frameworks/", "Resources/"))
        for item in entries
    )
    assert any(item["typecode"] == "SYMLINK" for item in entries)
    assert all(item["typecode"] != "PYMODULE" for item in entries)
    data = next(item for item in entries if item["typecode"] == "DATA")
    assert Path(str(data["source"])).is_relative_to(frozen.context.manifest.python_root)


@pytest.mark.parametrize(
    "change", ("source", "extra", "missing", "duplicate", "escape")
)
def test_unknown_missing_or_misplaced_final_inputs_are_rejected(
    frozen: FrozenFixture,
    change: str,
) -> None:
    destination, source, kind = frozen.toc[0]
    if change == "source":
        frozen.toc[0] = (destination, str(frozen.bundle / "unknown"), kind)
    elif change == "extra":
        frozen.toc.append(
            ("Contents/Frameworks/PySide6/unknown.bin", "unknown", "BINARY")
        )
    elif change == "missing":
        frozen.toc.pop(0)
    elif change == "duplicate":
        frozen.toc.append(frozen.toc[0])
    else:
        frozen.toc[0] = ("Contents/Frameworks/Other/file", source, kind)
    with pytest.raises(QtRuntimeError):
        audit_bundle_collection(frozen.context, frozen.toc)


@pytest.mark.parametrize(
    "target",
    (
        "/tmp/external",
        "../../MacOS/CryoOpt",
        "missing",
        "cycle",
    ),
)
def test_final_link_audit_rejects_external_unresolved_and_cyclic_links(
    frozen: FrozenFixture,
    target: str,
) -> None:
    frozen.toc.append(("Contents/Frameworks/PySide6/cycle", target, "SYMLINK"))
    with pytest.raises(QtRuntimeError):
        audit_bundle_collection(frozen.context, frozen.toc)


@pytest.mark.parametrize("record", ("analysis", "final"))
@pytest.mark.parametrize("change", ("manifest", "inventory", "hash", "entries"))
def test_changed_audit_records_never_publish(
    frozen: FrozenFixture,
    record: str,
    change: str,
) -> None:
    filename = (
        "qt-collection.json" if record == "analysis" else "qt-bundle-collection.json"
    )
    path = frozen.source.root.parent / filename
    data = json.loads(path.read_text())
    key = {
        "manifest": "manifest_path",
        "inventory": "runtime_inventory_sha256",
        "hash": "manifest_sha256",
        "entries": "entries",
    }[change]
    data[key] = [] if key == "entries" else "changed"
    path.write_text(json.dumps(data))
    with pytest.raises(QtRuntimeError):
        emit_frozen_manifest(frozen.bundle, frozen.context)
    assert not (frozen.records / "qt-runtime.json").exists()


def test_changed_unused_source_is_rejected_by_complete_input_inventory(
    frozen: FrozenFixture,
) -> None:
    (frozen.source.root / "python/PySide6/extra.txt").write_bytes(b"new source")
    with pytest.raises(QtRuntimeError, match="complete inventory"):
        emit_frozen_manifest(frozen.bundle, frozen.context)


def test_swapped_provider_origins_do_not_become_valid_final_providers(
    frozen: FrozenFixture,
) -> None:
    first, second = frozen.toc[0], frozen.toc[1]
    frozen.toc[0] = (first[0], second[1], second[2])
    frozen.toc[1] = (second[0], first[1], first[2])
    with pytest.raises(QtRuntimeError, match="audited"):
        frozen.publish_audit()
        emit_frozen_manifest(frozen.bundle, frozen.context)


def test_missing_collection_record_cannot_attest_an_existing_bundle(
    frozen: FrozenFixture,
) -> None:
    (frozen.source.root.parent / "qt-bundle-collection.json").unlink()
    with pytest.raises(OSError):
        emit_frozen_manifest(frozen.bundle, frozen.context)
    assert not (frozen.records / "qt-runtime-files.json").exists()
