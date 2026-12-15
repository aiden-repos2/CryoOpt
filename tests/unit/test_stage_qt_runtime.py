import json
from pathlib import Path

import pytest
from tests.unit._qt_runtime_staging_fixture import make_runtime
from tools.desktop import stage_qt_runtime as staging
from tools.desktop.build_inventory import bundle_inventory, file_hash

from cryoopt.gui.qt_runtime_manifest import PATCH_NAMES


def patches(root: Path) -> tuple[Path, ...]:
    root.mkdir()
    result = tuple(root / name for name in PATCH_NAMES)
    for path in result:
        path.write_bytes(b"explicit test patch\n")
    return result


def test_stage_records_final_copy_without_claiming_runtime_verification(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    fixture = make_runtime(tmp_path / "inputs")
    patch_inputs = patches(tmp_path / "patches")
    destination = tmp_path / "staged"
    before = bundle_inventory(fixture.site)
    calls: list[tuple[Path, tuple[Path, ...]]] = []

    def relocate(root: Path, providers: tuple[Path, ...]) -> list[dict[str, object]]:
        assert (root / "stage-inputs.json").is_file()
        assert not (root / "stage.json").exists()
        assert len(providers) == 5
        calls.append((root, providers))
        providers[0].write_bytes(b"relocated copied test provider")
        return [{"path": str(providers[0].relative_to(root)), "mocked": True}]

    monkeypatch.setattr(staging, "relocate_providers", relocate)
    result = staging.stage_runtime(
        fixture.site,
        fixture.libraries,
        fixture.cocoa,
        fixture.offscreen,
        destination,
        patch_inputs,
    )
    assert result == destination / "stage.json" and len(calls) == 1
    record = json.loads(result.read_text())
    assert record["status"] == "staged_not_runtime_verified"
    assert record["required_qt_version"] == "6.11.2"
    assert record["python_path"] == "python"
    assert record["input_record"]["sha256"] == file_hash(
        destination / "stage-inputs.json"
    )
    assert record["inventory"]["sha256"] == file_hash(destination / "stage-files.json")
    assert json.loads(
        (destination / "stage-files.json").read_text()
    ) == bundle_inventory(destination / "python")
    for relative, digest in record["providers"].items():
        assert file_hash(destination / relative) == digest
    assert bundle_inventory(fixture.site) == before
    assert record["providers"][
        str(calls[0][1][0].relative_to(destination))
    ] != file_hash(fixture.libraries / "QtCore.framework/Versions/A/QtCore")


@pytest.mark.parametrize(
    "failure", ("copy", "relocation", "changed_input", "changed_patch")
)
def test_failed_stage_never_publishes_a_completion_record(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, failure: str
) -> None:
    fixture = make_runtime(tmp_path / "inputs")
    patch_inputs = patches(tmp_path / "patches")
    destination = tmp_path / "partial"

    def copy_failure(*args: object) -> tuple[Path, ...]:
        raise OSError("copy failed")

    def relocate(root: Path, providers: tuple[Path, ...]) -> list[dict[str, object]]:
        if failure == "relocation":
            raise ValueError("relocation failed")
        if failure == "changed_input":
            fixture.cocoa.write_bytes(b"changed source")
        if failure == "changed_patch":
            patch_inputs[0].write_bytes(b"changed patch")
        return []

    if failure == "copy":
        monkeypatch.setattr(staging, "copy_runtime", copy_failure)
    monkeypatch.setattr(staging, "relocate_providers", relocate)
    with pytest.raises((OSError, ValueError)):
        staging.stage_runtime(
            fixture.site,
            fixture.libraries,
            fixture.cocoa,
            fixture.offscreen,
            destination,
            patch_inputs,
        )
    assert (destination / "stage-inputs.json").is_file()
    assert not (destination / "stage-files.json").exists()
    assert not (destination / "stage.json").exists()


def test_stage_rejects_incomplete_patch_chain_before_writing(tmp_path: Path) -> None:
    fixture = make_runtime(tmp_path / "inputs")
    destination = tmp_path / "unused"
    with pytest.raises(ValueError, match="complete ordered"):
        staging.stage_runtime(
            fixture.site,
            fixture.libraries,
            fixture.cocoa,
            fixture.offscreen,
            destination,
            (),
        )
    assert not destination.exists()
