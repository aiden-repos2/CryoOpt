"""Explicit, build-matched Cocoa selection at the optional desktop boundary."""

import ctypes
import os
import platform
import sys
from dataclasses import dataclass
from importlib import metadata
from pathlib import Path

from cryoopt.gui.cocoa_manifest import (
    QT_VERSION,
    CocoaManifest,
    CocoaOverrideError,
    file_sha256,
    load_cocoa_manifest,
    verify_provider_hashes,
)


@dataclass(frozen=True)
class CocoaSelection:
    manifest: CocoaManifest
    original_library_paths: tuple[str, ...]


def _check_target() -> None:
    if sys.platform != "darwin" or platform.machine() != "arm64":
        raise CocoaOverrideError("Cocoa overlay requires native macOS ARM64")
    if getattr(sys, "frozen", False):
        raise CocoaOverrideError(
            "Source/pip Cocoa overlay is not a frozen-bundle option"
        )
    if os.environ.get("QT_QPA_PLATFORM", "") not in ("", "cocoa"):
        raise CocoaOverrideError("Cocoa overlay requires the Cocoa platform")


def _check_active_providers(manifest: CocoaManifest) -> None:
    import PySide6
    from PySide6 import QtCore, QtGui, QtWidgets

    package_root = Path(PySide6.__file__).resolve().parent
    if PySide6.__version__ != QT_VERSION:
        raise CocoaOverrideError(f"Active PySide6 must be exactly {QT_VERSION}")
    if QtCore.qVersion() != QT_VERSION:
        raise CocoaOverrideError(f"Active Qt must be exactly {QT_VERSION}")
    binding_root = _active_binding_root()
    try:
        for name in ("PySide6", "PySide6-Addons", "PySide6-Essentials", "shiboken6"):
            distribution = metadata.distribution(name)
            if distribution.version != QT_VERSION:
                raise CocoaOverrideError(
                    f"Installed {name} must be exactly {QT_VERSION}"
                )
            package = "shiboken6" if name == "shiboken6" else "PySide6"
            active = binding_root if package == "shiboken6" else package_root
            if Path(str(distribution.locate_file(package))).resolve() != active:
                raise CocoaOverrideError(
                    f"Active {name} does not match its distribution"
                )
    except metadata.PackageNotFoundError as error:
        raise CocoaOverrideError(
            "Cocoa overlay requires the exact installed PySide providers"
        ) from error
    for module in (QtCore, QtGui, QtWidgets):
        if (
            module.__file__ is None
            or Path(module.__file__).resolve().parent != package_root
        ):
            raise CocoaOverrideError(
                "Active Qt module is outside the verified PySide package"
            )
    libraries = package_root / "Qt" / "lib"
    if (
        Path(
            QtCore.QLibraryInfo.path(QtCore.QLibraryInfo.LibraryPath.LibrariesPath)
        ).resolve()
        != libraries.resolve()
    ):
        raise CocoaOverrideError(
            "Active Qt library directory differs from the PySide provider"
        )
    verify_provider_hashes(manifest, libraries)


def _active_binding_root() -> Path:
    # PySide loads its binding runtime; inspect that instance without importing another.
    binding = sys.modules.get("shiboken6")
    location = getattr(binding, "__file__", None)
    if getattr(binding, "__version__", None) != QT_VERSION or not isinstance(
        location, str
    ):
        raise CocoaOverrideError(f"Active shiboken6 must be exactly {QT_VERSION}")
    return Path(location).resolve().parent


def prepare_cocoa_plugin(path: Path) -> CocoaSelection:
    _check_target()
    from PySide6.QtCore import QCoreApplication

    if QCoreApplication.instance() is not None:
        raise CocoaOverrideError(
            "Select the Cocoa overlay before creating any Qt application"
        )
    manifest = load_cocoa_manifest(path)
    try:
        _check_active_providers(manifest)
    except (ImportError, OSError, RuntimeError) as error:
        raise CocoaOverrideError("Cannot inspect the active Qt providers") from error
    selection = CocoaSelection(manifest, tuple(QCoreApplication.libraryPaths()))
    plugin_root = manifest.plugin_root.as_posix()
    QCoreApplication.addLibraryPath(plugin_root)
    if QCoreApplication.libraryPaths()[:1] != [plugin_root]:
        restore_cocoa_paths(selection)
        raise CocoaOverrideError("Qt did not prepend the requested Cocoa plugin root")
    return selection


def _cocoa_class_image() -> Path:
    try:
        runtime = ctypes.CDLL("/usr/lib/libobjc.A.dylib")
        runtime.objc_getClass.argtypes = [ctypes.c_char_p]
        runtime.objc_getClass.restype = ctypes.c_void_p
        runtime.class_getImageName.argtypes = [ctypes.c_void_p]
        runtime.class_getImageName.restype = ctypes.c_char_p
        element = runtime.objc_getClass(b"QMacAccessibilityElement")
        image = runtime.class_getImageName(element) if element else None
        if not isinstance(image, bytes):
            raise CocoaOverrideError(
                "Loaded Cocoa accessibility class image is unavailable"
            )
        return Path(os.fsdecode(image)).resolve(strict=True)
    except (OSError, AttributeError, RuntimeError) as error:
        raise CocoaOverrideError(
            "Cannot identify the loaded Cocoa accessibility class image"
        ) from error


def verify_cocoa_plugin(selection: CocoaSelection) -> None:
    from PySide6.QtGui import QGuiApplication

    if QGuiApplication.instance() is None or QGuiApplication.platformName() != "cocoa":
        raise CocoaOverrideError("Requested Cocoa application was not initialized")
    if _cocoa_class_image() != selection.manifest.plugin_path:
        raise CocoaOverrideError(
            "Qt loaded a different Cocoa plugin; refusing fallback"
        )
    if file_sha256(selection.manifest.plugin_path) != selection.manifest.plugin_sha256:
        raise CocoaOverrideError(
            "Cocoa plugin changed after compatibility verification"
        )


def restore_cocoa_paths(selection: CocoaSelection) -> None:
    from PySide6.QtCore import QCoreApplication

    QCoreApplication.setLibraryPaths(list(selection.original_library_paths))
