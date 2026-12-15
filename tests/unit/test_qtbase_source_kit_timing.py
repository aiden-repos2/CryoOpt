from pathlib import Path

import pytest
from tests.unit._qtbase_source_kit_fixture import KitFixture, write
from tests.unit._qtbase_source_kit_fixture import kit_fixture as kit_fixture
from tools.desktop import qtbase_source_kit as collector
from tools.desktop.build_inventory import write_json
from tools.desktop.qtbase_source_kit_builds import build_files, source_files
from tools.desktop.qtbase_source_kit_records import FileSnapshot, SourceKitInputs
from tools.desktop.qtbase_source_kit_stage import verify_stage


def test_pins_source_identity_before_second_validation(
    kit_fixture: KitFixture, monkeypatch: pytest.MonkeyPatch
) -> None:
    calls = 0

    def sources(inputs: SourceKitInputs) -> list[Path]:
        nonlocal calls
        result = source_files(inputs)
        calls += 1
        if calls == 1:
            write(inputs.source / ".tag", "different source revision")
        return result

    monkeypatch.setattr(collector, "source_files", sources)
    with pytest.raises(ValueError, match="revision"):
        kit_fixture.collect()
    assert not kit_fixture.destination.exists()


def test_changed_cache_between_parsing_and_snapshot_cannot_pass(
    kit_fixture: KitFixture, monkeypatch: pytest.MonkeyPatch
) -> None:
    calls = 0

    def builds(
        inputs: SourceKitInputs, *, cocoa: bool
    ) -> tuple[list[Path], dict[str, str]]:
        nonlocal calls
        result = build_files(inputs, cocoa=cocoa)
        calls += 1
        if calls == 1:
            path = inputs.upstream_build / "CMakeCache.txt"
            write(path, path.read_text() + "\nNEW_OPTION:STRING=changed")
        return result

    monkeypatch.setattr(collector, "build_files", builds)
    with pytest.raises(ValueError, match="configuration changed"):
        kit_fixture.collect()
    assert not kit_fixture.destination.exists()


@pytest.mark.parametrize("lane", ["stage", "source", "patch"])
def test_pins_validation_inputs_before_associating_providers(
    kit_fixture: KitFixture, monkeypatch: pytest.MonkeyPatch, lane: str
) -> None:
    def stage(
        inputs: SourceKitInputs,
    ) -> tuple[list[dict[str, object]], list[FileSnapshot], list[dict[str, object]]]:
        result = verify_stage(inputs)
        if lane == "stage":
            # This changes bytes without making the staging JSON malformed.
            path = inputs.stage / "stage.json"
        elif lane == "source":
            path = inputs.source / ".cmake.conf"
        else:
            path = next(inputs.patch_project.glob("*.patch"))
        write(path, path.read_text() + "\n")
        return result

    monkeypatch.setattr(collector, "verify_stage", stage)
    with pytest.raises(ValueError, match="copy differs"):
        kit_fixture.collect()
    assert (kit_fixture.destination / "collection-inputs.json").is_file()
    assert not (kit_fixture.destination / "manifest.json").exists()


def test_failed_manifest_write_does_not_publish_success(
    kit_fixture: KitFixture, monkeypatch: pytest.MonkeyPatch
) -> None:
    def records(path: Path, payload: object) -> None:
        if path.name == "manifest.pending.json":
            write(path, '{"partial":')
            raise PermissionError("denied completing the synthetic record")
        write_json(path, payload)

    monkeypatch.setattr(collector, "write_json", records)
    with pytest.raises(PermissionError, match="denied completing"):
        kit_fixture.collect()
    assert (kit_fixture.destination / "collection-inputs.json").is_file()
    assert (kit_fixture.destination / "manifest.pending.json").is_file()
    assert not (kit_fixture.destination / "manifest.json").exists()
