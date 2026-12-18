"""Mock dyld function calls without invoking native library enumeration."""

import builtins
import ctypes
import importlib.util
import os
import sys
from collections.abc import Callable
from types import SimpleNamespace
from typing import Any

import pytest

from cryoopt.gui import qt_runtime_images
from cryoopt.gui.cocoa_manifest import CocoaOverrideError


class Function:
    def __init__(self, callback: Callable[..., object]) -> None:
        self.argtypes: list[object] = []
        self.restype: object = None
        self.callback = callback
        self.calls: list[tuple[object, ...]] = []

    def __call__(self, *arguments: object) -> object:
        self.calls.append(arguments)
        return self.callback(*arguments)


@pytest.fixture
def runtime(monkeypatch: pytest.MonkeyPatch) -> SimpleNamespace:
    images = (b"/process/python", b"/provider/QtCore.framework/Versions/A/QtCore")
    library = SimpleNamespace(
        _dyld_image_count=Function(lambda: len(images)),
        _dyld_get_image_name=Function(lambda index: images[index]),
    )

    def current_process(path: object) -> SimpleNamespace:
        assert path is None
        return library

    monkeypatch.setattr(sys, "platform", "darwin")
    monkeypatch.setattr(ctypes, "CDLL", current_process)
    return library


def test_public_function_signatures_and_two_equal_snapshots(
    runtime: SimpleNamespace,
) -> None:
    assert qt_runtime_images._dyld_image_names() == (
        "/process/python",
        "/provider/QtCore.framework/Versions/A/QtCore",
    )
    count = runtime._dyld_image_count
    name = runtime._dyld_get_image_name
    assert count.argtypes == []
    assert count.restype is ctypes.c_uint32
    assert count.calls == [(), (), (), ()]
    assert name.argtypes == [ctypes.c_uint32]
    assert name.restype is ctypes.c_char_p
    assert name.calls == [(0,), (1,), (0,), (1,)]


def test_paths_use_filesystem_decoding(runtime: SimpleNamespace) -> None:
    path = os.fsencode("/provider/\udcff")
    runtime._dyld_get_image_name.callback = lambda index: path
    assert qt_runtime_images._dyld_image_names() == (os.fsdecode(path),) * 2


@pytest.mark.parametrize("count", (0, 16_385, -1, "invalid"))
def test_invalid_counts_fail_before_iteration(
    runtime: SimpleNamespace, count: object
) -> None:
    runtime._dyld_image_count.callback = lambda: count
    with pytest.raises(CocoaOverrideError, match="count is outside bounds"):
        qt_runtime_images._dyld_image_names()
    assert runtime._dyld_get_image_name.calls == []


@pytest.mark.parametrize("name", (None, b"", "not bytes"))
def test_unavailable_image_names_exhaust_only_three_attempts(
    runtime: SimpleNamespace, name: object
) -> None:
    runtime._dyld_get_image_name.callback = lambda index: name
    with pytest.raises(CocoaOverrideError, match="did not stabilize"):
        qt_runtime_images._dyld_image_names()
    assert len(runtime._dyld_image_count.calls) == 3
    assert len(runtime._dyld_get_image_name.calls) == 3


def test_changed_counts_never_accept_a_partial_snapshot(
    runtime: SimpleNamespace,
) -> None:
    counts = iter((2, 3, 2, 3, 2, 3))
    runtime._dyld_image_count.callback = lambda: next(counts)
    with pytest.raises(CocoaOverrideError, match="did not stabilize"):
        qt_runtime_images._dyld_image_names()
    assert len(runtime._dyld_get_image_name.calls) == 6


def test_same_count_with_changed_names_is_not_stable(runtime: SimpleNamespace) -> None:
    names = iter(b"/image/" + str(number).encode() for number in range(6))
    runtime._dyld_get_image_name.callback = lambda index: next(names)
    with pytest.raises(CocoaOverrideError, match="did not stabilize"):
        qt_runtime_images._dyld_image_names()
    assert len(runtime._dyld_image_count.calls) == 6


def test_one_transient_failure_can_recover_with_two_equal_snapshots(
    runtime: SimpleNamespace,
) -> None:
    names = iter((None, b"/A", b"/B", b"/A", b"/B"))
    runtime._dyld_get_image_name.callback = lambda index: next(names)
    assert qt_runtime_images._dyld_image_names() == ("/A", "/B")


@pytest.mark.parametrize("failure", ("library", "symbol", "call"))
def test_runtime_failures_have_a_selection_diagnostic(
    runtime: SimpleNamespace, monkeypatch: pytest.MonkeyPatch, failure: str
) -> None:
    def unavailable(*arguments: object) -> object:
        raise OSError("synthetic unavailable runtime")

    if failure == "library":
        monkeypatch.setattr(ctypes, "CDLL", unavailable)
    elif failure == "symbol":
        del runtime._dyld_get_image_name
    else:
        runtime._dyld_image_count.callback = unavailable
    with pytest.raises(CocoaOverrideError, match="Cannot inspect"):
        qt_runtime_images._dyld_image_names()


def test_other_platform_fails_before_opening_any_library(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(sys, "platform", "linux")

    def forbidden(*arguments: object) -> object:
        pytest.fail("No native library may be opened")

    monkeypatch.setattr(ctypes, "CDLL", forbidden)
    with pytest.raises(CocoaOverrideError, match="requires macOS"):
        qt_runtime_images._dyld_image_names()


def test_plain_import_is_qt_free_and_does_not_open_a_library(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    original_import = builtins.__import__

    def checked_import(name: str, *args: Any, **kwargs: Any) -> Any:
        assert name.split(".")[0] not in {"PySide6", "shiboken6"}
        return original_import(name, *args, **kwargs)

    def forbidden(*arguments: object) -> object:
        pytest.fail("Module import must not open a native library")

    monkeypatch.setattr(builtins, "__import__", checked_import)
    monkeypatch.setattr(ctypes, "CDLL", forbidden)
    spec = importlib.util.spec_from_file_location(
        "qt_runtime_images_import_check", qt_runtime_images.__file__
    )
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    assert callable(module.verify_loaded_qt_images)
