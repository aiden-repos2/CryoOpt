import json
import shutil
from dataclasses import replace
from pathlib import Path
from typing import cast

import pytest
from tests.unit._qtbase_source_kit_fixture import KitFixture, write
from tests.unit._qtbase_source_kit_fixture import kit_fixture as kit_fixture
from tools.desktop import qtbase_source_kit
from tools.desktop.qtbase_source_kit_stage import raw_providers


@pytest.mark.parametrize(
    "lane",
    [
        "raw",
        "overlay_source",
        "relocation_input",
        "relocation_output",
        "duplicate",
        "providers",
    ],
)
def test_rejects_broken_provider_chain(kit_fixture: KitFixture, lane: str) -> None:
    fixture = kit_fixture
    relative, raw = next(iter(raw_providers(fixture.inputs).items()))
    if lane == "raw":
        write(raw, "different raw bytes")
    elif lane == "overlay_source":
        fixture.overlays()[relative]["source"] = str(fixture.inputs.archive)
    elif lane.startswith("relocation_"):
        fixture.relocations()[0][lane.removeprefix("relocation_") + "_sha256"] = (
            "sha256:" + "0" * 64
        )
    elif lane == "duplicate":
        fixture.relocations()[1] = fixture.relocations()[0].copy()
    else:
        cast(dict[str, object], fixture.stage_record["providers"]).pop(
            f"python/{relative}"
        )
    fixture.stage_write()
    with pytest.raises(ValueError, match=r"provider|relocation"):
        fixture.collect()
    assert not fixture.destination.exists()


@pytest.mark.parametrize(
    "key",
    [
        "CMAKE_HOME_DIRECTORY",
        "QTBASE_SOURCE",
        "CMAKE_PREFIX_PATH",
        "Qt6Gui_DIR",
        "CRYOOPT_COCOA_REPAIR",
    ],
)
def test_rejects_unrelated_build(kit_fixture: KitFixture, key: str) -> None:
    path = kit_fixture.inputs.cocoa_build / "CMakeCache.txt"
    lines = [
        line for line in path.read_text().splitlines() if not line.startswith(key + ":")
    ]
    write(path, "\n".join([*lines, f"{key}:STRING=wrong"]))
    with pytest.raises(ValueError, match="build association"):
        kit_fixture.collect()


@pytest.mark.parametrize(
    "relative",
    [
        "CMakeCache.txt",
        "build.ninja",
        "CMakeFiles/CMakeConfigureLog.yaml",
        "CMakeFiles/4.4.3/CMakeCXXCompiler.cmake",
        "CMakeFiles/4.4.3/CMakeSystem.cmake",
    ],
)
def test_missing_configuration_fails_before_output(
    kit_fixture: KitFixture, relative: str
) -> None:
    (kit_fixture.inputs.upstream_build / relative).unlink()
    with pytest.raises((ValueError, FileNotFoundError)):
        kit_fixture.collect()
    assert not kit_fixture.destination.exists()


@pytest.mark.parametrize(
    "lane", ["existing", "dangling_link", "inside_input", "ancestor", "input_overlap"]
)
def test_rejects_existing_or_overlapping_paths(
    kit_fixture: KitFixture, lane: str
) -> None:
    fixture = kit_fixture
    output = fixture.destination
    inputs = fixture.inputs
    if lane == "existing":
        write(output / "retain.txt", "old evidence")
    elif lane == "dangling_link":
        output.symlink_to("missing")
    elif lane == "inside_input":
        output = inputs.source / "nested output"
    elif lane == "ancestor":
        output = inputs.source.parent
    else:
        inputs = replace(inputs, cocoa_build=inputs.upstream_build)
    with pytest.raises(ValueError, match=r"exists|overlap"):
        qtbase_source_kit.collect_source_kit(inputs, output)
    if lane == "existing":
        assert (output / "retain.txt").read_text() == "old evidence"
    assert not (fixture.destination / "manifest.json").exists()


@pytest.mark.parametrize(
    "lane",
    [
        "copy_error",
        "wrapped_error",
        "input_change",
        "provider_change",
        "output_change",
        "tracking_change",
    ],
)
def test_copy_failures_retain_partial_evidence(
    kit_fixture: KitFixture, monkeypatch: pytest.MonkeyPatch, lane: str
) -> None:
    fixture = kit_fixture
    original_copy = shutil.copy2
    count = 0

    def copy(source: Path, destination: Path) -> Path:
        nonlocal count
        result = original_copy(source, destination)
        count += 1
        if count == 2:
            if lane == "copy_error":
                raise PermissionError("denied synthetic copy")
            if lane == "wrapped_error":
                raise shutil.Error([("source", "destination", "denied")])
            if lane == "input_change":
                write(fixture.inputs.archive, "changed after its copy")
            elif lane == "provider_change":
                write(
                    next(iter(raw_providers(fixture.inputs).values())),
                    "changed raw provider",
                )
            elif lane == "output_change":
                write(
                    next((fixture.destination / "archive").iterdir()), "changed output"
                )
            else:
                fixture.git_status = " M helper.h\0"
        return Path(result)

    monkeypatch.setattr(shutil, "copy2", copy)
    with pytest.raises((ValueError, PermissionError, shutil.Error)):
        fixture.collect()
    assert fixture.destination.is_dir()
    assert (fixture.destination / "collection-inputs.json").is_file()
    assert any((fixture.destination / "archive").iterdir())
    assert not (fixture.destination / "manifest.json").exists()


def test_stage_inventory_and_startup_must_agree(kit_fixture: KitFixture) -> None:
    path = kit_fixture.inputs.stage / "stage-files.json"
    record = json.loads(path.read_text())
    record["bytes"] += 1
    write(path, json.dumps(record))
    kit_fixture.stage_write()
    with pytest.raises(ValueError, match="inventories"):
        kit_fixture.collect()


def test_rejects_alias_inside_tracked_project(kit_fixture: KitFixture) -> None:
    path = kit_fixture.inputs.patch_project / "helper.h"
    path.unlink()
    path.symlink_to("CMakeLists.txt")
    with pytest.raises(ValueError, match="canonical regular"):
        kit_fixture.collect()
    assert not kit_fixture.destination.exists()
