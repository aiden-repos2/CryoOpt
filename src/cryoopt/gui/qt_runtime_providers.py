"""Inspect already imported bindings and their loaded native providers."""

import sys
from importlib import metadata
from pathlib import Path
from types import ModuleType

from cryoopt.gui.cocoa_manifest import QT_VERSION, CocoaOverrideError
from cryoopt.gui.cocoa_runtime import _cocoa_class_image
from cryoopt.gui.qt_runtime_images import (
    verify_loaded_qt_images,
    verify_loaded_qt_plugin,
)
from cryoopt.gui.qt_runtime_manifest import (
    QtRuntimeError,
    RuntimeFile,
    RuntimeManifest,
    runtime_file_sha256,
)

_BASE = ("QtCore", "QtGui", "QtWidgets", "QtDBus")
_DESKTOP = ("QtWebEngineCore", "QtWebEngineWidgets")
_DISTRIBUTIONS = ("PySide6", "PySide6-Addons", "PySide6-Essentials", "shiboken6")


def _module(name: str) -> ModuleType:
    module = sys.modules.get(name)
    if module is None:
        raise QtRuntimeError(f"Required Qt binding is not imported: {name}")
    return module


def _package_location(name: str, manifest: RuntimeManifest) -> Path:
    package = _module(name)
    location = getattr(package, "__file__", None)
    expected = manifest.python_root / name
    if (
        getattr(package, "__version__", None) != QT_VERSION
        or not isinstance(location, str)
        or Path(location).resolve() != expected / "__init__.py"
        or tuple(Path(path).resolve() for path in getattr(package, "__path__", ()))
        != (expected,)
    ):
        raise QtRuntimeError(f"Active {name} package differs from the selected runtime")
    return expected


def _check_packages(manifest: RuntimeManifest) -> None:
    roots = {
        name: _package_location(name, manifest) for name in ("PySide6", "shiboken6")
    }
    for name in _DISTRIBUTIONS:
        package = "shiboken6" if name == "shiboken6" else "PySide6"
        try:
            distribution = metadata.distribution(name)
        except metadata.PackageNotFoundError as error:
            raise QtRuntimeError(
                f"Selected runtime metadata is missing: {name}"
            ) from error
        if (
            distribution.version != QT_VERSION
            or Path(str(distribution.locate_file(package))).resolve() != roots[package]
        ):
            raise QtRuntimeError(
                f"Active {name} metadata differs from the selected runtime"
            )


def _check_file(name: str, path: Path, record: RuntimeFile) -> None:
    if path.resolve(strict=True) != record.path:
        raise QtRuntimeError(f"Active {name} path differs from the runtime record")
    if runtime_file_sha256(record.path) != record.sha256:
        raise QtRuntimeError(f"Active {name} SHA-256 differs from the runtime record")


def _check_bindings(manifest: RuntimeManifest, desktop: bool) -> None:
    expected = dict(manifest.bindings)
    required = {
        "PySide6.QtCore",
        "PySide6.QtGui",
        "PySide6.QtWidgets",
        "shiboken6.Shiboken",
    }
    if desktop:
        required.update(f"PySide6.{name}" for name in _DESKTOP)
    imported = {
        name
        for name in tuple(sys.modules)
        if (name.startswith("PySide6.Qt") and name.count(".") == 1)
        or name == "shiboken6.Shiboken"
    }
    for name in sorted(required | imported):
        module = _module(name)
        location = getattr(module, "__file__", None)
        if name not in expected or not isinstance(location, str):
            raise QtRuntimeError(f"Imported Qt extension is not recorded: {name}")
        _check_file(name, Path(location), expected[name])


def _check_libraries(manifest: RuntimeManifest, desktop: bool) -> None:
    core = _module("PySide6.QtCore")
    if core.qVersion() != QT_VERSION:
        raise QtRuntimeError(f"Active Qt must be exactly {QT_VERSION}")
    info = core.QLibraryInfo
    for kind, expected in (
        (info.LibraryPath.LibrariesPath, manifest.libraries),
        (info.LibraryPath.PluginsPath, manifest.libraries.parent / "plugins"),
    ):
        if Path(info.path(kind)).resolve() != expected:
            raise QtRuntimeError(
                "Active Qt library/plugin directory differs from the runtime"
            )
    required = _BASE + (_DESKTOP if desktop else ())
    expected_images = dict(manifest.frameworks)
    for name, path in verify_loaded_qt_images(manifest.libraries, required=required):
        if name not in expected_images:
            raise QtRuntimeError(f"Loaded Qt framework is not recorded: {name}")
        _check_file(name, path, expected_images[name])


def _check_platform(manifest: RuntimeManifest, platform_name: str) -> None:
    application = _module("PySide6.QtGui").QGuiApplication
    if application.instance() is None or application.platformName() != platform_name:
        raise QtRuntimeError(
            "The requested Qt platform application was not initialized"
        )
    record = dict(manifest.plugins)[platform_name]
    path = verify_loaded_qt_plugin(record.path)
    _check_file(f"{platform_name} plugin", path, record)
    if platform_name == "cocoa" and _cocoa_class_image() != record.path:
        raise QtRuntimeError(
            "Loaded Cocoa accessibility class differs from the runtime"
        )


def verify_runtime_providers(
    manifest: RuntimeManifest,
    *,
    platform_name: str,
    after_application: bool,
    desktop: bool,
) -> None:
    try:
        _check_packages(manifest)
        _check_bindings(manifest, desktop)
        _check_libraries(manifest, desktop)
        if after_application:
            _check_platform(manifest, platform_name)
    except QtRuntimeError:
        raise
    except CocoaOverrideError as error:
        raise QtRuntimeError(str(error)) from error
    except (AttributeError, ImportError, OSError, RuntimeError) as error:
        raise QtRuntimeError("Cannot inspect the active full Qt runtime") from error
