"""Confined framework links and exact top-level Qt native-loader aliases."""

import posixpath
import re
from pathlib import Path

from cryoopt.gui.qt_runtime_records import QtRuntimeError, relative_name

_FRAMEWORK = re.compile(r"Qt[A-Za-z0-9]{1,94}")
_LIBRARIES = {
    "libpyside6.abi3.6.11.dylib": "PySide6",
    "libpyside6qml.abi3.6.11.dylib": "PySide6",
    "libshiboken6.abi3.6.11.dylib": "shiboken6",
}


def loader_alias_target(relative: str) -> str | None:
    parts = Path(relative_name(relative)).parts
    if len(parts) != 2 or parts[0] not in {"Frameworks", "Resources"}:
        return None
    name = parts[1]
    if _FRAMEWORK.fullmatch(name):
        return f"Frameworks/PySide6/Qt/lib/{name}.framework/Versions/A/{name}"
    if name in _LIBRARIES:
        return f"Frameworks/{_LIBRARIES[name]}/{name}"
    return None


def runtime_path(name: str, metadata: tuple[str, ...]) -> bool:
    parts = Path(relative_name(name)).parts
    return loader_alias_target(name) is not None or (
        len(parts) >= 2
        and parts[0] in {"Frameworks", "Resources"}
        and parts[1] in {"PySide6", "shiboken6", *metadata}
    )


def check_loader_alias(root: Path, path: Path) -> None:
    target = loader_alias_target(path.relative_to(root).as_posix())
    if target is None:
        return
    expected = root / target
    if (
        not path.is_symlink()
        or path.resolve(strict=True) != expected
        or expected.resolve(strict=True) != expected
        or not expected.is_file()
    ):
        raise QtRuntimeError(
            f"Qt loader alias has the wrong canonical target: {path.name}"
        )


def check_collected_links(
    entries: list[dict[str, object]], metadata: tuple[str, ...], source_root: Path
) -> None:
    indexed = {str(item["destination"]): item for item in entries}
    links = {
        name: str(item["target"])
        for name, item in indexed.items()
        if item["typecode"] == "SYMLINK"
    }
    for name, item in indexed.items():
        expected = loader_alias_target(name)
        if expected is not None and item["typecode"] != "SYMLINK":
            raise QtRuntimeError("Top-level Qt loader aliases must be symbolic links")
    for name in links:
        current, visited = name, set()
        while True:
            parts = Path(current).parts
            prefix = next(
                (
                    "/".join(parts[:n])
                    for n in range(1, len(parts) + 1)
                    if "/".join(parts[:n]) in links
                ),
                None,
            )
            if prefix is None:
                break
            if prefix in visited:
                raise QtRuntimeError("Final Qt collection contains a link cycle")
            visited.add(prefix)
            suffix = current.removeprefix(prefix).lstrip("/")
            current = posixpath.normpath(
                posixpath.join(
                    posixpath.dirname(prefix),
                    links[prefix],
                    suffix,
                )
            )
            if not runtime_path(current, metadata):
                raise QtRuntimeError("Final Qt collection link leaves its runtime")
        if current not in indexed and not any(
            path.startswith(current + "/") for path in indexed
        ):
            raise QtRuntimeError("Final Qt collection contains an unresolved link")
        if expected := loader_alias_target(name):
            native = indexed.get(expected, {})
            source = source_root / expected.removeprefix("Frameworks/")
            if (
                current != expected
                or native.get("typecode") not in {"BINARY", "EXTENSION"}
                or native.get("source") != str(source)
            ):
                raise QtRuntimeError(
                    "Qt loader alias does not match its audited binary"
                )
