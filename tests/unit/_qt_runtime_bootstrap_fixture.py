"""Inert packages and native-file bytes for full-runtime startup tests."""

import importlib.machinery
import importlib.util
import platform
import sys
from dataclasses import dataclass
from importlib import metadata
from pathlib import Path
from types import ModuleType, SimpleNamespace
from typing import cast

import pytest

from cryoopt.gui import qt_runtime_bootstrap, qt_runtime_providers
from cryoopt.gui.qt_runtime_manifest import (
    RuntimeFile,
    RuntimeManifest,
    runtime_file_sha256,
)

FRAMEWORKS = (
    "QtCore",
    "QtGui",
    "QtWidgets",
    "QtDBus",
    "QtWebEngineCore",
    "QtWebEngineWidgets",
    "QtNetwork",
)


def file_record(path: Path) -> RuntimeFile:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(f"Synthetic provider, never execute: {path.name}".encode())
    return RuntimeFile(path, runtime_file_sha256(path))


@dataclass
class RuntimeFixture:
    manifest: RuntimeManifest
    modules: dict[str, SimpleNamespace]
    distributions: dict[str, SimpleNamespace]
    specs: dict[str, importlib.machinery.ModuleSpec]
    images: list[tuple[str, Path]]
    monkeypatch: pytest.MonkeyPatch

    def import_bindings(self, *, desktop: bool = False) -> None:
        for name, module in self.modules.items():
            if name.startswith("PySide6.QtWebEngine") and not desktop:
                continue
            if name == "PySide6.QtNetwork":
                continue
            self.monkeypatch.setitem(sys.modules, name, cast(ModuleType, module))


@pytest.fixture
def runtime_fixture(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, request: pytest.FixtureRequest
) -> RuntimeFixture:
    if request.config.pluginmanager.hasplugin("pytest-qt"):
        pytest.skip("Pre-import binding tests require pytest-qt disabled")
    if any(
        name.split(".", maxsplit=1)[0] in {"PySide6", "shiboken6"}
        for name in tuple(sys.modules)
    ):
        pytest.skip("Pre-import binding tests require a Qt-free process")
    root = tmp_path / "Contents"
    python = root / "python"
    libraries = python / "PySide6/Qt/lib"
    frameworks = tuple(
        (name, file_record(libraries / f"{name}.framework/Versions/A/{name}"))
        for name in FRAMEWORKS
    )
    binding_names = tuple(f"PySide6.{name}" for name in FRAMEWORKS if name != "QtDBus")
    bindings = tuple(
        (name, file_record(python / (name.replace(".", "/") + ".abi3.so")))
        for name in (*binding_names, "shiboken6.Shiboken")
    )
    plugins = tuple(
        (name, file_record(python / f"PySide6/Qt/plugins/platforms/libq{name}.dylib"))
        for name in ("cocoa", "offscreen")
    )
    manifest = RuntimeManifest(
        root=root,
        layout="source",
        python_root=python,
        inventory=file_record(root / "inventory.json"),
        patches=(),
        frameworks=frameworks,
        bindings=bindings,
        plugins=plugins,
    )
    modules: dict[str, SimpleNamespace] = {}
    specs: dict[str, importlib.machinery.ModuleSpec] = {}
    for name in ("PySide6", "shiboken6"):
        location = file_record(python / name / "__init__.py").path
        module = SimpleNamespace(
            __file__=str(location),
            __version__="6.11.2",
            __path__=[str(location.parent)],
        )
        modules[name] = module
        spec = importlib.machinery.ModuleSpec(
            name, None, origin=str(location), is_package=True
        )
        spec.submodule_search_locations = [str(location.parent)]
        specs[name] = spec
    for name, record in bindings:
        modules[name] = SimpleNamespace(__file__=str(record.path))
    modules["PySide6.QtCore"].qVersion = lambda: "6.11.2"
    modules["PySide6.QtCore"].QLibraryInfo = SimpleNamespace(
        path=lambda kind: str(libraries if kind == 1 else libraries.parent / "plugins"),
        LibraryPath=SimpleNamespace(LibrariesPath=1, PluginsPath=2),
    )
    modules["PySide6.QtGui"].QGuiApplication = SimpleNamespace(
        instance=lambda: object(), platformName=lambda: "cocoa"
    )
    distributions = {
        name: SimpleNamespace(
            version="6.11.2", locate_file=lambda package: python / package
        )
        for name in ("PySide6", "PySide6-Addons", "PySide6-Essentials", "shiboken6")
    }
    images = [
        (name, record.path) for name, record in frameworks if "WebEngine" not in name
    ]
    fixture = RuntimeFixture(
        manifest, modules, distributions, specs, images, monkeypatch
    )
    monkeypatch.setattr(sys, "platform", "darwin")
    monkeypatch.setattr(sys, "frozen", False, raising=False)
    monkeypatch.setattr(sys, "path", sys.path[:])
    monkeypatch.setattr(platform, "machine", lambda: "arm64")
    for name in qt_runtime_bootstrap._LOADER_OVERRIDES:
        monkeypatch.delenv(name, raising=False)
    monkeypatch.delenv("QT_QPA_PLATFORM", raising=False)
    monkeypatch.setattr(
        qt_runtime_bootstrap, "load_runtime_manifest", lambda path: fixture.manifest
    )
    monkeypatch.setattr(importlib.util, "find_spec", specs.get)
    monkeypatch.setattr(metadata, "distribution", distributions.__getitem__)

    def loaded_images(
        path: Path, *, required: tuple[str, ...]
    ) -> tuple[tuple[str, Path], ...]:
        assert path == fixture.manifest.libraries
        missing = set(required) - {name for name, _ in images}
        if missing:
            from cryoopt.gui.qt_runtime_manifest import QtRuntimeError

            raise QtRuntimeError(
                f"Required frameworks are not loaded: {sorted(missing)}"
            )
        return tuple(images)

    monkeypatch.setattr(qt_runtime_providers, "verify_loaded_qt_images", loaded_images)
    monkeypatch.setattr(
        qt_runtime_providers, "verify_loaded_qt_plugin", lambda path: path
    )
    monkeypatch.setattr(
        qt_runtime_providers, "_cocoa_class_image", lambda: dict(plugins)["cocoa"].path
    )
    return fixture
