"""Select desktop Qt plugins before PyInstaller expands their binary dependencies."""

from collections.abc import Callable
from importlib import import_module
from pathlib import PurePath
from typing import cast

type _Binary = tuple[str, str]
type _Dependencies = tuple[list[str], list[_Binary], list[_Binary]]


def runtime_dependencies(hook_file: str) -> _Dependencies:
    # Resolve optional build tooling only while PyInstaller executes a hook.
    collect = cast(
        Callable[[str], _Dependencies],
        import_module("PyInstaller.utils.hooks.qt").add_qt6_dependencies,
    )
    imports, binaries, data = collect(hook_file)
    return imports, [item for item in binaries if _keep_plugin(item)], data


def _keep_plugin(binary: _Binary) -> bool:
    source, destination = binary
    category = PurePath(destination).parts[-2:]
    if category == ("plugins", "qmltooling"):
        return False
    if category == ("plugins", "imageformats") and PurePath(source).name in {
        "libqpdf.dylib",
        "libqpdf.so",
    }:
        return False
    return not (
        category == ("plugins", "platforminputcontexts")
        and PurePath(source).name
        in {"libqtvirtualkeyboardplugin.dylib", "libqtvirtualkeyboardplugin.so"}
    )
