"""Keep QtQml runtime dependencies without collecting its unused QML plugin tree."""

from collections.abc import Callable
from importlib import import_module
from typing import cast

type _Dependencies = tuple[list[str], list[tuple[str, str]], list[tuple[str, str]]]

# PyInstaller is an optional build dependency, not a core development dependency.
_collect = cast(
    Callable[[str], _Dependencies],
    import_module("PyInstaller.utils.hooks.qt").add_qt6_dependencies,
)
# CryoOpt uses Widgets/WebEngine, not authored QML or its optional plugin tree.
hiddenimports, binaries, datas = _collect(__file__)
