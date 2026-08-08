"""Source-notice preparation binds a packaging selection, not build lineage."""

import json
from pathlib import Path
from unittest.mock import Mock

import pytest
from tests.unit._qtbase_bundle_fixture import selected_runtime, source_tree
from tools.desktop import qtbase_bundle_notices as notices
from tools.desktop.qtbase_bundle_snapshot import digest, snapshot
from tools.desktop.qtbase_notices import collect_qtbase_notices


def test_preparation_preserves_bytes_and_associates_verified_runtime(
    tmp_path: Path,
) -> None:
    output = tmp_path / "build"
    context = selected_runtime(output)
    source = source_tree(tmp_path / "source")
    result = notices.prepare_qtbase_notices(source, output, context)
    assert result is not None and result.root == output / "qtbase-notices"
    assert not (output / "notices").exists()
    payloads = snapshot(result.root, result.files)
    record = json.loads(payloads["association.json"])
    inventory = json.loads(payloads["inventory.json"])
    assert result.record_path.read_bytes() == payloads["association.json"]
    assert result.record_sha256 == digest(payloads["association.json"])
    assert record["scope"] == "source_attribution_packaging_association"
    assert record["status"] == "supplied" and record["qt_version"] == "6.11.2"
    assert record["inventory"]["sha256"] == digest(payloads["inventory.json"])
    assert record["runtime"]["original_manifest"]["sha256"] == (
        context.original_manifest_sha256
    )
    assert record["runtime"]["build_manifest"]["path"] == str(context.manifest_path)
    assert record["runtime"]["runtime_inventory"]["sha256"] == (
        context.manifest.inventory.sha256
    )
    assert "not compiled-source lineage" in record["limitations"][0]
    for name, item in inventory["files"].items():
        assert payloads[name] == Path(item["source_path"]).read_bytes()
    assert payloads["source/LICENSES/MIT.txt"] == b"Notice exact bytes\r\n"


def test_partial_status_and_warnings_are_preserved(tmp_path: Path) -> None:
    output = tmp_path / "build"
    context = selected_runtime(output)
    source = source_tree(tmp_path / "source")
    (source / "qt_attribution.json").write_bytes(
        b'{"Id":"a","Name":"A","License":"MIT","LicenseId":"MIT",'
        b'"Comment":"first","Comment":"second"}'
    )
    result = notices.prepare_qtbase_notices(source, output, context)
    assert result is not None
    inventory = json.loads((result.root / "inventory.json").read_bytes())
    assert inventory["status"] == "partial" and inventory["warnings"]
    assert json.loads(result.record_path.read_bytes())["collection_status"] == "partial"


def test_omitted_source_records_only_not_supplied(tmp_path: Path) -> None:
    output = tmp_path / "build"
    context = selected_runtime(output)
    assert notices.prepare_qtbase_notices(None, output, context) is None
    assert json.loads((output / "qtbase-notices.json").read_bytes()) == {
        "schema_version": 1,
        "status": "not_supplied",
        "source": None,
    }
    assert not (output / "qtbase-notices").exists()
    notices.add_qtbase_notices(tmp_path / "not-a-bundle", None)
    notices.verify_qtbase_notices(tmp_path / "not-a-bundle", None)


@pytest.mark.parametrize("name", ["qtbase-notices", "qtbase-notices.json"])
@pytest.mark.parametrize("kind", ["file", "directory", "link"])
def test_existing_outputs_are_preserved_before_collection(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, name: str, kind: str
) -> None:
    output = tmp_path / "build"
    context = selected_runtime(output)
    path = output / name
    if kind == "file":
        path.write_bytes(b"keep")
    elif kind == "directory":
        path.mkdir()
    else:
        path.symlink_to("absent")
    collector = Mock()
    monkeypatch.setattr(notices, "collect_qtbase_notices", collector)
    with pytest.raises(FileExistsError):
        notices.prepare_qtbase_notices(tmp_path / "source", output, context)
    collector.assert_not_called()
    assert path.is_symlink() if kind == "link" else path.exists()
    if kind == "file":
        assert path.read_bytes() == b"keep"


def test_wrong_version_retains_diagnostic_collection_without_association(
    tmp_path: Path,
) -> None:
    output = tmp_path / "build"
    context = selected_runtime(output)
    source = source_tree(tmp_path / "source")
    (source / ".cmake.conf").write_text('set(QT_REPO_MODULE_VERSION "6.10.0")')
    with pytest.raises(ValueError, match="version differs"):
        notices.prepare_qtbase_notices(source, output, context)
    assert (output / "qtbase-notices/inventory.json").is_file()
    assert not (output / "qtbase-notices.json").exists()


@pytest.mark.parametrize("which", ["original", "copy", "inventory"])
def test_runtime_record_mismatch_fails_before_collection(
    tmp_path: Path, which: str
) -> None:
    output = tmp_path / "build"
    context = selected_runtime(output)
    paths = {
        "original": context.original_manifest_path,
        "copy": context.manifest_path,
        "inventory": context.manifest.inventory.path,
    }
    paths[which].write_bytes(b"changed")
    with pytest.raises(ValueError, match="runtime record changed"):
        notices.prepare_qtbase_notices(tmp_path / "unused", output, context)
    assert not (output / "qtbase-notices").exists()


@pytest.mark.parametrize("kind", ["returned", "payload", "extra", "runtime"])
def test_collection_mismatch_never_attests_inputs(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, kind: str
) -> None:
    output = tmp_path / "build"
    context = selected_runtime(output)
    source = source_tree(tmp_path / "source")

    def changed(source: Path, destination: Path) -> dict[str, object]:
        inventory = collect_qtbase_notices(source, destination)
        if kind == "returned":
            inventory["entry_count"] = 999
        elif kind == "payload":
            (destination / "source/LICENSES/MIT.txt").write_bytes(b"changed")
        elif kind == "extra":
            (destination / "extra.txt").write_bytes(b"unrecorded")
        else:
            context.manifest_path.write_bytes(b"changed")
        return inventory

    monkeypatch.setattr(notices, "collect_qtbase_notices", changed)
    with pytest.raises(ValueError):
        notices.prepare_qtbase_notices(source, output, context)
    assert not (output / "qtbase-notices.json").exists()
    assert not (output / "qtbase-notices/association.json").exists()


def test_collector_permission_failure_propagates(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    output = tmp_path / "build"
    context = selected_runtime(output)
    error = PermissionError("owner approval required")
    monkeypatch.setattr(notices, "collect_qtbase_notices", Mock(side_effect=error))
    with pytest.raises(PermissionError) as caught:
        notices.prepare_qtbase_notices(tmp_path / "source", output, context)
    assert caught.value is error
    assert not (output / "qtbase-notices.json").exists()


@pytest.mark.parametrize("kind", ["bad-path", "size", "hash", "count"])
def test_inventory_payload_records_are_checked(tmp_path: Path, kind: str) -> None:
    from tools.desktop.qtbase_bundle_snapshot import inventory_files

    record: dict[str, object] = {"bytes": 1, "sha256": digest(b"x")}
    inventory: dict[str, object] = {"files": {"source/LICENSE": record}}
    if kind == "bad-path":
        inventory["files"] = {"source/../outside": record}
    elif kind == "size":
        record["bytes"] = True
    elif kind == "hash":
        record["sha256"] = "bad"
    else:
        inventory["files"] = {}
    with pytest.raises(ValueError):
        inventory_files(inventory)
