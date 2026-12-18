"""Explicit selection is checked before mutation and verified without offset guesses."""

import ctypes
import os
import sys
from importlib import metadata
from pathlib import Path
from types import SimpleNamespace

import pytest
from tests.unit._cocoa_fixture import CocoaFixture
from tests.unit._cocoa_fixture import cocoa_fixture as cocoa_fixture
from tests.unit._cocoa_runtime_fixture import FakeQt
from tests.unit._cocoa_runtime_fixture import fake_qt as fake_qt

from cryoopt.gui import cocoa_runtime
from cryoopt.gui.cocoa_manifest import CocoaOverrideError


def test_selection_checks_providers_then_prepends_and_restores(
    cocoa_fixture: CocoaFixture, fake_qt: FakeQt, monkeypatch: pytest.MonkeyPatch
) -> None:
    selection = cocoa_runtime.prepare_cocoa_plugin(cocoa_fixture.path)
    assert fake_qt.paths == [
        selection.manifest.plugin_root.as_posix(),
        "/original/plugins",
    ]
    monkeypatch.setattr(
        cocoa_runtime, "_cocoa_class_image", lambda: cocoa_fixture.plugin.resolve()
    )
    cocoa_runtime.verify_cocoa_plugin(selection)
    cocoa_runtime.restore_cocoa_paths(selection)
    assert fake_qt.paths == ["/original/plugins"]


@pytest.mark.parametrize("target", ("linux", "x86_64", "frozen", "offscreen"))
def test_unsupported_target_does_not_mutate_paths(
    cocoa_fixture: CocoaFixture,
    fake_qt: FakeQt,
    monkeypatch: pytest.MonkeyPatch,
    target: str,
) -> None:
    if target == "linux":
        monkeypatch.setattr(sys, "platform", target)
    elif target == "x86_64":
        monkeypatch.setattr(
            "cryoopt.gui.cocoa_runtime.platform.machine", lambda: target
        )
    elif target == "frozen":
        monkeypatch.setattr(sys, "frozen", True, raising=False)
    else:
        monkeypatch.setenv("QT_QPA_PLATFORM", target)
    with pytest.raises(CocoaOverrideError):
        cocoa_runtime.prepare_cocoa_plugin(cocoa_fixture.path)
    assert fake_qt.paths == ["/original/plugins"]


@pytest.mark.parametrize(
    "name", ("PySide6", "PySide6-Addons", "PySide6-Essentials", "shiboken6")
)
def test_every_installed_provider_version_is_exact(
    cocoa_fixture: CocoaFixture, fake_qt: FakeQt, name: str
) -> None:
    fake_qt.versions[name] = "6.11.3"
    with pytest.raises(CocoaOverrideError, match=f"Installed {name}"):
        cocoa_runtime.prepare_cocoa_plugin(cocoa_fixture.path)
    assert fake_qt.paths == ["/original/plugins"]


@pytest.mark.parametrize(
    "mismatch",
    (
        "pyside",
        "shiboken",
        "shadowed-binding",
        "missing-binding",
        "qt",
        "module",
        "library",
        "distribution",
    ),
)
def test_active_imports_must_match_installed_provider(
    cocoa_fixture: CocoaFixture,
    fake_qt: FakeQt,
    monkeypatch: pytest.MonkeyPatch,
    mismatch: str,
) -> None:
    if mismatch == "pyside":
        fake_qt.package.__version__ = "6.11.1"
    elif mismatch == "shiboken":
        fake_qt.shiboken.__version__ = "6.11.1"
    elif mismatch == "shadowed-binding":
        fake_qt.shiboken.__file__ = "/unrelated/shiboken6/__init__.py"
    elif mismatch == "missing-binding":
        monkeypatch.delitem(sys.modules, "shiboken6")
    elif mismatch == "qt":
        fake_qt.core.qVersion = lambda: "6.11.1"
    elif mismatch == "module":
        fake_qt.widgets.__file__ = "/unrelated/QtWidgets.abi3.so"
    elif mismatch == "library":
        fake_qt.core.QLibraryInfo.path = lambda unused: "/unrelated/Qt/lib"
    else:
        monkeypatch.setattr(
            metadata,
            "distribution",
            lambda unused: SimpleNamespace(
                version="6.11.2",
                locate_file=lambda path: Path("/unrelated") / path,
            ),
        )
    with pytest.raises(CocoaOverrideError):
        cocoa_runtime.prepare_cocoa_plugin(cocoa_fixture.path)
    assert fake_qt.paths == ["/original/plugins"]


