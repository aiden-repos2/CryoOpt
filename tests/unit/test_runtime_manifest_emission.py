import json
from pathlib import Path
from typing import cast

import pytest
from tests.unit._qt_runtime_staging_fixture import make_runtime, write
from tools.desktop import runtime_manifest as emission
from tools.desktop import stage_qt_runtime
from tools.desktop.build_inventory import bundle_inventory, file_hash
from tools.desktop.runtime_manifest import emit_source_manifest

from cryoopt.gui.qt_runtime_manifest import PATCH_NAMES, load_runtime_manifest


@pytest.fixture
def staged(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    fixture = make_runtime(tmp_path / "inputs")
    for name in ("QtCore", "QtGui", "QtWidgets"):
        write(fixture.site / f"PySide6/{name}.abi3.so", b"test extension")
    write(
        fixture.site / "PySide6/Qt/lib/QtWebEngineWidgets.framework/"
        "Versions/A/QtWebEngineWidgets",
        b"retained test framework",
    )
    patches = tuple(tmp_path / "patches" / name for name in PATCH_NAMES)
    for path in patches:
        write(path, b"test patch")
    monkeypatch.setattr(stage_qt_runtime, "relocate_providers", lambda *_: [])
    root = tmp_path / "staged"
    stage_qt_runtime.stage_runtime(
        fixture.site, fixture.libraries, fixture.cocoa, fixture.offscreen, root, patches
    )
    return root


def test_emit_source_manifest_preserves_complete_staged_tree(staged: Path) -> None:
    before = bundle_inventory(staged / "python")
    records = {
        name: (staged / name).read_bytes()
        for name in ("stage.json", "stage-files.json", "stage-inputs.json")
    }
    path = emit_source_manifest(staged)
    manifest = load_runtime_manifest(path)
    assert manifest.layout == "source"
    assert manifest.python_root == staged / "python"
    assert len(manifest.bindings) == 6
    assert {name for name, _ in manifest.frameworks} >= {
        "QtCore",
        "QtDBus",
        "QtNetwork",
        "QtQml",
        "QtQuick",
        "QtWebEngineWidgets",
    }
    assert {name for name, _ in manifest.plugins} == {"cocoa", "offscreen"}
    assert manifest.inventory.sha256 == file_hash(staged / "qt-runtime-files.json")
    actual = json.loads(manifest.inventory.path.read_text())
    assert actual["bytes"] == before["bytes"]
    assert actual["files"] == {
        f"python/{name}": item
        for name, item in cast(dict[str, object], before["files"]).items()
    }
    assert bundle_inventory(staged / "python") == before
    assert all((staged / name).read_bytes() == data for name, data in records.items())


@pytest.mark.parametrize(
    "name", ("qt-runtime.json", "qt-runtime-files.json", "qt-runtime.pending.json")
)
def test_emission_preserves_existing_startup_record(staged: Path, name: str) -> None:
    path = write(staged / name, b"previous record")
    with pytest.raises(ValueError, match="already exist"):
        emit_source_manifest(staged)
    assert path.read_bytes() == b"previous record"


@pytest.mark.parametrize("change", ("file", "added", "inputs", "inventory", "provider"))
def test_inconsistent_stage_is_rejected_before_startup_publication(
    staged: Path, change: str
) -> None:
    if change == "file":
        (staged / "python/PySide6/QtCore.abi3.so").write_bytes(b"changed")
    elif change == "added":
        write(staged / "python/unrecorded.txt", b"new")
    elif change in {"inputs", "inventory"}:
        filename = "stage-inputs.json" if change == "inputs" else "stage-files.json"
        (staged / filename).write_text("{}")
    else:
        path = staged / "stage.json"
        record = json.loads(path.read_text())
        record["providers"] = {}
        path.write_text(json.dumps(record))
    with pytest.raises(ValueError):
        emit_source_manifest(staged)
    assert not (staged / "qt-runtime.json").exists()
    assert not (staged / "qt-runtime-files.json").exists()


def test_partial_stage_is_not_a_startup_input(staged: Path) -> None:
    path = staged / "stage.json"
    path.rename(staged / "incomplete-stage.json")
    with pytest.raises(FileNotFoundError):
        emit_source_manifest(staged)
    assert not (staged / "qt-runtime.json").exists()


def test_runtime_change_during_emission_never_publishes_final_manifest(
    staged: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    calls = 0

    def inventory_with_change(root: Path) -> dict[str, object]:
        nonlocal calls
        calls += 1
        if calls == 2:
            (root / "PySide6/assets/application.svg").write_bytes(b"changed asset")
        return bundle_inventory(root)

    monkeypatch.setattr(emission, "bundle_inventory", inventory_with_change)
    with pytest.raises(ValueError, match="changed while recording"):
        emit_source_manifest(staged)
    assert calls == 2
    assert (staged / "qt-runtime.pending.json").exists()
    assert not (staged / "qt-runtime.json").exists()
