import json
from pathlib import Path

import pytest
from tests.unit._frozen_runtime_fixture import FrozenFixture, make_frozen
from tools.desktop import frozen_runtime_manifest as emission
from tools.desktop.build_inventory import bundle_inventory
from tools.desktop.frozen_runtime_inventory import (
    bundle_runtime_inventory,
    runtime_inventory,
)
from tools.desktop.frozen_runtime_manifest import emit_frozen_manifest

from cryoopt.gui.qt_runtime_manifest import QtRuntimeError, load_runtime_manifest


@pytest.fixture
def frozen(tmp_path: Path) -> FrozenFixture:
    return make_frozen(tmp_path)


def test_final_manifest_uses_collected_hashes_and_preserves_inputs(
    frozen: FrozenFixture,
) -> None:
    before = bundle_inventory(frozen.source.root)
    path = emit_frozen_manifest(frozen.bundle, frozen.context)
    manifest = load_runtime_manifest(path)
    assert path == frozen.records / "qt-runtime.json"
    assert manifest.root == frozen.root
    assert manifest.inventory.path == frozen.records / "qt-runtime-files.json"
    assert json.loads(path.read_text())["inventory"]["path"] == (
        "Resources/qt-runtime-files.json"
    )
    assert not list(frozen.root.glob("qt-runtime*.json"))
    assert manifest.layout == "frozen"
    assert manifest.python_root == frozen.root / "Frameworks"
    assert (
        dict(manifest.frameworks)["QtCore"].sha256
        != dict(frozen.context.manifest.frameworks)["QtCore"].sha256
    )
    inventory = json.loads(manifest.inventory.path.read_text())
    assert bundle_runtime_inventory(frozen.bundle) == inventory
    assert all("qt-runtime" not in name for name in inventory["files"])
    provenance = json.loads((frozen.records / "qt-runtime-build.json").read_text())
    assert provenance["status"] == "collected_not_runtime_verified"
    assert provenance["collected_inputs"]
    assert bundle_inventory(frozen.source.root) == before


@pytest.mark.parametrize(
    "name",
    (
        "qt-runtime.json",
        "qt-runtime-files.json",
        "qt-runtime.pending.json",
        "qt-runtime-build.json",
    ),
)
def test_existing_records_are_not_overwritten(frozen: FrozenFixture, name: str) -> None:
    path = frozen.records / name
    path.write_bytes(b"preserve")
    with pytest.raises(QtRuntimeError, match="already exist"):
        emit_frozen_manifest(frozen.bundle, frozen.context)
    assert path.read_bytes() == b"preserve"


@pytest.mark.parametrize(
    "name",
    (
        "qt-runtime.json",
        "qt-runtime-files.json",
        "qt-runtime.pending.json",
        "qt-runtime-build.json",
    ),
)
def test_old_root_level_records_require_a_fresh_bundle(
    frozen: FrozenFixture, name: str
) -> None:
    previous = frozen.root / name
    previous.write_bytes(b"preserve failed build")
    with pytest.raises(QtRuntimeError, match="Root-level"):
        emit_frozen_manifest(frozen.bundle, frozen.context)
    assert previous.read_bytes() == b"preserve failed build"
    assert not list(frozen.records.glob("qt-runtime*.json"))


@pytest.mark.parametrize("change", ("data", "extra", "missing", "metadata", "alias"))
def test_untrusted_or_incomplete_outputs_never_publish(
    frozen: FrozenFixture,
    change: str,
) -> None:
    asset = frozen.root / "Resources/PySide6/assets/data.txt"
    if change == "data":
        asset.write_bytes(b"changed")
    elif change == "extra":
        (asset.parent / "unknown.txt").write_bytes(b"unknown")
    elif change == "missing":
        asset.unlink()
    elif change == "metadata":
        (frozen.root / "Resources/pyside6-6.11.2.dist-info/METADATA").unlink()
    else:
        native = frozen.root / "Frameworks/PySide6/QtCore.abi3.so"
        data = native.read_bytes()
        native.unlink()
        asset.write_bytes(data)
        native.symlink_to("assets/data.txt")
    with pytest.raises((QtRuntimeError, OSError)):
        emit_frozen_manifest(frozen.bundle, frozen.context)
    assert not (frozen.records / "qt-runtime.json").exists()


@pytest.mark.parametrize("tree", ("framework", "helper"))
def test_nested_signing_records_are_inventory_outputs_not_source_claims(
    frozen: FrozenFixture,
    tree: str,
) -> None:
    base = "Frameworks/PySide6/Qt/lib/QtCore.framework/Versions/A"
    if tree == "helper":
        base = (
            "Frameworks/PySide6/Qt/lib/QtWebEngineCore.framework/Versions/A/"
            "Helpers/QtWebEngineProcess.app/Contents"
        )
    name = f"{base}/_CodeSignature/CodeResources"
    path = frozen.root / name
    path.parent.mkdir()
    path.write_bytes(b"generated seal")
    emit_frozen_manifest(frozen.bundle, frozen.context)
    record = json.loads((frozen.records / "qt-runtime-build.json").read_text())
    assert record["generated_signing_metadata"] == [name]
    files = bundle_runtime_inventory(frozen.bundle)["files"]
    assert isinstance(files, dict) and name in files


def test_outer_seal_is_excluded_but_runtime_data_changes_are_detected(
    frozen: FrozenFixture,
) -> None:
    emit_frozen_manifest(frozen.bundle, frozen.context)
    before = bundle_runtime_inventory(frozen.bundle)
    seal = frozen.root / "_CodeSignature"
    seal.mkdir()
    (seal / "CodeResources").write_bytes(b"outer seal")
    launcher = frozen.root / "MacOS"
    launcher.mkdir()
    (launcher / "CryoOpt").write_bytes(b"launcher")
    assert bundle_runtime_inventory(frozen.bundle) == before
    (frozen.root / "Resources/PySide6/assets/data.txt").write_bytes(b"changed")
    assert bundle_runtime_inventory(frozen.bundle) != before


def test_racing_output_change_leaves_no_final_record(
    frozen: FrozenFixture,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    real = runtime_inventory
    calls = 0

    def changing(root: Path, metadata: tuple[str, ...]) -> dict[str, object]:
        nonlocal calls
        calls += 1
        if calls == 2:
            (root / "Resources/PySide6/assets/data.txt").write_bytes(b"changed")
        return real(root, metadata)

    monkeypatch.setattr(emission, "runtime_inventory", changing)
    with pytest.raises(QtRuntimeError, match="changed while recording"):
        emit_frozen_manifest(frozen.bundle, frozen.context)
    assert (frozen.records / "qt-runtime.pending.json").exists()
    assert not (frozen.records / "qt-runtime.json").exists()
