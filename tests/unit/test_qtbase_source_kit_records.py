import json
import os
from pathlib import Path

import pytest
from tests.unit._qtbase_source_kit_fixture import KitFixture, write
from tests.unit._qtbase_source_kit_fixture import kit_fixture as kit_fixture
from tools.desktop.qtbase_source_kit_stage import raw_providers


@pytest.mark.parametrize("position", range(5))
@pytest.mark.parametrize("lane", ["raw", "staged"])
def test_checks_each_of_the_five_images(
    kit_fixture: KitFixture, position: int, lane: str
) -> None:
    relative, raw = list(raw_providers(kit_fixture.inputs).items())[position]
    path = raw if lane == "raw" else kit_fixture.inputs.stage / "python" / relative
    write(path, "different provider")
    with pytest.raises(ValueError):
        kit_fixture.collect()
    assert not kit_fixture.destination.exists()


@pytest.mark.parametrize(
    "record", ["stage-inputs.json", "stage-files.json", "qt-runtime-files.json"]
)
def test_rejects_changed_linked_record(kit_fixture: KitFixture, record: str) -> None:
    path = kit_fixture.inputs.stage / record
    write(path, path.read_text() + "\n")
    with pytest.raises(ValueError):
        kit_fixture.collect()
    assert not kit_fixture.destination.exists()


@pytest.mark.parametrize("relative", [".tag", ".cmake.conf", "CMakeCache.txt"])
@pytest.mark.parametrize("kind", ["link", "directory", "fifo"])
def test_rejects_nonregular_text_before_reading(
    kit_fixture: KitFixture, relative: str, kind: str
) -> None:
    if kind == "fifo" and not hasattr(os, "mkfifo"):
        pytest.skip("This platform does not support FIFO files")
    root = (
        kit_fixture.inputs.upstream_build
        if relative == "CMakeCache.txt"
        else kit_fixture.inputs.source
    )
    path = root / relative
    path.unlink()
    if kind == "link":
        path.symlink_to(kit_fixture.inputs.archive)
    elif kind == "directory":
        path.mkdir()
    else:
        os.mkfifo(path)
    with pytest.raises(ValueError, match="canonical regular"):
        kit_fixture.collect()
    assert not kit_fixture.destination.exists()


def test_copies_every_available_compiler_record(kit_fixture: KitFixture) -> None:
    names = (
        "CMakeFiles/4.4.3/CMakeCCompiler.cmake",
        "CMakeFiles/4.4.3/CMakeOBJCCompiler.cmake",
        "CMakeFiles/4.4.3/CMakeOBJCXXCompiler.cmake",
        "CMakeFiles/4.4.3/CMakeASMCompiler.cmake",
        "config.opt",
        "config.redo",
        ".ninja_deps",
    )
    for name in names:
        write(kit_fixture.inputs.upstream_build / name, "retained configuration")
    result = json.loads(kit_fixture.collect().read_text())
    for name in names:
        assert f"build-records/upstream/{name}" in result["files"]


def test_rejects_tracked_escape(kit_fixture: KitFixture) -> None:
    kit_fixture.tracked.append("../upstream.tar.xz")
    with pytest.raises(ValueError, match="escapes"):
        kit_fixture.collect()
    assert not kit_fixture.destination.exists()


def test_rejects_patch_source_escape(kit_fixture: KitFixture) -> None:
    first = kit_fixture.inputs.patch_project / kit_fixture.tracked[0]
    assert first.name == "CMakeLists.txt"
    patch = next(kit_fixture.inputs.patch_project.glob("*.patch"))
    write(patch, "--- a/../outside.cpp\n+++ b/../outside.cpp\n")
    with pytest.raises(ValueError, match="canonical relative"):
        kit_fixture.collect()
    assert not kit_fixture.destination.exists()


def test_rejects_duplicate_cache_key(kit_fixture: KitFixture) -> None:
    path: Path = kit_fixture.inputs.upstream_build / "CMakeCache.txt"
    write(path, path.read_text() + "\nCMAKE_BUILD_TYPE:STRING=Release")
    with pytest.raises(ValueError, match="duplicate"):
        kit_fixture.collect()
    assert not kit_fixture.destination.exists()
