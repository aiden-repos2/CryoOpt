"""Preserve a verified private Qt package layout during dependency analysis."""

import importlib
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

from cryoopt.gui.qt_runtime_records import QtRuntimeError
from tools.desktop.matched_build import MatchedBuildInput, verify_build_input

_VERSION = "6.22.2"
_HELPER = "_get_paths_for_parent_directory_preservation"


@contextmanager
def preserve_runtime_layout(
    context: MatchedBuildInput,
) -> Iterator[dict[str, object]]:
    verify_build_input(context)
    root = context.manifest.python_root
    if (
        root != context.manifest.root / "python"
        or not root.is_absolute()
        or not root.is_dir()
        or root.resolve(strict=True) != root
    ):
        raise QtRuntimeError("Dependency preservation requires the copied Python root")
    packager = importlib.import_module("PyInstaller")
    if getattr(packager, "__version__", None) != _VERSION:
        raise QtRuntimeError(
            f"Matched dependency layout requires PyInstaller {_VERSION}"
        )
    dependencies = importlib.import_module("PyInstaller.depend.bindepend")
    original = getattr(dependencies, _HELPER, None)
    if not callable(original) or getattr(original, "__module__", None) == __name__:
        raise QtRuntimeError("Unsupported or already adapted dependency prefix helper")
    prefixes: list[list[str]] = []
    calls = 0
    record: dict[str, object] = {
        "selected_root": str(root),
        "version": _VERSION,
        "prefixes": prefixes,
        "calls": calls,
    }

    def preserved_paths() -> list[Path]:
        nonlocal calls
        calls += 1
        record["calls"] = calls
        paths = original()
        if not isinstance(paths, list) or any(
            not isinstance(path, Path) for path in paths
        ):
            raise QtRuntimeError("Unsupported dependency preservation prefix result")
        combined = sorted(
            dict.fromkeys([*paths, root]),
            key=lambda path: len(path.parents),
            reverse=True,
        )
        prefixes.append([str(path) for path in combined])
        return combined

    setattr(dependencies, _HELPER, preserved_paths)
    try:
        yield record
    finally:
        setattr(dependencies, _HELPER, original)
    if not calls or len(prefixes) != calls:
        raise QtRuntimeError("Dependency layout adapter was unused or did not complete")
