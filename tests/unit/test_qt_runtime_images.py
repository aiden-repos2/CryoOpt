"""Synthetic framework paths; image enumeration is always replaced by a double."""

from pathlib import Path

import pytest

from cryoopt.gui import qt_runtime_images
from cryoopt.gui.cocoa_manifest import QT_LIBRARIES, CocoaOverrideError


def framework(root: Path, name: str) -> Path:
    binary = root / f"{name}.framework" / "Versions" / "A" / name
    binary.parent.mkdir(parents=True, exist_ok=True)
    binary.write_bytes(b"Synthetic image, never execute")
    return binary


@pytest.fixture
def providers(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> tuple[Path, list[str]]:
    root = tmp_path / "private/Qt/lib"
    images = [str(framework(root, name)) for name in QT_LIBRARIES]
    monkeypatch.setattr(qt_runtime_images, "_dyld_image_names", lambda: tuple(images))
    return root, images


def test_correct_images_are_returned_in_stable_order(
    providers: tuple[Path, list[str]],
) -> None:
    root, images = providers
    images.reverse()
    assert qt_runtime_images.verify_loaded_qt_images(root) == tuple(
        (name, root / f"{name}.framework/Versions/A/{name}") for name in QT_LIBRARIES
    )


@pytest.mark.parametrize("name", QT_LIBRARIES)
def test_existing_files_do_not_satisfy_missing_loaded_images(
    providers: tuple[Path, list[str]], name: str
) -> None:
    root, images = providers
    images[:] = [image for image in images if Path(image).name != name]
    with pytest.raises(CocoaOverrideError, match=f"not loaded.*{name}"):
        qt_runtime_images.verify_loaded_qt_images(root)


@pytest.mark.parametrize("different_root", (False, True))
def test_duplicate_images_are_not_hidden_by_deduplication(
    providers: tuple[Path, list[str]], tmp_path: Path, different_root: bool
) -> None:
    root, images = providers
    duplicate = framework(tmp_path / "stock", "QtCore") if different_root else images[0]
    images.append(str(duplicate))
    with pytest.raises(CocoaOverrideError, match=r"Duplicate.*QtCore"):
        qt_runtime_images.verify_loaded_qt_images(root)


@pytest.mark.parametrize("name", ("QtCore", "QtDBus", "QtWebEngineCore"))
def test_every_observed_framework_must_use_the_selected_provider(
    providers: tuple[Path, list[str]], tmp_path: Path, name: str
) -> None:
    root, images = providers
    framework(root, name)
    images[:] = [image for image in images if Path(image).name != name]
    images.append(str(framework(tmp_path / "stock", name)))
    with pytest.raises(CocoaOverrideError, match=f"Loaded {name}.*outside"):
        qt_runtime_images.verify_loaded_qt_images(root)


def test_retained_dependencies_are_checked_without_requiring_unloaded_modules(
    providers: tuple[Path, list[str]],
) -> None:
    root, images = providers
    additions = ("QtDBus", "QtWebEngineCore", "QtWebEngineWidgets", "QtNetwork")
    images.extend(str(framework(root, name)) for name in additions)
    framework(root, "QtQuick")
    loaded = dict(
        qt_runtime_images.verify_loaded_qt_images(
            root, required=QT_LIBRARIES + additions[:3]
        )
    )
    assert set(loaded) == set(QT_LIBRARIES + additions)
    assert "QtQuick" not in loaded


def test_later_phase_can_require_webengine(
    providers: tuple[Path, list[str]],
) -> None:
    root, _ = providers
    framework(root, "QtWebEngineWidgets")
    with pytest.raises(CocoaOverrideError, match=r"not loaded.*QtWebEngineWidgets"):
        qt_runtime_images.verify_loaded_qt_images(
            root, required=(*QT_LIBRARIES, "QtWebEngineWidgets")
        )


def test_single_framework_symlink_alias_is_canonicalized(
    providers: tuple[Path, list[str]], tmp_path: Path
) -> None:
    root, images = providers
    alias = tmp_path / "alias"
    alias.symlink_to(root, target_is_directory=True)
    images[0] = str(alias / "QtCore.framework/Versions/A/QtCore")
    assert dict(qt_runtime_images.verify_loaded_qt_images(root))["QtCore"] == (
        root / "QtCore.framework/Versions/A/QtCore"
    )


def test_two_alias_entries_still_count_as_duplicate_images(
    providers: tuple[Path, list[str]], tmp_path: Path
) -> None:
    root, images = providers
    alias = tmp_path / "alias"
    alias.symlink_to(root, target_is_directory=True)
    images.append(str(alias / "QtCore.framework/Versions/A/QtCore"))
    with pytest.raises(CocoaOverrideError, match=r"Duplicate.*QtCore"):
        qt_runtime_images.verify_loaded_qt_images(root)


def test_provider_symlink_must_not_escape_library_directory(
    providers: tuple[Path, list[str]], tmp_path: Path
) -> None:
    root, images = providers
    external = framework(tmp_path / "stock", "QtDBus")
    alias = root / "QtDBus.framework"
    alias.symlink_to(external.parents[2], target_is_directory=True)
    images.append(str(alias / "Versions/A/QtDBus"))
    with pytest.raises(CocoaOverrideError, match=r"QtDBus.*outside"):
        qt_runtime_images.verify_loaded_qt_images(root)


def test_unrelated_shared_cache_images_and_binding_modules_are_not_resolved(
    providers: tuple[Path, list[str]], monkeypatch: pytest.MonkeyPatch
) -> None:
    root, images = providers
    unrelated = {
        "/System/Library/Frameworks/Foundation.framework/Versions/C/Foundation",
        "/usr/lib/libSystem.B.dylib",
        "/unrelated/PySide6/QtCore.abi3.so",
    }
    images.extend(sorted(unrelated))
    resolve = Path.resolve

    def checked_resolve(path: Path, strict: bool = False) -> Path:
        assert str(path) not in unrelated
        return resolve(path, strict=strict)

    monkeypatch.setattr(Path, "resolve", checked_resolve)
    assert len(qt_runtime_images.verify_loaded_qt_images(root)) == 3


@pytest.mark.parametrize(
    "bad", ("@rpath/QtCore.framework/QtCore", "/QtCore.framework/X")
)
def test_non_absolute_or_malformed_qt_image_is_rejected(
    providers: tuple[Path, list[str]], bad: str
) -> None:
    root, images = providers
    images[0] = bad
    with pytest.raises(CocoaOverrideError, match="Invalid loaded Qt framework path"):
        qt_runtime_images.verify_loaded_qt_images(root)


def test_missing_observed_provider_file_has_a_bounded_diagnostic(
    providers: tuple[Path, list[str]],
) -> None:
    root, images = providers
    images.append(str(root / "QtDBus.framework/Versions/A/QtDBus"))
    with pytest.raises(CocoaOverrideError, match="Cannot resolve"):
        qt_runtime_images.verify_loaded_qt_images(root)


@pytest.mark.parametrize("required", (("QtCore", "QtCore"), ("../outside",)))
def test_required_names_are_unique_framework_names(
    providers: tuple[Path, list[str]], required: tuple[str, ...]
) -> None:
    root, _ = providers
    with pytest.raises(CocoaOverrideError, match="Invalid required"):
        qt_runtime_images.verify_loaded_qt_images(root, required=required)
