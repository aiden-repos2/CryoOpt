"""Snapshot limits and filesystem errors remain explicit packaging failures."""

from pathlib import Path
from typing import Any

import pytest
from tests.unit._qtbase_bundle_fixture import bundle_tree, selected_runtime, source_tree
from tools.desktop import qtbase_bundle_notices as notices
from tools.desktop import qtbase_bundle_snapshot as checked


@pytest.mark.parametrize("fault", ["count", "total", "per-file"])
def test_inventory_limits(fault: str, monkeypatch: pytest.MonkeyPatch) -> None:
    files: dict[str, object] = {
        name: {"bytes": 2, "sha256": checked.digest(b"xx")}
        for name in ("source/a", "source/b")
    }
    if fault == "count":
        monkeypatch.setattr(checked, "FILE_LIMIT", 1)
    elif fault == "total":
        monkeypatch.setattr(checked, "TOTAL_LIMIT", 3)
    else:
        monkeypatch.setattr(checked, "TEXT_LIMIT", 1)
    with pytest.raises(ValueError):
        checked.inventory_files({"files": files})


def test_reads_stop_at_the_byte_limit(tmp_path: Path) -> None:
    path = tmp_path / "notice"
    path.write_bytes(b"12345")
    assert checked.read_payload(path, 5) == b"12345"
    with pytest.raises(ValueError, match="byte limit"):
        checked.read_payload(path, 4)


def test_directory_is_not_a_payload(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="regular files"):
        checked.read_payload(tmp_path, 5)


def test_scan_limit_is_bounded(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    (tmp_path / "notice").write_bytes(b"x")
    monkeypatch.setattr(checked, "FILE_LIMIT", 0)
    with pytest.raises(ValueError, match="scan exceeds"):
        checked.snapshot(tmp_path, (("notice", checked.digest(b"x"), 1),))


def test_scan_permission_error_propagates(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    error = PermissionError("scan denied")

    def denied(*args: Any, **kwargs: Any) -> Any:
        kwargs["onerror"](error)

    monkeypatch.setattr("tools.desktop.qtbase_bundle_snapshot.os.walk", denied)
    with pytest.raises(PermissionError) as caught:
        checked.snapshot(tmp_path, ())
    assert caught.value is error


def test_copy_write_permission_error_preserves_partial_output(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    output = tmp_path / "build"
    context = selected_runtime(output)
    supplement = notices.prepare_qtbase_notices(
        source_tree(tmp_path / "source"), output, context
    )
    assert supplement is not None
    bundle = bundle_tree(tmp_path / "CryoOpt.app")
    target = bundle / "Contents/Resources/cryoopt-notices/qtbase"
    original = Path.open
    error = PermissionError("copy denied")

    def denied(path: Path, *args: Any, **kwargs: Any) -> Any:
        if path == target / "source/LICENSES/MIT.txt":
            raise error
        return original(path, *args, **kwargs)

    monkeypatch.setattr(Path, "open", denied)
    with pytest.raises(PermissionError) as caught:
        notices.add_qtbase_notices(bundle, supplement)
    assert caught.value is error
    assert target.is_dir() and supplement.root.is_dir()
    assert (target.parent / "existing.txt").read_bytes() == b"keep"


def test_association_write_permission_error_is_not_swallowed(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    output = tmp_path / "build"
    context = selected_runtime(output)
    source = source_tree(tmp_path / "source")
    original = Path.open
    error = PermissionError("record denied")

    def denied(path: Path, *args: Any, **kwargs: Any) -> Any:
        if path == output / "qtbase-notices.json":
            raise error
        return original(path, *args, **kwargs)

    monkeypatch.setattr(Path, "open", denied)
    with pytest.raises(PermissionError) as caught:
        notices.prepare_qtbase_notices(source, output, context)
    assert caught.value is error
    assert (output / "qtbase-notices/association.json").is_file()
    assert not (output / "qtbase-notices.json").exists()
