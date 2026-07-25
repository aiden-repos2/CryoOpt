"""Full-runtime selection has no Qt imports and rolls back failed path changes."""

import builtins
import ctypes
import importlib.util
import platform
import sys
from dataclasses import replace
from pathlib import Path
from types import ModuleType
from typing import Any

import pytest
from tests.unit._qt_runtime_bootstrap_fixture import RuntimeFixture
from tests.unit._qt_runtime_bootstrap_fixture import runtime_fixture as runtime_fixture

from cryoopt.gui import qt_runtime_bootstrap
from cryoopt.gui.qt_runtime_manifest import QtRuntimeError


def test_source_selection_only_prepends_the_recorded_root(
    runtime_fixture: RuntimeFixture,
) -> None:
    original = sys.path[:]
    selection = qt_runtime_bootstrap.prepare_runtime(Path("selected.json"))
    assert selection.manifest is runtime_fixture.manifest
    assert selection.platform == "cocoa"
    assert sys.path == [str(selection.manifest.python_root), *original]
    assert not any(name in sys.modules for name in runtime_fixture.modules)


@pytest.mark.parametrize("name", ("PySide6", "PySide6.QtCore", "shiboken6.Shiboken"))
def test_preloaded_packages_or_extensions_are_rejected_before_mutation(
    runtime_fixture: RuntimeFixture, name: str
) -> None:
    original = sys.path[:]
    runtime_fixture.monkeypatch.setitem(sys.modules, name, ModuleType(name))
    with pytest.raises(QtRuntimeError, match="before importing bindings"):
        qt_runtime_bootstrap.prepare_runtime(Path("selected.json"))
    assert sys.path == original


@pytest.mark.parametrize("name", qt_runtime_bootstrap._LOADER_OVERRIDES)
def test_loader_overrides_are_not_silently_accepted(
    runtime_fixture: RuntimeFixture, name: str
) -> None:
    original = sys.path[:]
    runtime_fixture.monkeypatch.setenv(name, "/another/runtime")
    with pytest.raises(QtRuntimeError, match="loader overrides"):
        qt_runtime_bootstrap.prepare_runtime(Path("selected.json"))
    assert sys.path == original


@pytest.mark.parametrize("platform", ("cocoa", "offscreen", "", "minimal"))
def test_only_supported_platform_choices_are_preserved(
    runtime_fixture: RuntimeFixture, platform: str
) -> None:
    runtime_fixture.monkeypatch.setenv("QT_QPA_PLATFORM", platform)
    if platform == "minimal":
        with pytest.raises(QtRuntimeError, match="Cocoa or offscreen"):
            qt_runtime_bootstrap.prepare_runtime(Path("selected.json"))
    else:
        selection = qt_runtime_bootstrap.prepare_runtime(Path("selected.json"))
        assert selection.platform == (platform or "cocoa")


@pytest.mark.parametrize(
    "target", ("linux", "x86_64", "source-frozen", "frozen-source")
)
def test_target_and_process_layout_must_match(
    runtime_fixture: RuntimeFixture, target: str
) -> None:
    original = sys.path[:]
    if target == "linux":
        runtime_fixture.monkeypatch.setattr(sys, "platform", target)
    elif target == "x86_64":
        runtime_fixture.monkeypatch.setattr(platform, "machine", lambda: target)
    elif target == "source-frozen":
        runtime_fixture.monkeypatch.setattr(sys, "frozen", True)
    else:
        runtime_fixture.manifest = replace(runtime_fixture.manifest, layout="frozen")
    with pytest.raises(QtRuntimeError):
        qt_runtime_bootstrap.prepare_runtime(Path("selected.json"))
    assert sys.path == original


@pytest.mark.parametrize("package", ("PySide6", "shiboken6"))
@pytest.mark.parametrize(
    "fault", ("absent", "origin", "search-root", "namespace", "failure")
)
def test_shadowed_or_unresolvable_packages_restore_the_original_path(
    runtime_fixture: RuntimeFixture, package: str, fault: str
) -> None:
    original = sys.path[:]
    spec = runtime_fixture.specs[package]
    if fault == "absent":
        del runtime_fixture.specs[package]
    elif fault == "origin":
        spec.origin = f"/stock/{package}/__init__.py"
    elif fault == "search-root":
        assert spec.submodule_search_locations is not None
        spec.submodule_search_locations.append(f"/stock/{package}")
    elif fault == "namespace":
        spec.origin = None
    else:

        def failed(name: str) -> None:
            raise ImportError("synthetic resolution failure")

        runtime_fixture.monkeypatch.setattr(importlib.util, "find_spec", failed)
    with pytest.raises(QtRuntimeError):
        qt_runtime_bootstrap.prepare_runtime(Path("selected.json"))
    assert sys.path == original


@pytest.mark.parametrize("fault", (None, "executable", "extraction", "spec"))
def test_frozen_selection_never_changes_paths_and_requires_the_same_bundle(
    runtime_fixture: RuntimeFixture, fault: str | None
) -> None:
    manifest = runtime_fixture.manifest
    python = manifest.root / "Frameworks"
    runtime_fixture.manifest = replace(manifest, layout="frozen", python_root=python)
    for package, spec in runtime_fixture.specs.items():
        spec.origin = str(python / package / "__init__.py")
        spec.submodule_search_locations = [str(python / package)]
    patch = runtime_fixture.monkeypatch
    patch.setattr(sys, "frozen", True)
    patch.setattr(sys, "_MEIPASS", str(python), raising=False)
    patch.setattr(sys, "executable", str(manifest.root / "MacOS/CryoOpt"))
    if fault == "executable":
        patch.setattr(sys, "executable", "/another/Contents/MacOS/CryoOpt")
    elif fault == "extraction":
        patch.setattr(sys, "_MEIPASS", "/another/Contents/Frameworks")
    elif fault == "spec":
        runtime_fixture.specs["PySide6"].origin = "/stock/PySide6/__init__.py"
    original = sys.path[:]
    if fault is None:
        assert (
            qt_runtime_bootstrap.prepare_runtime(Path("selected.json")).manifest.layout
            == "frozen"
        )
    else:
        with pytest.raises(QtRuntimeError):
            qt_runtime_bootstrap.prepare_runtime(Path("selected.json"))
    assert sys.path == original


def test_failed_manifest_does_not_select_a_root(
    runtime_fixture: RuntimeFixture,
) -> None:
    def failed(path: Path) -> None:
        raise QtRuntimeError("synthetic manifest failure")

    runtime_fixture.monkeypatch.setattr(
        qt_runtime_bootstrap, "load_runtime_manifest", failed
    )
    original = sys.path[:]
    with pytest.raises(QtRuntimeError, match="manifest failure"):
        qt_runtime_bootstrap.prepare_runtime(Path("selected.json"))
    assert sys.path == original


def test_plain_bootstrap_import_never_loads_qt_or_native_libraries(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    original = builtins.__import__

    def checked_import(name: str, *args: Any, **kwargs: Any) -> Any:
        assert name.split(".")[0] not in {"PySide6", "shiboken6"}
        return original(name, *args, **kwargs)

    def forbidden(*args: object) -> object:
        pytest.fail("Plain bootstrap import cannot open a native library")

    monkeypatch.setattr(builtins, "__import__", checked_import)
    monkeypatch.setattr(ctypes, "CDLL", forbidden)
    spec = importlib.util.spec_from_file_location(
        "bootstrap_import_check", qt_runtime_bootstrap.__file__
    )
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    monkeypatch.setitem(sys.modules, spec.name, module)
    spec.loader.exec_module(module)
    assert callable(module.prepare_runtime)
