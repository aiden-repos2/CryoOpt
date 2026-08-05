import json
from pathlib import Path

import pytest
from tests.unit._frozen_runtime_fixture import FrozenFixture, make_frozen
from tools.desktop.frozen_runtime_audit import (
    audit_bundle_collection,
    read_bundle_audit,
)
from tools.desktop.frozen_runtime_inventory import bundle_runtime_inventory
from tools.desktop.frozen_runtime_links import loader_alias_target
from tools.desktop.frozen_runtime_manifest import emit_frozen_manifest

from cryoopt.gui.qt_runtime_manifest import QtRuntimeError, load_runtime_manifest

_NAMES = (
    "QtCore",
    "libpyside6.abi3.6.11.dylib",
    "libpyside6qml.abi3.6.11.dylib",
    "libshiboken6.abi3.6.11.dylib",
)


@pytest.fixture
def frozen(tmp_path: Path) -> FrozenFixture:
    return make_frozen(tmp_path)


def test_all_actual_native_loader_aliases_are_audited_and_inventoried(
    frozen: FrozenFixture,
) -> None:
    entries, _ = read_bundle_audit(frozen.context)
    audited = {str(item["destination"]): item for item in entries}
    names = {name for name, _ in frozen.context.manifest.frameworks} | set(_NAMES)
    path = emit_frozen_manifest(frozen.bundle, frozen.context)
    manifest = load_runtime_manifest(path)
    files = json.loads(manifest.inventory.path.read_text())["files"]
    for base in ("Frameworks", "Resources"):
        for name in names:
            relative = f"{base}/{name}"
            assert audited[relative]["typecode"] == "SYMLINK"
            assert files[relative] == {"symlink": audited[relative]["target"]}
    assert bundle_runtime_inventory(frozen.bundle)["files"] == files
    assert (frozen.root / "Resources/QtCore").resolve() == (
        frozen.root / "Frameworks/PySide6/Qt/lib/QtCore.framework/Versions/A/QtCore"
    )


@pytest.mark.parametrize("base", ("Frameworks", "Resources"))
@pytest.mark.parametrize("name", _NAMES)
@pytest.mark.parametrize("change", ("wrong", "regular", "dangling", "cycle", "escape"))
def test_actual_loader_alias_must_keep_its_corresponding_canonical_binary(
    frozen: FrozenFixture,
    base: str,
    name: str,
    change: str,
) -> None:
    path = frozen.root / base / name
    path.unlink()
    if change == "regular":
        path.write_bytes(b"not a loader link")
    else:
        target = {
            "wrong": "../Frameworks/PySide6/Qt/lib/QtGui.framework/Versions/A/QtGui",
            "dangling": "missing",
            "cycle": name,
            "escape": "../../outside",
        }[change]
        if change == "escape":
            (frozen.bundle / "outside").write_bytes(b"outside runtime")
        path.symlink_to(target)
    with pytest.raises((QtRuntimeError, OSError, RuntimeError)):
        emit_frozen_manifest(frozen.bundle, frozen.context)
    assert not (frozen.records / "qt-runtime-files.json").exists()


@pytest.mark.parametrize("name", _NAMES)
def test_final_toc_rejects_wrong_name_target_before_copying(
    frozen: FrozenFixture,
    name: str,
) -> None:
    destination = f"Contents/Frameworks/{name}"
    target = "PySide6/Qt/lib/QtGui.framework/Versions/A/QtGui"
    toc = [
        (dest, target if dest == destination else source, kind)
        for dest, source, kind in frozen.toc
    ]
    with pytest.raises(QtRuntimeError, match="audited binary"):
        audit_bundle_collection(frozen.context, toc)


def test_final_toc_rejects_a_regular_file_at_an_alias_destination(
    frozen: FrozenFixture,
) -> None:
    native = dict(frozen.context.manifest.frameworks)["QtCore"].path
    toc = [
        (dest, str(native), "BINARY")
        if dest == "Contents/Frameworks/QtCore"
        else (dest, source, kind)
        for dest, source, kind in frozen.toc
    ]
    with pytest.raises(QtRuntimeError, match="must be symbolic links"):
        audit_bundle_collection(frozen.context, toc)


def test_final_toc_rejects_an_alias_to_an_unaudited_canonical_target(
    frozen: FrozenFixture,
) -> None:
    toc = [
        *frozen.toc,
        (
            "Contents/Frameworks/QtUnknown",
            "PySide6/Qt/lib/QtUnknown.framework/Versions/A/QtUnknown",
            "SYMLINK",
        ),
    ]
    with pytest.raises(QtRuntimeError, match="unresolved link"):
        audit_bundle_collection(frozen.context, toc)


def test_physical_alias_omitted_from_final_audit_cannot_be_silently_ignored(
    frozen: FrozenFixture,
) -> None:
    frozen.toc = [
        item
        for item in frozen.toc
        if item[0]
        not in {
            "Contents/Frameworks/QtCore",
            "Contents/Resources/QtCore",
        }
    ]
    frozen.publish_audit()
    with pytest.raises(QtRuntimeError, match="no collection audit"):
        emit_frozen_manifest(frozen.bundle, frozen.context)


@pytest.mark.parametrize("change", ("target", "removed"))
def test_post_signature_verification_rechecks_the_recorded_alias_links(
    frozen: FrozenFixture,
    change: str,
) -> None:
    emit_frozen_manifest(frozen.bundle, frozen.context)
    path = frozen.root / "Resources/QtCore"
    path.unlink()
    if change == "target":
        path.symlink_to("../Frameworks/QtGui")
    with pytest.raises((QtRuntimeError, OSError)):
        bundle_runtime_inventory(frozen.bundle)


@pytest.mark.parametrize(
    "relative",
    (
        "Frameworks/libpyside6.abi3.6.12.dylib",
        "Resources/libunrelated.dylib",
        "Frameworks/QtCore/extra",
        "Elsewhere/QtCore",
    ),
)
def test_alias_allowance_does_not_expand_to_arbitrary_libraries(relative: str) -> None:
    assert loader_alias_target(relative) is None
