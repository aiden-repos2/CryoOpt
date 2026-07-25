"""Matched plugin checks use mocked dyld and Objective-C image observations."""

from pathlib import Path

import pytest
from tests.unit._qt_runtime_bootstrap_fixture import RuntimeFixture, file_record
from tests.unit._qt_runtime_bootstrap_fixture import runtime_fixture as runtime_fixture
from tests.unit.test_qt_runtime_providers import prepared

from cryoopt.gui import qt_runtime_bootstrap, qt_runtime_images, qt_runtime_providers
from cryoopt.gui.cocoa_manifest import CocoaOverrideError
from cryoopt.gui.qt_runtime_manifest import QtRuntimeError


@pytest.mark.parametrize("platform", ("cocoa", "offscreen"))
def test_post_application_verifies_the_selected_platform(
    runtime_fixture: RuntimeFixture, platform: str
) -> None:
    runtime_fixture.monkeypatch.setenv("QT_QPA_PLATFORM", platform)
    selection = prepared(runtime_fixture)
    runtime_fixture.modules["PySide6.QtGui"].QGuiApplication.platformName = lambda: (
        platform
    )
    if platform == "offscreen":

        def forbidden() -> Path:
            pytest.fail("Offscreen must not inspect Cocoa classes")

        runtime_fixture.monkeypatch.setattr(
            qt_runtime_providers, "_cocoa_class_image", forbidden
        )
    qt_runtime_bootstrap.verify_runtime(selection, after_application=True)


@pytest.mark.parametrize("fault", ("absent", "platform", "path", "hash", "class"))
def test_wrong_post_application_provider_never_passes(
    runtime_fixture: RuntimeFixture, fault: str
) -> None:
    selection = prepared(runtime_fixture)
    application = runtime_fixture.modules["PySide6.QtGui"].QGuiApplication
    patch = runtime_fixture.monkeypatch
    if fault == "absent":
        application.instance = lambda: None
    elif fault == "platform":
        application.platformName = lambda: "offscreen"
    elif fault == "path":
        other = file_record(selection.manifest.root / "stock/libqcocoa.dylib").path
        patch.setattr(
            qt_runtime_providers, "verify_loaded_qt_plugin", lambda path: other
        )
    elif fault == "hash":
        dict(selection.manifest.plugins)["cocoa"].path.write_bytes(b"changed plugin")
    else:
        patch.setattr(
            qt_runtime_providers,
            "_cocoa_class_image",
            lambda: Path("/stock/libqcocoa.dylib"),
        )
    with pytest.raises(QtRuntimeError):
        qt_runtime_bootstrap.verify_runtime(selection, after_application=True)


def test_pre_application_verification_does_not_query_a_plugin(
    runtime_fixture: RuntimeFixture,
) -> None:
    def forbidden(path: Path) -> Path:
        pytest.fail("Pre-application check must not query a platform plugin")

    runtime_fixture.monkeypatch.setattr(
        qt_runtime_providers, "verify_loaded_qt_plugin", forbidden
    )
    qt_runtime_bootstrap.verify_runtime(prepared(runtime_fixture))


@pytest.mark.parametrize("fault", ("missing", "duplicate", "other-platform", "outside"))
def test_platform_image_enumeration_rejects_ambiguous_or_wrong_images(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, fault: str
) -> None:
    selected = file_record(tmp_path / "selected/platforms/libqcocoa.dylib").path
    other = file_record(tmp_path / "outside/platforms/libqcocoa.dylib").path
    offscreen = file_record(tmp_path / "selected/platforms/libqoffscreen.dylib").path
    images = {
        "missing": (),
        "duplicate": (selected, selected),
        "other-platform": (selected, offscreen),
        "outside": (other,),
    }[fault]
    monkeypatch.setattr(
        qt_runtime_images, "_dyld_image_names", lambda: tuple(map(str, images))
    )
    with pytest.raises(CocoaOverrideError):
        qt_runtime_images.verify_loaded_qt_plugin(selected)


@pytest.mark.parametrize("platform", ("cocoa", "offscreen"))
def test_platform_image_enumeration_accepts_one_canonical_alias(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, platform: str
) -> None:
    selected = file_record(tmp_path / f"selected/platforms/libq{platform}.dylib").path
    alias = tmp_path / "alias"
    alias.symlink_to(selected.parent)
    images = (str(alias / selected.name), "/usr/lib/libSystem.B.dylib")
    monkeypatch.setattr(qt_runtime_images, "_dyld_image_names", lambda: images)
    assert qt_runtime_images.verify_loaded_qt_plugin(selected) == selected


def test_image_inspection_failure_remains_a_full_runtime_error(
    runtime_fixture: RuntimeFixture,
) -> None:
    def unavailable(path: Path) -> Path:
        raise CocoaOverrideError("synthetic unstable snapshot")

    runtime_fixture.monkeypatch.setattr(
        qt_runtime_providers, "verify_loaded_qt_plugin", unavailable
    )
    with pytest.raises(QtRuntimeError, match="unstable snapshot"):
        qt_runtime_bootstrap.verify_runtime(
            prepared(runtime_fixture), after_application=True
        )
