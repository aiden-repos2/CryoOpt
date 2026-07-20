import os
import shutil
from pathlib import Path

import pytest
from tests.unit._qt_runtime_staging_fixture import (
    RuntimeFixture,
    distribution,
    inventory,
    write,
)
from tests.unit._qt_runtime_staging_fixture import (
    runtime_fixture as runtime_fixture,
)
from tools.desktop import qt_runtime_staging as staging


def test_complete_copy_overlays_only_explicit_runtime_files(
    runtime_fixture: RuntimeFixture, tmp_path: Path
) -> None:
    fixture = runtime_fixture
    spec = fixture.prepare()
    inputs = inventory(fixture.base)
    expected = {
        f"{package.name}/{relative}": content
        for package in spec.packages
        for relative, content in inventory(package).items()
    }
    assert len(spec.packages) == 6
    assert len(spec.overlays) == 17
    for source, relative in spec.overlays:
        assert relative in expected
        expected[relative] = source.read_bytes()
    snapshot = staging.snapshot_runtime_inputs(spec)
    output = tmp_path / "private-runtime"

    providers = staging.copy_runtime(spec, output, snapshot)

    assert inventory(output) == expected
    assert inventory(fixture.base) == inputs
    assert staging.snapshot_runtime_inputs(spec) == snapshot
    assert providers == tuple(
        output / f"PySide6/Qt/lib/{name}.framework/Versions/A/{name}"
        for name in ("QtCore", "QtGui", "QtWidgets")
    ) + tuple(
        output / "PySide6/Qt/plugins/platforms" / name
        for name in ("libqcocoa.dylib", "libqoffscreen.dylib")
    )
    for package in spec.packages[2:]:
        assert inventory(output / package.name) == inventory(package)
    process = Path(
        "PySide6/Qt/lib/QtWebEngineCore.framework/Helpers/QtWebEngineProcess.app/"
        "Contents/MacOS/QtWebEngineProcess"
    )
    assert (output / process).stat().st_mode == (fixture.site / process).stat().st_mode
    assert not (output / "unrelated.py").exists()
    assert not tuple(output.rglob("*.prl"))
    assert not tuple(output.rglob("build-only.h"))


def test_relative_internal_framework_symlinks_are_preserved(
    runtime_fixture: RuntimeFixture, tmp_path: Path
) -> None:
    spec = runtime_fixture.prepare()
    output = tmp_path / "copied"
    staging.copy_runtime(spec, output, staging.snapshot_runtime_inputs(spec))
    framework = output / "PySide6/Qt/lib/QtCore.framework"
    assert (framework / "Versions/Current").is_symlink()
    assert (framework / "Versions/Current").readlink() == Path("A")
    assert (framework / "QtCore").readlink() == Path("Versions/Current/QtCore")
    assert (framework / "QtCore").read_bytes() == b"repaired QtCore"


@pytest.mark.parametrize(
    "kind", ["absolute_internal", "absolute_external", "escape", "dangling"]
)
def test_unsafe_package_links_are_rejected(
    runtime_fixture: RuntimeFixture, kind: str
) -> None:
    fixture = runtime_fixture
    external = write(fixture.base / "external.txt", b"outside the package")
    target = {
        "absolute_internal": fixture.site / "PySide6/__init__.py",
        "absolute_external": external,
        "escape": Path("../../external.txt"),
        "dangling": Path("missing.txt"),
    }[kind]
    (fixture.site / "PySide6/unsafe").symlink_to(target)
    with pytest.raises((ValueError, OSError)):
        staging.snapshot_runtime_inputs(fixture.prepare())


@pytest.mark.skipif(not hasattr(os, "mkfifo"), reason="requires a FIFO")
def test_special_package_file_is_rejected_before_hashing(
    runtime_fixture: RuntimeFixture,
) -> None:
    os.mkfifo(runtime_fixture.site / "PySide6/pipe")
    with pytest.raises(ValueError, match="Unsupported runtime filesystem entry"):
        staging.snapshot_runtime_inputs(runtime_fixture.prepare())


@pytest.mark.parametrize("package", ["PySide6", "shiboken6"])
def test_package_directory_must_be_real(
    runtime_fixture: RuntimeFixture, package: str
) -> None:
    original = runtime_fixture.site / package
    moved = runtime_fixture.base / package
    original.rename(moved)
    original.symlink_to(moved, target_is_directory=True)
    with pytest.raises(ValueError, match="real PySide6 and shiboken6"):
        runtime_fixture.prepare()


@pytest.mark.parametrize("version", ["6.11.1", "6.11.2+local", "6.12.0"])
def test_distribution_version_must_match_exactly(
    runtime_fixture: RuntimeFixture, version: str
) -> None:
    path = runtime_fixture.site / "PySide6-6.11.2.dist-info/METADATA"
    path.write_text(path.read_text().replace("Version: 6.11.2", f"Version: {version}"))
    with pytest.raises(ValueError, match="exact"):
        runtime_fixture.prepare()


