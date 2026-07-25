"""Bounded startup inspection of loaded Qt frameworks, without loading Qt."""

import ctypes
import os
import re
import sys
from pathlib import Path

from cryoopt.gui.cocoa_manifest import QT_LIBRARIES, CocoaOverrideError

_FRAMEWORK = re.compile(r"Qt[A-Za-z0-9]+")
_IMAGE_LIMIT = 16_384
_SNAPSHOT_ATTEMPTS = 3


def _dyld_image_names() -> tuple[str, ...]:
    if sys.platform != "darwin":
        raise CocoaOverrideError("Loaded Qt image inspection requires macOS")
    try:
        runtime = ctypes.CDLL(None)
        count_images = runtime._dyld_image_count
        count_images.argtypes = []
        count_images.restype = ctypes.c_uint32
        image_name = runtime._dyld_get_image_name
        image_name.argtypes = [ctypes.c_uint32]
        image_name.restype = ctypes.c_char_p
        previous: tuple[bytes, ...] | None = None
        for _ in range(_SNAPSHOT_ATTEMPTS):
            count = count_images()
            if type(count) is not int or not 1 <= count <= _IMAGE_LIMIT:
                raise CocoaOverrideError("Loaded-image count is outside bounds")
            names: list[bytes] = []
            for index in range(count):
                name = image_name(index)
                if not isinstance(name, bytes) or not name:
                    break
                names.append(name)
            if len(names) != count or count_images() != count:
                previous = None
                continue
            snapshot = tuple(names)
            if snapshot == previous:
                return tuple(os.fsdecode(name) for name in snapshot)
            previous = snapshot
    except (OSError, AttributeError, RuntimeError) as error:
        raise CocoaOverrideError("Cannot inspect loaded macOS images") from error
    # Matching snapshots detect ordinary loader movement, not all concurrent races.
    raise CocoaOverrideError("Loaded-image snapshot did not stabilize")


def _framework_name(path: Path) -> str | None:
    for part in reversed(path.parts):
        name = part.removesuffix(".framework")
        if part.endswith(".framework") and _FRAMEWORK.fullmatch(name):
            if path.name != name or not path.is_absolute():
                raise CocoaOverrideError(f"Invalid loaded Qt framework path: {path}")
            return name
    return None


def verify_loaded_qt_images(
    library_directory: Path,
    *,
    required: tuple[str, ...] = QT_LIBRARIES,
) -> tuple[tuple[str, Path], ...]:
    """Check this process's startup paths, not loaded bytes or child processes."""
    if len(set(required)) != len(required) or any(
        _FRAMEWORK.fullmatch(name) is None for name in required
    ):
        raise CocoaOverrideError("Invalid required Qt framework names")
    images = _dyld_image_names()
    try:
        libraries = library_directory.resolve(strict=True)
        if not libraries.is_dir():
            raise CocoaOverrideError("Qt library provider is not a directory")
        loaded: dict[str, Path] = {}
        for image in images:
            path = Path(image)
            name = _framework_name(path)
            if name is None:
                continue
            if name in loaded:
                raise CocoaOverrideError(f"Duplicate loaded Qt framework: {name}")
            expected = (
                libraries / f"{name}.framework" / "Versions" / "A" / name
            ).resolve(strict=True)
            actual = path.resolve(strict=True)
            if (
                not expected.is_relative_to(libraries)
                or actual != expected
                or not expected.is_file()
            ):
                raise CocoaOverrideError(
                    f"Loaded {name} is outside the verified Qt provider: {path}"
                )
            loaded[name] = actual
    except (OSError, RuntimeError) as error:
        raise CocoaOverrideError("Cannot resolve loaded Qt provider files") from error
    missing = sorted(set(required) - loaded.keys())
    if missing:
        raise CocoaOverrideError(f"Required Qt frameworks are not loaded: {missing}")
    return tuple(sorted(loaded.items()))


def verify_loaded_qt_plugin(plugin_path: Path) -> Path:
    """Require one loaded Cocoa/offscreen image at the selected plugin path."""
    images = [
        Path(name)
        for name in _dyld_image_names()
        if Path(name).name in {"libqcocoa.dylib", "libqoffscreen.dylib"}
    ]
    if len(images) != 1:
        raise CocoaOverrideError("Expected exactly one loaded Cocoa/offscreen plugin")
    try:
        expected = plugin_path.resolve(strict=True)
        actual = images[0].resolve(strict=True)
        if not images[0].is_absolute() or actual != expected:
            raise CocoaOverrideError(
                "Loaded Qt platform plugin differs from the runtime"
            )
        return actual
    except (OSError, RuntimeError) as error:
        raise CocoaOverrideError(
            "Cannot resolve the loaded Qt platform plugin"
        ) from error
