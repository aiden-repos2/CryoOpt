"""Inert Qt module doubles for loader-boundary tests, not a native runtime."""

import sys
from dataclasses import dataclass
from pathlib import Path
from types import ModuleType, SimpleNamespace
from typing import cast

import pytest
from tests.unit._cocoa_fixture import CocoaFixture
from tests.unit._cocoa_fixture import cocoa_fixture as cocoa_fixture


@dataclass
class FakeQt:
    package: SimpleNamespace
    shiboken: SimpleNamespace
    core: SimpleNamespace
    gui: SimpleNamespace
    widgets: SimpleNamespace
    paths: list[str]
    versions: dict[str, str]
    site: Path


@pytest.fixture
def fake_qt(cocoa_fixture: CocoaFixture, monkeypatch: pytest.MonkeyPatch) -> FakeQt:
    package_root = cocoa_fixture.libraries.parent.parent
    paths = ["/original/plugins"]
    versions = dict.fromkeys(
        ("PySide6", "PySide6-Addons", "PySide6-Essentials", "shiboken6"), "6.11.2"
    )
    application = SimpleNamespace(
        instance=lambda: None,
        libraryPaths=lambda: paths[:],
        addLibraryPath=lambda path: paths.insert(0, path),
        setLibraryPaths=lambda values: paths.__setitem__(slice(None), values),
    )
    core = SimpleNamespace(
        __file__=str(package_root / "QtCore.abi3.so"),
        qVersion=lambda: "6.11.2",
        QCoreApplication=application,
        QLibraryInfo=SimpleNamespace(
            path=lambda unused: str(cocoa_fixture.libraries),
            LibraryPath=SimpleNamespace(LibrariesPath=1),
        ),
    )
    gui = SimpleNamespace(
        __file__=str(package_root / "QtGui.abi3.so"),
        QGuiApplication=SimpleNamespace(
            instance=lambda: object(), platformName=lambda: "cocoa"
        ),
    )
    widgets = SimpleNamespace(__file__=str(package_root / "QtWidgets.abi3.so"))
    package = SimpleNamespace(
        __file__=str(package_root / "__init__.py"),
        __version__="6.11.2",
        QtCore=core,
        QtGui=gui,
        QtWidgets=widgets,
    )
    shiboken = SimpleNamespace(
        __file__=str(package_root.parent / "shiboken6/__init__.py"),
        __version__="6.11.2",
    )
    for name, module in (
        ("PySide6", package),
        ("PySide6.QtCore", core),
        ("PySide6.QtGui", gui),
        ("PySide6.QtWidgets", widgets),
        ("shiboken6", shiboken),
    ):
        monkeypatch.setitem(sys.modules, name, cast(ModuleType, module))
    monkeypatch.setattr(sys, "platform", "darwin")
    monkeypatch.setattr("cryoopt.gui.cocoa_runtime.platform.machine", lambda: "arm64")
    monkeypatch.delenv("QT_QPA_PLATFORM", raising=False)
    monkeypatch.setattr(
        "cryoopt.gui.cocoa_runtime.metadata.distribution",
        lambda name: SimpleNamespace(
            version=versions[name],
            locate_file=lambda path: package_root.parent / path,
        ),
    )
    return FakeQt(
        package, shiboken, core, gui, widgets, paths, versions, package_root.parent
    )
