import json
from pathlib import Path
from typing import cast

import pytest
from tests.unit._qtbase_source_kit_fixture import KitFixture, write
from tests.unit._qtbase_source_kit_fixture import kit_fixture as kit_fixture
from tools.desktop.qtbase_source_kit import main
from tools.desktop.qtbase_source_kit_records import ARCHIVE_NAME, STAGE_RECORDS

from cryoopt.gui.cocoa_manifest import QTBASE_REVISION
from cryoopt.gui.qt_runtime_manifest import PATCH_NAMES


def test_copies_complete_inputs_and_keeps_associations(kit_fixture: KitFixture) -> None:
    fixture = kit_fixture
    original = {
        path: path.read_bytes()
        for root in fixture.inputs.paths()
        for path in ([root] if root.is_file() else root.rglob("*"))
        if path.is_file()
    }
    fixture.git_status = " M helper.h\0"
    result = fixture.collect()
    record = json.loads(result.read_text())
    assert record["status"] == "recorded_reconstruction_inputs"
    assert record["qtbase_source_revision"] == QTBASE_REVISION
    assert record["patch_project"]["repository_revision"] == "b" * 40
    assert record["patch_project"]["tracked_status_porcelain"] == [" M helper.h"]
    assert [item["name"] for item in record["patches"]] == list(PATCH_NAMES)
    assert len(record["providers"]) == 5
    assert "byte-identical reproducibility" in record["not_proven"]
    copied = record["files"]
    assert f"archive/{ARCHIVE_NAME}" in copied
    assert {f"stage-records/{name}" for name in STAGE_RECORDS} <= set(copied)
    assert {f"patch-project/{name}" for name in fixture.tracked} <= set(copied)
    assert "build-records/upstream/config.summary" in copied
    assert "build-records/cocoa/config.summary" not in copied
    assert (
        record["build_settings"]["upstream"]["CMAKE_CXX_FLAGS_RELEASE"]
        == "-DNDEBUG -O2"
    )
    assert (
        record["build_settings"]["cocoa"]["CMAKE_CXX_FLAGS_RELEASE"] == "-O3 -DNDEBUG"
    )
    for relative, item in copied.items():
        output = fixture.destination / relative
        assert output.read_bytes() == original[Path(item["source"])]
        assert output.stat().st_size == item["bytes"]
    assert all(path.read_bytes() == data for path, data in original.items())
    assert not (fixture.destination / "python").exists()
    assert (
        json.loads((fixture.destination / "collection-inputs.json").read_text())[
            "status"
        ]
        == "collecting"
    )


def test_cli_is_explicit_and_uses_same_collector(kit_fixture: KitFixture) -> None:
    arguments: list[str] = []
    for name, path in zip(
        (
            "archive",
            "source",
            "upstream-build",
            "cocoa-build",
            "stage",
            "patch-project",
        ),
        kit_fixture.inputs.paths(),
        strict=True,
    ):
        arguments.extend((f"--{name}", str(path)))
    assert main([*arguments, "--output", str(kit_fixture.destination)]) == 0


@pytest.mark.parametrize("missing", [*PATCH_NAMES, "CMakeLists.txt", "REBUILD_KIT.md"])
def test_requires_complete_tracked_project(
    kit_fixture: KitFixture, missing: str
) -> None:
    kit_fixture.tracked.remove(missing)
    with pytest.raises(ValueError, match="not tracked"):
        kit_fixture.collect()
    assert not kit_fixture.destination.exists()


@pytest.mark.parametrize(
    "name,value,match",
    [
        (".tag", "wrong revision", "revision"),
        (".cmake.conf", 'set(QT_REPO_MODULE_VERSION "6.11.1")', "version"),
    ],
)
def test_rejects_wrong_source(
    kit_fixture: KitFixture, name: str, value: str, match: str
) -> None:
    write(kit_fixture.inputs.source / name, value)
    with pytest.raises(ValueError, match=match):
        kit_fixture.collect()
    assert not kit_fixture.destination.exists()


def test_rejects_unknown_archive(kit_fixture: KitFixture) -> None:
    write(kit_fixture.inputs.archive, "different archive")
    with pytest.raises(ValueError, match="archive identity"):
        kit_fixture.collect()


@pytest.mark.parametrize("lane", ["order", "patch", "patch_source", "startup"])
def test_rejects_different_patch_chain(kit_fixture: KitFixture, lane: str) -> None:
    patches = cast(list[dict[str, object]], kit_fixture.inputs_record["patches"])
    if lane == "order":
        patches.reverse()
    elif lane == "patch":
        write(kit_fixture.inputs.patch_project / PATCH_NAMES[0], "different patch")
    elif lane == "patch_source":
        patches[0]["source"] = str(kit_fixture.inputs.archive)
    else:
        kit_fixture.runtime.record["patches"] = [
            {"name": name, "sha256": "sha256:" + "0" * 64} for name in PATCH_NAMES
        ]
        kit_fixture.runtime.write()
    kit_fixture.stage_write()
    with pytest.raises(ValueError, match="patch"):
        kit_fixture.collect()
    assert not kit_fixture.destination.exists()