@pytest.mark.parametrize(
    "defect",
    [
        "missing",
        "duplicate",
        "no_record",
        "double_record",
        "outside_record",
        "outside_directory",
    ],
)
def test_distribution_metadata_is_complete_unique_and_confined(
    runtime_fixture: RuntimeFixture, defect: str
) -> None:
    fixture = runtime_fixture
    directory = fixture.site / "PySide6-6.11.2.dist-info"
    if defect in {"missing", "outside_directory"}:
        outside = fixture.base / directory.name
        directory.rename(outside)
        if defect == "outside_directory":
            directory.symlink_to(outside, target_is_directory=True)
    elif defect == "duplicate":
        distribution(fixture.site, "PySide6", suffix="duplicate")
    else:
        record = directory / "RECORD"
        if defect == "no_record":
            record.rename(directory / "RECORD.saved")
        elif defect == "double_record":
            record.write_text(record.read_text() + f"{directory.name}/METADATA,,\n")
        else:
            record.write_text("../outside.dist-info/METADATA,,\n")
    with pytest.raises(ValueError):
        fixture.prepare()


def test_framework_overlay_cannot_escape_library_root(
    runtime_fixture: RuntimeFixture,
) -> None:
    source = runtime_fixture.libraries / "QtCore.framework/Versions/A/QtCore"
    outside = runtime_fixture.base / "external-core"
    source.rename(outside)
    source.symlink_to(outside)
    with pytest.raises(ValueError, match="escapes"):
        runtime_fixture.prepare()


@pytest.mark.parametrize("alias", ["leaf", "parent"])
def test_overlay_alias_cannot_overwrite_an_unrelated_retained_file(
    runtime_fixture: RuntimeFixture, tmp_path: Path, alias: str
) -> None:
    fixture = runtime_fixture
    package = fixture.site / "PySide6"
    framework = package / "Qt/lib/QtCore.framework"
    if alias == "leaf":
        target = framework / "Versions/A/QtCore"
        target.rename(target.with_suffix(".saved"))
        victim = package / "assets/application.svg"
        target.symlink_to(os.path.relpath(victim, target.parent))
    else:
        target = framework / "Resources"
        target.rename(framework / "RetainedResources")
        target.symlink_to("RetainedResources", target_is_directory=True)
        victim = framework / "RetainedResources/Info.plist"
    before, retained = inventory(fixture.base), victim.read_bytes()
    spec = fixture.prepare()
    snapshot = staging.snapshot_runtime_inputs(spec)
    output = tmp_path / "refused-alias"
    with pytest.raises(ValueError, match="canonical package destination"):
        staging.copy_runtime(spec, output, snapshot)
    assert inventory(fixture.base) == before
    assert (output / "PySide6" / victim.relative_to(package)).read_bytes() == retained


@pytest.mark.parametrize(
    "kind",
    [
        "existing_directory",
        "existing_file",
        "dangling_link",
        "inside_package",
        "inside_overlay",
    ],
)
def test_destination_cannot_reuse_or_overlap_inputs(
    runtime_fixture: RuntimeFixture, tmp_path: Path, kind: str
) -> None:
    spec = runtime_fixture.prepare()
    destination = tmp_path / "output"
    if kind == "existing_directory":
        destination.mkdir()
    elif kind == "existing_file":
        destination.write_bytes(b"preserve")
    elif kind == "dangling_link":
        destination.symlink_to(tmp_path / "absent-target")
    elif kind == "inside_package":
        destination = spec.packages[0] / "output"
    else:
        destination = spec.overlays[0][0] / "output"
    before = inventory(runtime_fixture.base)
    with pytest.raises((ValueError, FileExistsError)):
        staging.require_separate_destination(spec, destination)
    assert inventory(runtime_fixture.base) == before
    assert not (tmp_path / "absent-target").exists()


@pytest.mark.parametrize("changed", ["package", "overlay"])
def test_inputs_changing_during_copy_cannot_be_accepted(
    runtime_fixture: RuntimeFixture,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    changed: str,
) -> None:
    fixture = runtime_fixture
    spec = fixture.prepare()
    snapshot = staging.snapshot_runtime_inputs(spec)
    real_copy = shutil.copy2
    altered = False

    def changing_copy(source: Path, target: Path) -> Path:
        nonlocal altered
        result = real_copy(source, target)
        if not altered:
            altered = True
            victim = (
                fixture.site / "PySide6/assets/application.svg"
                if changed == "package"
                else source
            )
            victim.write_bytes(b"changed while copying")
        return result

    monkeypatch.setattr(staging.shutil, "copy2", changing_copy)
    output = tmp_path / "incomplete"
    with pytest.raises(ValueError, match=r"changed|differs"):
        staging.copy_runtime(spec, output, snapshot)
    assert altered
    assert output.is_dir()
    assert not (output / "stage.json").exists()


def test_interrupted_copy_preserves_inputs_and_partial_diagnostics(
    runtime_fixture: RuntimeFixture,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    spec = runtime_fixture.prepare()
    snapshot = staging.snapshot_runtime_inputs(spec)

    def interrupted_copy(source: Path, target: Path) -> Path:
        raise OSError("injected copy interruption")

    monkeypatch.setattr(staging.shutil, "copy2", interrupted_copy)
    output = tmp_path / "partial"
    with pytest.raises(OSError, match="injected copy interruption"):
        staging.copy_runtime(spec, output, snapshot)
    assert (output / "PySide6/__init__.py").is_file()
    assert not (output / "stage.json").exists()
    assert staging.snapshot_runtime_inputs(spec) == snapshot
