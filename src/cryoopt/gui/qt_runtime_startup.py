"""Reuse a mandatory frozen-runtime selection made before the stock Qt hook."""

import hashlib
import sys
from dataclasses import dataclass
from pathlib import Path

from cryoopt.gui.qt_runtime_bootstrap import (
    RuntimeSelection,
    _check_layout,
    prepare_runtime,
)
from cryoopt.gui.qt_runtime_manifest import MANIFEST_LIMIT, QtRuntimeError
from cryoopt.gui.qt_runtime_records import FROZEN_MANIFEST_RELATIVE


@dataclass(frozen=True)
class _PreparedRuntime:
    selection: RuntimeSelection
    path: Path
    sha256: str


_prepared: _PreparedRuntime | None = None
_frozen_required = False


def _bundled_manifest() -> Path:
    if not getattr(sys, "frozen", False):
        raise QtRuntimeError("The matched runtime hook requires a frozen application")
    executable = Path(sys.executable).resolve()
    if executable.parent.name != "MacOS" or executable.parent.parent.name != "Contents":
        raise QtRuntimeError(
            "The matched runtime hook requires a macOS application bundle"
        )
    return executable.parent.parent / FROZEN_MANIFEST_RELATIVE


def _manifest_hash(path: Path) -> str:
    try:
        if path.resolve(strict=True) != path or not path.is_file():
            raise QtRuntimeError("The bundled runtime record must be a canonical file")
        with path.open("rb") as stream:
            data = stream.read(MANIFEST_LIMIT + 1)
        if len(data) > MANIFEST_LIMIT:
            raise QtRuntimeError("The bundled runtime record exceeds its size limit")
        return hashlib.sha256(data).hexdigest()
    except (OSError, RuntimeError) as error:
        raise QtRuntimeError(
            "Cannot read the mandatory bundled Qt runtime record"
        ) from error


def _reuse_prepared(path: Path | None = None) -> RuntimeSelection:
    if _prepared is None:
        raise QtRuntimeError("The mandatory frozen Qt runtime was not prepared")
    if _bundled_manifest() != _prepared.path:
        raise QtRuntimeError("The prepared Qt runtime belongs to a different bundle")
    if path is not None:
        try:
            if path.resolve(strict=True) != _prepared.path:
                raise QtRuntimeError("A different frozen Qt runtime cannot be selected")
        except (OSError, RuntimeError) as error:
            raise QtRuntimeError(
                "Cannot identify the requested frozen runtime record"
            ) from error
    if _manifest_hash(_prepared.path) != _prepared.sha256:
        raise QtRuntimeError("The bundled Qt runtime record changed after preparation")
    _check_layout(_prepared.selection.manifest)
    return _prepared.selection


def prepare_frozen_runtime() -> RuntimeSelection:
    """Mandatory hook: failure propagates, including for help/version launches."""
    global _frozen_required, _prepared
    _frozen_required = True
    if _prepared is not None:
        return _reuse_prepared()
    path = _bundled_manifest()
    before = _manifest_hash(path)
    selection = prepare_runtime(path)
    if (
        selection.manifest.layout != "frozen"
        or selection.manifest.root != path.parent.parent
        or _manifest_hash(path) != before
    ):
        raise QtRuntimeError("The bundled Qt runtime record changed during preparation")
    _prepared = _PreparedRuntime(selection, path, before)
    return selection


def select_runtime(
    path: Path | None,
    *,
    cocoa_plugin_path: Path | None = None,
) -> RuntimeSelection | None:
    if cocoa_plugin_path is not None and (
        path is not None or _frozen_required or _prepared is not None
    ):
        raise QtRuntimeError(
            "Cocoa-only and full-runtime selections cannot be combined"
        )
    if _frozen_required or _prepared is not None:
        return _reuse_prepared(path)
    if path is None:
        return None
    if getattr(sys, "frozen", False):
        raise QtRuntimeError(
            "Explicit frozen selection requires the early runtime hook"
        )
    return prepare_runtime(path)
