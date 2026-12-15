import importlib.metadata as metadata
import shutil
import sys
from pathlib import Path
from types import ModuleType
from typing import Any

import pytest
from tests.unit._matched_build_fixture import add_file, make_runtime
from tests.unit._qt_runtime_manifest_fixture import RuntimeFixture
from tests.unit._qt_runtime_staging_fixture import inventory
from tools.desktop.matched_build import (
    load_build_record,
    prepare_matched_build,
    select_build_runtime,
    verify_build_input,
    write_build_record,
)

from cryoopt.gui.qt_runtime_records import QtRuntimeError


@pytest.fixture(autouse=True)
def native_host(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("tools.desktop.matched_build.sys.platform", "darwin")
    monkeypatch.setattr("tools.desktop.matched_build.platform.machine", lambda: "arm64")


def test_private_build_copy_preserves_exact_inputs_and_confined_links(
    tmp_path: Path,
) -> None:
    runtime = make_runtime(tmp_path / "selected")
    before = inventory(runtime.root)
    context = prepare_matched_build(runtime.path, tmp_path / "build")
    assert inventory(runtime.root) == before
    assert context.original_manifest_path == runtime.path
    assert context.manifest_path == tmp_path / "build/runtime/qt-runtime.json"
    assert context.manifest_path.read_bytes() == runtime.path.read_bytes()
    assert inventory(context.manifest.python_root) == inventory(runtime.root / "python")
    assert (
        context.manifest.libraries / "QtCore.framework/Versions/Current"
    ).readlink() == Path("A")
    record = tmp_path / "build/qt-build.json"
    write_build_record(context, record)
    assert load_build_record(record) == context
    assert inventory(runtime.root) == before
    with pytest.raises(ValueError, match="existing"):
        prepare_matched_build(runtime.path, tmp_path / "build")
    with pytest.raises(ValueError, match="overlap"):
        prepare_matched_build(runtime.path, runtime.root)


@pytest.mark.parametrize(
    "change", ("asset", "extra", "missing", "absolute-link", "escape-link", "special")
)
def test_bad_source_inventory_cannot_create_usable_copy(
    tmp_path: Path, change: str
) -> None:
    runtime = make_runtime(tmp_path / "selected")
    python = runtime.root / "python"
    asset = python / "PySide6/Qt/qml/module.qml"
    if change == "asset":
        asset.write_bytes(b"changed")
    elif change == "missing":
        asset.unlink()
    elif change == "extra":
        (python / "unexpected").write_bytes(b"unrecorded")
    elif change == "special":
        import os

        os.mkfifo(python / "pipe")
    else:
        outside = tmp_path / "outside"
        outside.write_bytes(b"outside")
        (python / "link").symlink_to(
            asset if change == "absolute-link" else "../../outside"
        )
    with pytest.raises((QtRuntimeError, ValueError)):
        prepare_matched_build(runtime.path, tmp_path / "build")
    assert not (tmp_path / "build/runtime/qt-runtime.json").exists()


def test_input_mutation_during_copy_is_rejected(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    runtime = make_runtime(tmp_path / "selected")
    original = shutil.copytree

    def changed(source: Any, destination: Any, *args: Any, **kwargs: Any) -> str:
        result = str(original(source, destination, *args, **kwargs))
        if Path(source) == runtime.root / "python":
            (runtime.root / "python/PySide6/Qt/qml/module.qml").write_bytes(b"changed")
        return result

    monkeypatch.setattr(shutil, "copytree", changed)
    with pytest.raises(QtRuntimeError, match="inventory"):
        prepare_matched_build(runtime.path, tmp_path / "build")


def test_failed_copy_and_reused_destination_are_preserved(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    runtime = make_runtime(tmp_path / "selected")
    before = inventory(runtime.root)

    def fail(*args: Any, **kwargs: Any) -> None:
        raise OSError("copy interrupted")

    monkeypatch.setattr(shutil, "copytree", fail)
    with pytest.raises(OSError, match="interrupted"):
        prepare_matched_build(runtime.path, tmp_path / "build")
    assert inventory(runtime.root) == before
    assert not (tmp_path / "build/runtime/qt-runtime.json").exists()
    with pytest.raises(ValueError, match="existing"):
        prepare_matched_build(runtime.path, tmp_path / "build")


@pytest.fixture
def fresh_driver() -> None:
    if any(name.partition(".")[0] in {"PySide6", "shiboken6"} for name in sys.modules):
        pytest.skip(
            "Run the build driver tests with -p no:pytest-qt --ignore=tests/gui"
        )


@pytest.mark.usefixtures("fresh_driver")
def test_build_selection_precedes_metadata_without_importing_bindings(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    runtime = make_runtime(tmp_path / "selected")
    competing = make_runtime(tmp_path / "installed")
    monkeypatch.setattr(sys, "path", [str(competing.root / "python"), *sys.path])
    context = prepare_matched_build(runtime.path, tmp_path / "build")
    origins = select_build_runtime(context)
    assert sys.path[0] == str(context.manifest.python_root)
    assert set(origins) == {"python_root", "packages", "distributions"}
    assert len(origins["distributions"]) == 4  # type: ignore[arg-type]
    assert str(metadata.distribution("PySide6").locate_file("")) == str(
        context.manifest.python_root
    )
    assert "PySide6" not in sys.modules and "shiboken6" not in sys.modules


@pytest.mark.parametrize(
    "preloaded", ("PySide6", "PySide6.QtCore", "shiboken6.Shiboken")
)
def test_build_selection_rejects_preloaded_bindings(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, preloaded: str
) -> None:
    runtime = make_runtime(tmp_path / "selected")
    context = prepare_matched_build(runtime.path, tmp_path / "build")
    original = sys.path[:]
    monkeypatch.setitem(sys.modules, preloaded, ModuleType(preloaded))
    with pytest.raises(QtRuntimeError, match="before importing"):
        select_build_runtime(context)
    assert sys.path == original


@pytest.mark.usefixtures("fresh_driver")
def test_shadowed_spec_restores_build_import_path(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    runtime = make_runtime(tmp_path / "selected")
    context = prepare_matched_build(runtime.path, tmp_path / "build")
    original = sys.path[:]
    monkeypatch.setattr(
        "tools.desktop.matched_build_checks.importlib.util.find_spec", lambda name: None
    )
    with pytest.raises(QtRuntimeError, match="shadows"):
        select_build_runtime(context)
    assert sys.path == original


def test_changed_copy_and_build_record_are_rejected(tmp_path: Path) -> None:
    runtime = make_runtime(tmp_path / "selected")
    context = prepare_matched_build(runtime.path, tmp_path / "build")
    record = tmp_path / "build/qt-build.json"
    write_build_record(context, record)
    assert load_build_record(record) == context
    (context.manifest.python_root / "PySide6/Qt/qml/module.qml").write_bytes(b"changed")
    with pytest.raises(QtRuntimeError, match="inventory"):
        verify_build_input(context)
    with pytest.raises(QtRuntimeError, match="inventory"):
        load_build_record(record)


@pytest.mark.parametrize("bad", ("version", "missing", "duplicate"))
def test_selected_metadata_must_be_complete_and_exact(tmp_path: Path, bad: str) -> None:
    runtime = make_runtime(tmp_path / "selected")
    relative = "python/PySide6-6.11.2.dist-info/METADATA"
    if bad == "version":
        add_file(runtime, relative, b"Name: PySide6\nVersion: 6.11.1\n")
    elif bad == "missing":
        (runtime.root / relative).unlink()
        del runtime.files[relative]
    else:
        for name, data in (
            ("METADATA", b"Name: PySide6\nVersion: 6.11.2\n"),
            ("RECORD", b"duplicate-6.11.2.dist-info/METADATA,,\n"),
        ):
            add_file(runtime, f"python/duplicate-6.11.2.dist-info/{name}", data)
    runtime.write_inventory()
    runtime.write()
    with pytest.raises(ValueError):
        prepare_matched_build(runtime.path, tmp_path / "build")


@pytest.mark.parametrize(
    ("system", "machine"), (("linux", "aarch64"), ("darwin", "x86_64"))
)
@pytest.mark.usefixtures("fresh_driver")
def test_non_native_host_cannot_prepare_select_or_load(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, system: str, machine: str
) -> None:
    runtime = make_runtime(tmp_path / "selected")
    context = prepare_matched_build(runtime.path, tmp_path / "build")
    record = tmp_path / "build/qt-build.json"
    write_build_record(context, record)
    monkeypatch.setattr("tools.desktop.matched_build.sys.platform", system)
    monkeypatch.setattr("tools.desktop.matched_build.platform.machine", lambda: machine)
    with pytest.raises(QtRuntimeError, match="native macOS ARM64"):
        prepare_matched_build(runtime.path, tmp_path / "other-build")
    with pytest.raises(QtRuntimeError, match="native macOS ARM64"):
        select_build_runtime(context)
    with pytest.raises(QtRuntimeError, match="native macOS ARM64"):
        load_build_record(record)
    assert not (tmp_path / "other-build").exists()


def test_frozen_input_cannot_be_reused_as_a_source_build(tmp_path: Path) -> None:
    runtime = RuntimeFixture(tmp_path / "frozen", layout="frozen")
    with pytest.raises(QtRuntimeError, match="source-layout"):
        prepare_matched_build(runtime.path, tmp_path / "build")
    assert not (tmp_path / "build").exists()


@pytest.mark.usefixtures("fresh_driver")
def test_shadowed_metadata_restores_build_import_path(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    runtime = make_runtime(tmp_path / "selected")
    context = prepare_matched_build(runtime.path, tmp_path / "build")
    outside = metadata.PathDistribution(
        runtime.root / "python/PySide6-6.11.2.dist-info"
    )
    monkeypatch.setattr(metadata, "distribution", lambda name: outside)
    original = sys.path[:]
    with pytest.raises(QtRuntimeError, match="metadata resolution shadows"):
        select_build_runtime(context)
    assert sys.path == original
