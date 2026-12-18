import subprocess
import sys
from dataclasses import FrozenInstanceError
from pathlib import Path

import pytest
from tests.unit._qt_runtime_manifest_fixture import RuntimeFixture
from tests.unit._qt_runtime_manifest_fixture import runtime_fixture as runtime_fixture

from cryoopt.gui.cocoa_manifest import CocoaOverrideError
from cryoopt.gui.qt_runtime_manifest import (
    PATCH_NAMES,
    QtRuntimeError,
    load_runtime_manifest,
    runtime_file_sha256,
)
from cryoopt.gui.qt_runtime_records import FROZEN_MANIFEST_RELATIVE


@pytest.mark.parametrize("layout", ("source", "frozen"))
def test_complete_manifest_records_are_immutable(tmp_path: Path, layout: str) -> None:
    fixture = RuntimeFixture(tmp_path / "runtime", layout)
    manifest = load_runtime_manifest(fixture.path)
    assert manifest.root == fixture.root
    assert manifest.layout == layout
    expected_record = (
        FROZEN_MANIFEST_RELATIVE if layout == "frozen" else "qt-runtime.json"
    )
    assert fixture.path == fixture.root / expected_record
    assert manifest.inventory.path == fixture.path.with_name("qt-runtime-files.json")
    assert manifest.python_root == fixture.root / (
        "python" if layout == "source" else "Frameworks"
    )
    assert manifest.libraries == manifest.python_root / "PySide6/Qt/lib"
    assert tuple(name for name, _ in manifest.patches) == PATCH_NAMES
    assert set(dict(manifest.frameworks)) == {
        "QtCore",
        "QtGui",
        "QtWidgets",
        "QtDBus",
        "QtQml",
        "QtWebEngineCore",
        "QtWebEngineWidgets",
    }
    for _, provider in (*manifest.frameworks, *manifest.bindings, *manifest.plugins):
        assert provider.path.is_absolute()
        assert provider.path.resolve() == provider.path
        assert provider.sha256 == runtime_file_sha256(provider.path)
        with pytest.raises(FrozenInstanceError):
            provider.path = tmp_path  # type: ignore[misc]
    with pytest.raises(FrozenInstanceError):
        manifest.layout = "changed"  # type: ignore[misc]
    assert issubclass(QtRuntimeError, CocoaOverrideError)


@pytest.mark.parametrize(
    "key,value",
    (
        ("schema_version", True),
        ("schema_version", 1.0),
        ("schema_version", 2),
        ("layout", "other"),
        ("layout", []),
        ("platform", "linux"),
        ("architecture", "x86_64"),
        ("qt_version", "6.11.1"),
        ("pyside_version", "6.11.3"),
        ("source_revision", "a" * 40),
        ("python_root", "Frameworks"),
        ("python_root", "python/../python"),
        ("patches", []),
        ("inventory", []),
        ("unknown", 0),
    ),
)
def test_strict_manifest_fields(
    runtime_fixture: RuntimeFixture, key: str, value: object
) -> None:
    runtime_fixture.record[key] = value
    with pytest.raises(QtRuntimeError):
        load_runtime_manifest(runtime_fixture.write())


@pytest.mark.parametrize(
    "data",
    (
        b'{"layout":"source","layout":"source"}',
        b"{}",
        b"[]",
        b"null",
        b"{",
        b"\xff",
        b"[" * 2000 + b"]" * 2000,
        pytest.param(b" " * (128 * 1024 + 1), id="oversized"),
    ),
)
def test_malformed_manifest(runtime_fixture: RuntimeFixture, data: bytes) -> None:
    runtime_fixture.path.write_bytes(data)
    with pytest.raises(QtRuntimeError):
        load_runtime_manifest(runtime_fixture.path)


@pytest.mark.parametrize(
    "group,name",
    (
        ("frameworks", "QtDBus"),
        ("frameworks", "QtWebEngineCore"),
        ("bindings", "PySide6.QtWidgets"),
        ("bindings", "shiboken6.Shiboken"),
        ("plugins", "offscreen"),
    ),
)
def test_required_providers_cannot_be_omitted(
    runtime_fixture: RuntimeFixture, group: str, name: str
) -> None:
    del runtime_fixture.providers(group)[name]
    with pytest.raises(QtRuntimeError, match="missing required"):
        load_runtime_manifest(runtime_fixture.write())


