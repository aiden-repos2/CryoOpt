from pathlib import Path

import pytest
from tests.unit._frozen_runtime_fixture import FrozenFixture, make_frozen
from tools.desktop import frozen_runtime_inventory as inventory
from tools.desktop.frozen_runtime_manifest import emit_frozen_manifest

from cryoopt.gui.qt_runtime_manifest import QtRuntimeError


@pytest.fixture
def frozen(tmp_path: Path) -> FrozenFixture:
    return make_frozen(tmp_path)


@pytest.mark.parametrize(
    "kind", ("absolute", "external", "broken", "nonruntime", "cycle")
)
def test_runtime_inventory_refuses_unsafe_links(
    frozen: FrozenFixture, kind: str
) -> None:
    path = frozen.root / "Resources/PySide6/assets/unsafe"
    if kind == "absolute":
        target = str(path.parent / "data.txt")
    elif kind == "external":
        outside = frozen.bundle.parent / "outside.txt"
        outside.write_bytes(b"outside")
        target = "../../../../../outside.txt"
    elif kind == "nonruntime":
        launcher = frozen.root / "MacOS"
        launcher.mkdir()
        (launcher / "CryoOpt").write_bytes(b"launcher")
        target = "../../../MacOS/CryoOpt"
    else:
        target = "unsafe" if kind == "cycle" else "missing"
    path.symlink_to(target)
    with pytest.raises((QtRuntimeError, OSError, RuntimeError)):
        emit_frozen_manifest(frozen.bundle, frozen.context)
    assert not (frozen.records / "qt-runtime.json").exists()


@pytest.mark.parametrize("limit", ("BINARY_LIMIT", "INVENTORY_ENTRIES"))
def test_inventory_size_limits_precede_record_writes(
    frozen: FrozenFixture,
    monkeypatch: pytest.MonkeyPatch,
    limit: str,
) -> None:
    monkeypatch.setattr(inventory, limit, 1)
    with pytest.raises(QtRuntimeError):
        emit_frozen_manifest(frozen.bundle, frozen.context)
    assert not (frozen.records / "qt-runtime-files.json").exists()


@pytest.mark.parametrize(
    "name",
    (
        "Frameworks/PySide6/_CodeSignature/CodeResources",
        "Resources/PySide6/assets/_CodeSignature/CodeResources",
        "Frameworks/PySide6/Qt/lib/Unknown.framework/Versions/A/_CodeSignature/CodeResources",
        "Frameworks/PySide6/Qt/lib/QtCore.framework/Versions/A/_CodeSignature/other",
    ),
)
def test_only_exact_audited_nested_signing_records_are_allowed(
    frozen: FrozenFixture,
    name: str,
) -> None:
    path = frozen.root / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(b"unclaimed")
    with pytest.raises(QtRuntimeError, match="no collection audit"):
        emit_frozen_manifest(frozen.bundle, frozen.context)


def test_nested_signature_change_is_detected_after_outer_signing(
    frozen: FrozenFixture,
) -> None:
    path = (
        frozen.root / "Frameworks/PySide6/Qt/lib/QtCore.framework/Versions/A/"
        "_CodeSignature/CodeResources"
    )
    path.parent.mkdir()
    path.write_bytes(b"first signature")
    emit_frozen_manifest(frozen.bundle, frozen.context)
    before = inventory.bundle_runtime_inventory(frozen.bundle)
    path.write_bytes(b"second signature")
    assert inventory.bundle_runtime_inventory(frozen.bundle) != before


def test_an_extra_qt_distribution_cannot_escape_the_runtime_inventory(
    frozen: FrozenFixture,
) -> None:
    path = frozen.root / "Resources/pyside6-6.0.0.dist-info"
    path.mkdir()
    (path / "METADATA").write_bytes(b"competing metadata")
    with pytest.raises(QtRuntimeError, match="unexpected Qt metadata"):
        emit_frozen_manifest(frozen.bundle, frozen.context)
    assert not (frozen.records / "qt-runtime.json").exists()
