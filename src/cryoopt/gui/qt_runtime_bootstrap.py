"""Explicit provider selection before any optional Qt binding is imported."""

import importlib
import importlib.util
import os
import platform
import sys
from dataclasses import dataclass
from pathlib import Path

from cryoopt.gui.qt_runtime_manifest import (
    QtRuntimeError,
    RuntimeManifest,
    load_runtime_manifest,
)

_LOADER_OVERRIDES = (
    "DYLD_FRAMEWORK_PATH",
    "DYLD_LIBRARY_PATH",
    "DYLD_FALLBACK_FRAMEWORK_PATH",
    "DYLD_FALLBACK_LIBRARY_PATH",
    "DYLD_VERSIONED_FRAMEWORK_PATH",
    "DYLD_VERSIONED_LIBRARY_PATH",
    "DYLD_INSERT_LIBRARIES",
    "DYLD_ROOT_PATH",
    "DYLD_IMAGE_SUFFIX",
    "QT_PLUGIN_PATH",
    "QT_QPA_PLATFORM_PLUGIN_PATH",
)


@dataclass(frozen=True)
class RuntimeSelection:
    manifest: RuntimeManifest
    platform: str


def _reject_imported_bindings() -> None:
    if any(
        name.split(".", maxsplit=1)[0] in {"PySide6", "shiboken6"}
        for name in tuple(sys.modules)
    ):
        raise QtRuntimeError("Select the full Qt runtime before importing bindings")


def _frozen_plugin_path(manifest: RuntimeManifest | None) -> bool:
    if (
        manifest is None
        or manifest.layout != "frozen"
        or not getattr(sys, "frozen", False)
    ):
        return False
    extraction = getattr(sys, "_MEIPASS", None)
    if not isinstance(extraction, str):
        return False
    expected = manifest.python_root / "PySide6/Qt/plugins"
    selected = os.environ.get("QT_PLUGIN_PATH")
    return (
        selected == str(expected)
        and selected == str(Path(extraction) / "PySide6/Qt/plugins")
        and expected.resolve() == expected
        and expected.is_dir()
    )


def _selected_platform(*, manifest: RuntimeManifest | None = None) -> str:
    overrides = [
        name
        for name in _LOADER_OVERRIDES
        if os.environ.get(name)
        and not (name == "QT_PLUGIN_PATH" and _frozen_plugin_path(manifest))
    ]
    if overrides:
        raise QtRuntimeError(f"Remove Qt runtime loader overrides: {overrides}")
    selected = os.environ.get("QT_QPA_PLATFORM") or "cocoa"
    if selected not in {"cocoa", "offscreen"}:
        raise QtRuntimeError("Matched Qt runtime requires Cocoa or offscreen")
    return selected


def _check_layout(manifest: RuntimeManifest) -> None:
    frozen = bool(getattr(sys, "frozen", False))
    if manifest.layout != ("frozen" if frozen else "source"):
        raise QtRuntimeError("Qt runtime layout does not match this process")
    if frozen:
        bundle_root = Path(sys.executable).resolve().parent.parent
        extraction = getattr(sys, "_MEIPASS", None)
        if (
            not isinstance(extraction, str)
            or Path(extraction).resolve() != manifest.python_root
            or bundle_root != manifest.root
        ):
            raise QtRuntimeError(
                "Frozen Qt runtime must match this application's bundle"
            )


def _check_package_specs(manifest: RuntimeManifest) -> None:
    for package in ("PySide6", "shiboken6"):
        expected = manifest.python_root / package
        spec = importlib.util.find_spec(package)
        if (
            spec is None
            or not isinstance(spec.origin, str)
            or Path(spec.origin).resolve() != expected / "__init__.py"
            or spec.submodule_search_locations is None
            or tuple(Path(path).resolve() for path in spec.submodule_search_locations)
            != (expected,)
        ):
            raise QtRuntimeError(
                f"Import resolution does not select the recorded {package}"
            )


def prepare_runtime(path: Path) -> RuntimeSelection:
    """Select only the requested package root; restore sys.path on a failed check."""
    if sys.platform != "darwin" or platform.machine() != "arm64":
        raise QtRuntimeError("Matched Qt runtime requires native macOS ARM64")
    _reject_imported_bindings()
    selected = _selected_platform()
    manifest = load_runtime_manifest(path)
    _check_layout(manifest)
    original = sys.path[:]
    try:
        if manifest.layout == "source":
            sys.path.insert(0, str(manifest.python_root))
            importlib.invalidate_caches()
        _check_package_specs(manifest)
        _reject_imported_bindings()
    except (ImportError, OSError, RuntimeError, ValueError) as error:
        sys.path[:] = original
        if isinstance(error, QtRuntimeError):
            raise
        raise QtRuntimeError("Cannot resolve the selected Qt packages") from error
    return RuntimeSelection(manifest, selected)


def verify_runtime(
    selection: RuntimeSelection,
    *,
    after_application: bool = False,
    desktop: bool = False,
) -> None:
    from cryoopt.gui.qt_runtime_providers import verify_runtime_providers

    _check_layout(selection.manifest)
    if _selected_platform(manifest=selection.manifest) != selection.platform:
        raise QtRuntimeError("Qt platform selection changed after runtime preparation")
    verify_runtime_providers(
        selection.manifest,
        platform_name=selection.platform,
        after_application=after_application,
        desktop=desktop,
    )