def test_missing_distribution_has_a_selection_diagnostic(
    cocoa_fixture: CocoaFixture, fake_qt: FakeQt, monkeypatch: pytest.MonkeyPatch
) -> None:
    def missing(name: str) -> None:
        raise metadata.PackageNotFoundError(name)

    monkeypatch.setattr(metadata, "distribution", missing)
    with pytest.raises(CocoaOverrideError, match="exact installed"):
        cocoa_runtime.prepare_cocoa_plugin(cocoa_fixture.path)
    assert fake_qt.paths == ["/original/plugins"]


def test_existing_application_or_failed_prepend_is_rejected(
    cocoa_fixture: CocoaFixture, fake_qt: FakeQt
) -> None:
    fake_qt.core.QCoreApplication.instance = lambda: object()
    with pytest.raises(CocoaOverrideError, match="before creating"):
        cocoa_runtime.prepare_cocoa_plugin(cocoa_fixture.path)
    fake_qt.core.QCoreApplication.instance = lambda: None
    fake_qt.core.QCoreApplication.addLibraryPath = lambda unused: None
    with pytest.raises(CocoaOverrideError, match="did not prepend"):
        cocoa_runtime.prepare_cocoa_plugin(cocoa_fixture.path)
    assert fake_qt.paths == ["/original/plugins"]


@pytest.mark.parametrize("failure", ("stock", "changed", "absent", "platform"))
def test_loaded_image_and_unchanged_bytes_are_required(
    cocoa_fixture: CocoaFixture,
    fake_qt: FakeQt,
    monkeypatch: pytest.MonkeyPatch,
    failure: str,
) -> None:
    selection = cocoa_runtime.prepare_cocoa_plugin(cocoa_fixture.path)
    monkeypatch.setattr(
        cocoa_runtime, "_cocoa_class_image", lambda: cocoa_fixture.plugin.resolve()
    )
    if failure == "stock":
        monkeypatch.setattr(
            cocoa_runtime, "_cocoa_class_image", lambda: Path("/stock/libqcocoa.dylib")
        )
    elif failure == "changed":
        cocoa_fixture.plugin.write_bytes(b"replacement after check")
    elif failure == "absent":
        fake_qt.gui.QGuiApplication.instance = lambda: None
    else:
        fake_qt.gui.QGuiApplication.platformName = lambda: "offscreen"
    with pytest.raises(CocoaOverrideError):
        cocoa_runtime.verify_cocoa_plugin(selection)


def test_objc_class_image_uses_public_runtime_signature_and_canonical_path(
    cocoa_fixture: CocoaFixture, monkeypatch: pytest.MonkeyPatch
) -> None:
    calls: list[object] = []

    class Function:
        def __init__(self, result: object) -> None:
            self.argtypes: list[object] = []
            self.restype: object = None
            self.result = result

        def __call__(self, argument: object) -> object:
            calls.append(argument)
            return self.result

    alias = cocoa_fixture.path.parent / "plugin-alias"
    alias.symlink_to(cocoa_fixture.plugin)
    runtime = SimpleNamespace(
        objc_getClass=Function(42), class_getImageName=Function(os.fsencode(alias))
    )
    monkeypatch.setattr(ctypes, "CDLL", lambda path: runtime)
    assert cocoa_runtime._cocoa_class_image() == cocoa_fixture.plugin.resolve()
    assert calls == [b"QMacAccessibilityElement", 42]
    assert runtime.objc_getClass.argtypes == [ctypes.c_char_p]
    assert runtime.objc_getClass.restype is ctypes.c_void_p
    assert runtime.class_getImageName.argtypes == [ctypes.c_void_p]
    assert runtime.class_getImageName.restype is ctypes.c_char_p
    calls.clear()
    runtime.objc_getClass.result = None
    with pytest.raises(CocoaOverrideError, match="unavailable"):
        cocoa_runtime._cocoa_class_image()
    assert calls == [b"QMacAccessibilityElement"]