@pytest.mark.parametrize(
    "group,name",
    (
        ("frameworks", "QtCore/../Other"),
        ("bindings", "os"),
        ("bindings", "PySide6.__init__"),
        ("plugins", "other"),
    ),
)
def test_names_cannot_redirect_loading(
    runtime_fixture: RuntimeFixture, group: str, name: str
) -> None:
    runtime_fixture.providers(group)[name] = next(
        iter(runtime_fixture.providers(group).values())
    )
    with pytest.raises(QtRuntimeError, match="provider name"):
        load_runtime_manifest(runtime_fixture.write())


@pytest.mark.parametrize(
    "value",
    (
        "other",
        "../escape",
        "/outside",
        "python//PySide6/QtCore.abi3.so",
        "python/PySide6/./QtCore.abi3.so",
        "python\\PySide6\\QtCore.abi3.so",
    ),
)
def test_provider_paths_are_derived_from_names(
    runtime_fixture: RuntimeFixture, value: str
) -> None:
    runtime_fixture.providers("bindings")["PySide6.QtCore"]["path"] = value
    with pytest.raises(QtRuntimeError, match="package-relative"):
        load_runtime_manifest(runtime_fixture.write())


@pytest.mark.parametrize(
    "change", ("reorder", "extra", "missing_table_repair", "hash", "unknown")
)
def test_exact_ordered_patch_contract(
    runtime_fixture: RuntimeFixture, change: str
) -> None:
    original = runtime_fixture.record["patches"]
    assert isinstance(original, list)
    patches = [dict(item) for item in original]
    if change == "reorder":
        patches.reverse()
    elif change == "extra":
        patches.append(patches[0])
    elif change == "missing_table_repair":
        patches.pop()
    elif change == "hash":
        patches[0]["sha256"] = "sha256:" + "A" * 64
    else:
        patches[0]["other"] = "value"
    runtime_fixture.record["patches"] = patches
    with pytest.raises(QtRuntimeError):
        load_runtime_manifest(runtime_fixture.write())


@pytest.mark.parametrize("kind", ("content", "missing", "link", "directory"))
def test_actual_provider_files_are_verified(
    runtime_fixture: RuntimeFixture, kind: str
) -> None:
    path = runtime_fixture.root / str(
        runtime_fixture.providers("bindings")["PySide6.QtCore"]["path"]
    )
    if kind == "content":
        path.write_bytes(b"x" * path.stat().st_size)
    else:
        original = runtime_fixture.root / "original"
        path.rename(original)
        if kind == "link":
            path.symlink_to(original)
        elif kind == "directory":
            path.mkdir()
    with pytest.raises(QtRuntimeError):
        load_runtime_manifest(runtime_fixture.path)


def test_import_does_not_load_qt() -> None:
    subprocess.run(
        [
            sys.executable,
            "-c",
            "import sys; import cryoopt.gui.qt_runtime_manifest; "
            "assert not any(n.split('.')[0] in {'PySide6','shiboken6'} "
            "for n in sys.modules)",
        ],
        check=True,
        timeout=30,
    )


def test_frozen_manifest_rejects_the_old_code_directory_location(
    tmp_path: Path,
) -> None:
    fixture = RuntimeFixture(tmp_path / "Contents", "frozen")
    old = fixture.root / "qt-runtime.json"
    old.write_bytes(fixture.path.read_bytes())
    with pytest.raises(QtRuntimeError, match="records must be in Resources"):
        load_runtime_manifest(old)


def test_frozen_inventory_must_also_be_resource_data(tmp_path: Path) -> None:
    fixture = RuntimeFixture(tmp_path / "Contents", "frozen")
    fixture.inventory_path = fixture.root / "qt-runtime-files.json"
    fixture.write_inventory()
    with pytest.raises(QtRuntimeError, match="inventory must be in Resources"):
        load_runtime_manifest(fixture.write())


def test_source_record_in_resources_keeps_its_own_parent_root(tmp_path: Path) -> None:
    fixture = RuntimeFixture(tmp_path / "Resources")
    manifest = load_runtime_manifest(fixture.path)
    assert manifest.layout == "source" and manifest.root == fixture.path.parent
    assert manifest.python_root == fixture.path.parent / "python"
