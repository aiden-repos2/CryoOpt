"""Relocate inert startup providers into the frozen bundle's real layout."""

import sys
from dataclasses import replace
from pathlib import Path

import pytest
from tests.unit._qt_runtime_bootstrap_fixture import RuntimeFixture
from tests.unit._qt_runtime_bootstrap_fixture import runtime_fixture as runtime_fixture

from cryoopt.gui import qt_runtime_providers, qt_runtime_startup
from cryoopt.gui.qt_runtime_records import FROZEN_MANIFEST_RELATIVE


@pytest.fixture
def frozen_runtime(runtime_fixture: RuntimeFixture) -> RuntimeFixture:
    fixture = runtime_fixture
    source = fixture.manifest.python_root
    python = fixture.manifest.root / "Frameworks"
    source.rename(python)

    def relocated(path: Path) -> Path:
        return python / path.relative_to(source)

    groups = {
        name: tuple(
            (key, replace(record, path=relocated(record.path)))
            for key, record in getattr(fixture.manifest, name)
        )
        for name in ("frameworks", "bindings", "plugins")
    }
    fixture.manifest = replace(
        fixture.manifest,
        layout="frozen",
        python_root=python,
        frameworks=groups["frameworks"],
        bindings=groups["bindings"],
        plugins=groups["plugins"],
    )
    for module in fixture.modules.values():
        module.__file__ = str(relocated(Path(module.__file__)))
        if hasattr(module, "__path__"):
            module.__path__ = [str(relocated(Path(path))) for path in module.__path__]
    for name, spec in fixture.specs.items():
        spec.origin = str(python / name / "__init__.py")
        spec.submodule_search_locations = [str(python / name)]
    for distribution in fixture.distributions.values():
        distribution.locate_file = lambda package: python / package
    fixture.images[:] = [(name, relocated(path)) for name, path in fixture.images]
    libraries = fixture.manifest.libraries
    fixture.modules["PySide6.QtCore"].QLibraryInfo.path = lambda kind: str(
        libraries if kind == 1 else libraries.parent / "plugins"
    )
    patch = fixture.monkeypatch
    patch.setattr(
        qt_runtime_providers,
        "_cocoa_class_image",
        lambda: dict(fixture.manifest.plugins)["cocoa"].path,
    )
    record = fixture.manifest.root / FROZEN_MANIFEST_RELATIVE
    record.parent.mkdir()
    record.write_text('{"layout": "frozen"}\n')
    patch.setattr(sys, "frozen", True)
    patch.setattr(sys, "_MEIPASS", str(python), raising=False)
    patch.setattr(sys, "executable", str(fixture.manifest.root / "MacOS/CryoOpt"))
    patch.setattr(qt_runtime_startup, "_prepared", None)
    patch.setattr(qt_runtime_startup, "_frozen_required", False)
    return fixture
