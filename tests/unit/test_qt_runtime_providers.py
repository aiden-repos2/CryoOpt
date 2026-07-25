"""Checks imported extensions and loaded providers using inert runtime doubles."""

import sys
from dataclasses import replace
from importlib import metadata
from pathlib import Path
from types import ModuleType
from typing import cast

import pytest
from tests.unit._qt_runtime_bootstrap_fixture import RuntimeFixture, file_record
from tests.unit._qt_runtime_bootstrap_fixture import runtime_fixture as runtime_fixture

from cryoopt.gui import qt_runtime_bootstrap
from cryoopt.gui.qt_runtime_manifest import QtRuntimeError


def prepared(
    runtime: RuntimeFixture, *, desktop: bool = False
) -> qt_runtime_bootstrap.RuntimeSelection:
    selection = qt_runtime_bootstrap.prepare_runtime(Path("selected.json"))
    runtime.import_bindings(desktop=desktop)
    if desktop:
        runtime.images[:] = [
            (name, record.path) for name, record in runtime.manifest.frameworks
        ]
    return selection


@pytest.mark.parametrize("desktop", (False, True))
def test_matches_all_imported_and_loaded_providers_without_more_imports(
    runtime_fixture: RuntimeFixture, desktop: bool
) -> None:
    selection = prepared(runtime_fixture, desktop=desktop)
    modules = set(sys.modules)
    qt_runtime_bootstrap.verify_runtime(selection, desktop=desktop)
    assert set(sys.modules) == modules


@pytest.mark.parametrize("package", ("PySide6", "shiboken6"))
@pytest.mark.parametrize("fault", ("version", "path", "search-root", "absent"))
def test_package_identity_must_still_match_the_selection(
    runtime_fixture: RuntimeFixture, package: str, fault: str
) -> None:
    selection = prepared(runtime_fixture)
    module = runtime_fixture.modules[package]
    if fault == "version":
        module.__version__ = "6.11.3"
    elif fault == "path":
        module.__file__ = f"/stock/{package}/__init__.py"
    elif fault == "search-root":
        module.__path__ = [f"/stock/{package}"]
    else:
        runtime_fixture.monkeypatch.delitem(sys.modules, package)
    with pytest.raises(QtRuntimeError):
        qt_runtime_bootstrap.verify_runtime(selection)


@pytest.mark.parametrize(
    "name", ("PySide6", "PySide6-Addons", "PySide6-Essentials", "shiboken6")
)
@pytest.mark.parametrize("fault", ("version", "path", "absent"))
def test_every_distribution_matches_the_selected_packages(
    runtime_fixture: RuntimeFixture, name: str, fault: str
) -> None:
    selection = prepared(runtime_fixture)
    distribution = runtime_fixture.distributions[name]
    if fault == "version":
        distribution.version = "6.11.1"
    elif fault == "path":
        distribution.locate_file = lambda package: Path("/stock") / package
    else:
        original = runtime_fixture.distributions.__getitem__

        def missing(query: str) -> object:
            if query == name:
                raise metadata.PackageNotFoundError(query)
            return original(query)

        runtime_fixture.monkeypatch.setattr(metadata, "distribution", missing)
    with pytest.raises(QtRuntimeError, match="metadata"):
        qt_runtime_bootstrap.verify_runtime(selection)


@pytest.mark.parametrize(
    "name", ("PySide6.QtCore", "shiboken6.Shiboken", "PySide6.QtNetwork")
)
@pytest.mark.parametrize("fault", ("path", "hash", "unrecorded"))
def test_direct_and_implicit_extensions_have_recorded_paths_and_bytes(
    runtime_fixture: RuntimeFixture, name: str, fault: str
) -> None:
    selection = prepared(runtime_fixture)
    module = runtime_fixture.modules[name]
    runtime_fixture.monkeypatch.setitem(sys.modules, name, cast(ModuleType, module))
    record = dict(selection.manifest.bindings)[name]
    if fault == "path":
        module.__file__ = str(
            file_record(selection.manifest.root / "stock.abi3.so").path
        )
    elif fault == "hash":
        record.path.write_bytes(b"modified provider")
    else:
        selection = replace(
            selection,
            manifest=replace(
                selection.manifest,
                bindings=tuple(
                    item for item in selection.manifest.bindings if item[0] != name
                ),
            ),
        )
    with pytest.raises(QtRuntimeError):
        qt_runtime_bootstrap.verify_runtime(selection)


def test_desktop_requires_imported_webengine_bindings(
    runtime_fixture: RuntimeFixture,
) -> None:
    selection = prepared(runtime_fixture)
    with pytest.raises(QtRuntimeError, match=r"not imported.*WebEngine"):
        qt_runtime_bootstrap.verify_runtime(selection, desktop=True)


@pytest.mark.parametrize("name", ("QtCore", "QtDBus", "QtWebEngineCore", "QtNetwork"))
@pytest.mark.parametrize("fault", ("path", "hash", "unrecorded"))
def test_all_loaded_frameworks_must_match_recorded_paths_and_bytes(
    runtime_fixture: RuntimeFixture, name: str, fault: str
) -> None:
    selection = prepared(runtime_fixture, desktop=True)
    record = dict(selection.manifest.frameworks)[name]
    if fault == "path":
        replacement = file_record(
            selection.manifest.root / "stock.framework/Versions/A/QtStock"
        )
        runtime_fixture.images[:] = [
            (key, replacement.path if key == name else path)
            for key, path in runtime_fixture.images
        ]
    elif fault == "hash":
        record.path.write_bytes(b"modified framework")
    else:
        selection = replace(
            selection,
            manifest=replace(
                selection.manifest,
                frameworks=tuple(
                    item for item in selection.manifest.frameworks if item[0] != name
                ),
            ),
        )
    with pytest.raises(QtRuntimeError):
        qt_runtime_bootstrap.verify_runtime(selection, desktop=True)


def test_retained_dbus_is_required_even_without_its_python_extension(
    runtime_fixture: RuntimeFixture,
) -> None:
    selection = prepared(runtime_fixture)
    runtime_fixture.images[:] = [
        image for image in runtime_fixture.images if image[0] != "QtDBus"
    ]
    with pytest.raises(QtRuntimeError, match=r"not loaded.*QtDBus"):
        qt_runtime_bootstrap.verify_runtime(selection)


@pytest.mark.parametrize("fault", ("version", "libraries", "plugins"))
def test_qt_reported_version_and_directories_must_match(
    runtime_fixture: RuntimeFixture, fault: str
) -> None:
    selection = prepared(runtime_fixture)
    core = runtime_fixture.modules["PySide6.QtCore"]
    if fault == "version":
        core.qVersion = lambda: "6.11.3"
    else:
        original = core.QLibraryInfo.path
        index = 1 if fault == "libraries" else 2
        core.QLibraryInfo.path = lambda kind: (
            "/stock" if kind == index else original(kind)
        )
    with pytest.raises(QtRuntimeError):
        qt_runtime_bootstrap.verify_runtime(selection)


@pytest.mark.parametrize("fault", ("platform", "loader"))
def test_environment_changes_after_selection_are_rejected(
    runtime_fixture: RuntimeFixture, fault: str
) -> None:
    selection = prepared(runtime_fixture)
    name = "QT_QPA_PLATFORM" if fault == "platform" else "DYLD_FRAMEWORK_PATH"
    runtime_fixture.monkeypatch.setenv(
        name, "offscreen" if fault == "platform" else "/stock"
    )
    with pytest.raises(QtRuntimeError):
        qt_runtime_bootstrap.verify_runtime(selection)
