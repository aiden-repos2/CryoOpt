"""Only the exact post-hook bundled plugin value can pass frozen verification."""

import sys
from pathlib import Path

import pytest
from tests.unit._qt_frozen_startup_fixture import frozen_runtime as frozen_runtime
from tests.unit._qt_runtime_bootstrap_fixture import RuntimeFixture
from tests.unit._qt_runtime_bootstrap_fixture import runtime_fixture as runtime_fixture

from cryoopt.gui import qt_runtime_bootstrap, qt_runtime_providers, qt_runtime_startup
from cryoopt.gui.qt_runtime_manifest import QtRuntimeError


def test_exact_posthook_value_keeps_every_provider_checkpoint(
    frozen_runtime: RuntimeFixture,
) -> None:
    selection = qt_runtime_startup.prepare_frozen_runtime()
    calls: list[tuple[bool, bool]] = []

    def verify(
        manifest: object, *, platform_name: str, after_application: bool, desktop: bool
    ) -> None:
        assert manifest is selection.manifest and platform_name == "cocoa"
        calls.append((after_application, desktop))

    frozen_runtime.monkeypatch.setattr(
        qt_runtime_providers, "verify_runtime_providers", verify
    )
    frozen_runtime.monkeypatch.setenv(
        "QT_PLUGIN_PATH", str(selection.manifest.libraries.parent / "plugins")
    )
    for after, desktop in ((False, False), (True, False), (True, True)):
        qt_runtime_bootstrap.verify_runtime(
            selection, after_application=after, desktop=desktop
        )
    assert calls == [(False, False), (True, False), (True, True)]


@pytest.mark.parametrize(
    "fault",
    (
        "extra",
        "alias",
        "trailing-slash",
        "relative",
        "extraction-alias",
        "wrong-bundle",
    ),
)
def test_external_or_nonexact_frozen_plugin_values_are_rejected(
    frozen_runtime: RuntimeFixture, fault: str
) -> None:
    selection = qt_runtime_startup.prepare_frozen_runtime()
    plugin = selection.manifest.libraries.parent / "plugins"
    value = str(plugin)
    patch = frozen_runtime.monkeypatch
    if fault == "extra":
        value += ":/other/plugins"
    elif fault == "alias":
        alias = selection.manifest.root / "alias"
        alias.symlink_to(plugin)
        value = str(alias)
    elif fault == "trailing-slash":
        value += "/"
    elif fault == "relative":
        value = "Frameworks/PySide6/Qt/plugins"
    elif fault == "extraction-alias":
        alias = selection.manifest.root / "alias"
        alias.symlink_to(selection.manifest.python_root)
        patch.setattr(sys, "_MEIPASS", str(alias))
        value = str(alias / "PySide6/Qt/plugins")
    else:
        patch.setattr(sys, "executable", "/other/Contents/MacOS/CryoOpt")
    patch.setenv("QT_PLUGIN_PATH", value)
    with pytest.raises(QtRuntimeError):
        qt_runtime_bootstrap.verify_runtime(selection)


@pytest.mark.parametrize(
    "name",
    tuple(
        name
        for name in qt_runtime_bootstrap._LOADER_OVERRIDES
        if name != "QT_PLUGIN_PATH"
    ),
)
def test_no_other_loader_override_is_allowed_after_the_frozen_hook(
    frozen_runtime: RuntimeFixture, name: str
) -> None:
    selection = qt_runtime_startup.prepare_frozen_runtime()
    frozen_runtime.monkeypatch.setenv(
        "QT_PLUGIN_PATH", str(selection.manifest.libraries.parent / "plugins")
    )
    frozen_runtime.monkeypatch.setenv(name, "/other/provider")
    with pytest.raises(QtRuntimeError, match="loader overrides"):
        qt_runtime_bootstrap.verify_runtime(selection)


def test_source_verification_still_rejects_its_own_plugin_directory(
    runtime_fixture: RuntimeFixture,
) -> None:
    selection = qt_runtime_bootstrap.prepare_runtime(Path("source.json"))
    runtime_fixture.monkeypatch.setenv(
        "QT_PLUGIN_PATH", str(selection.manifest.libraries.parent / "plugins")
    )
    with pytest.raises(QtRuntimeError, match="loader overrides"):
        qt_runtime_bootstrap.verify_runtime(selection)
