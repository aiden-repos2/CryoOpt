import json
import shutil
import sys
import tempfile
from pathlib import Path
from unittest.mock import Mock

import pytest
from tests.unit._desktop_workspace_fixture import LAUNCHER
from tests.unit.test_desktop_replacement import _bundle, _record
from tools.desktop import verify_bundle, verify_recovery
from tools.desktop.build_inventory import bundle_inventory
from tools.desktop.process_groups import ProcessCleanupError

from cryoopt.application.analyze_project import analyze_project_bytes
from cryoopt.contracts.run import AnalysisRun


def _workspace(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    workspace = tmp_path / "owned"
    workspace.mkdir()
    monkeypatch.setattr(tempfile, "mkdtemp", Mock(return_value=str(workspace)))
    return workspace


def _arguments(current: Path, previous: Path, output: Path) -> list[str]:
    return [
        "verify",
        "--bundle",
        str(current),
        "--upgrade-from",
        str(previous),
        "--output",
        str(output),
    ]


@pytest.mark.parametrize("verifier", ("replacement", "recovery"))
@pytest.mark.parametrize("denied", (False, True))
def test_unsafe_group_keeps_workspace_without_next_launch_or_file_mutation(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, verifier: str, denied: bool
) -> None:
    current = _bundle(tmp_path / "current", b"new original")
    previous = _bundle(tmp_path / "previous", b"old original")
    workspace = _workspace(tmp_path, monkeypatch)
    output = tmp_path / "evidence"
    error = (
        PermissionError("signal denied")
        if denied
        else ProcessCleanupError("group unconfirmed")
    )
    child = Mock(side_effect=error)
    copy = Mock(wraps=shutil.copytree)
    rename, remove = Mock(), Mock()
    monkeypatch.setattr(shutil, "copytree", copy)
    monkeypatch.setattr(Path, "rename", rename)
    monkeypatch.setattr(shutil, "rmtree", remove)
    if verifier == "replacement":
        monkeypatch.setattr(verify_bundle, "smoke", child)
        monkeypatch.setattr(sys, "argv", _arguments(current, previous, output))
        status = verify_bundle.main()
    else:
        monkeypatch.setattr(verify_recovery, "run_phase", child)
        status = verify_recovery.main(
            ["--bundle", str(current), "--output", str(output)]
        )
    assert status == 1
    child.assert_called_once()
    assert copy.call_count == 1
    rename.assert_not_called()
    remove.assert_not_called()
    report = json.loads((output / "verification.json").read_text())
    assert report["status"] == "failed" and str(error) in report["error"]
    assert report["workspace_retained"] is True
    assert report["temporary_install_cleaned"] is False
    assert report.get("removed_from_install_path") is not True
    assert Path(report["workspace"]) == workspace
    assert json.loads((output / "workspace.json").read_text())["workspace"] == str(
        workspace
    )
    assert workspace.is_dir() and (workspace / current.name).is_dir()
    assert (current / LAUNCHER).read_bytes() == b"new original"
    assert (previous / LAUNCHER).read_bytes() == b"old original"
    assert report["original_bundle_unchanged"] is True


@pytest.mark.parametrize("wrapped", (False, True))
def test_copy_permission_failure_preserves_partial_copy_without_launching(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    wrapped: bool,
) -> None:
    current = _bundle(tmp_path / "current", b"new original")
    previous = _bundle(tmp_path / "previous", b"old original")
    workspace = _workspace(tmp_path, monkeypatch)
    output = tmp_path / "evidence"
    child, remove = Mock(), Mock()

    def denied_copy(source: Path, destination: Path, *, symlinks: bool) -> Path:
        destination.mkdir()
        (destination / "partial").write_bytes(b"retained partial diagnostic copy")
        if wrapped:
            raise shutil.Error([(str(source), str(destination), "copy denied")])
        raise PermissionError("copy denied")

    monkeypatch.setattr(shutil, "copytree", denied_copy)
    monkeypatch.setattr(shutil, "rmtree", remove)
    monkeypatch.setattr(verify_bundle, "smoke", child)
    monkeypatch.setattr(sys, "argv", _arguments(current, previous, output))
    assert verify_bundle.main() == 1
    child.assert_not_called()
    remove.assert_not_called()
    assert (workspace / current.name / "partial").is_file()
    report = json.loads((output / "verification.json").read_text())
    assert report["workspace_retained"] and not report["temporary_install_cleaned"]
    assert "copy denied" in report["error"]


@pytest.fixture
def result(reference_bytes: bytes) -> AnalysisRun:
    value = analyze_project_bytes(reference_bytes)
    assert isinstance(value, AnalysisRun)
    return value


@pytest.mark.parametrize("changed", ("current", "previous", "old-run"))
def test_final_preservation_checks_original_bundles_and_old_run_bytes(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, result: AnalysisRun, changed: str
) -> None:
    current = _bundle(tmp_path / "current", b"new original")
    previous = _bundle(tmp_path / "previous", b"old original")
    _workspace(tmp_path, monkeypatch)
    output = tmp_path / "evidence"

    def smoke(
        bundle: Path,
        destination: Path,
        workspace: Path,
        platform: str | None,
        *,
        project: Path | None = None,
    ) -> int:
        _record(destination, result, project)
        if project is not None:
            if changed == "old-run":
                prior = output / "before-upgrade/analysis-run.json"
                prior.write_bytes(prior.read_bytes() + b" \n")
            else:
                original = current if changed == "current" else previous
                (original / LAUNCHER).write_bytes(b"changed during fake child")
        return 0

    monkeypatch.setattr(verify_bundle, "smoke", smoke)
    monkeypatch.setattr(sys, "argv", _arguments(current, previous, output))
    assert verify_bundle.main() == 1
    report = json.loads((output / "verification.json").read_text())
    field = {
        "current": "original_bundle_unchanged",
        "previous": "previous_bundle_unchanged",
        "old-run": "previous_run_unchanged",
    }[changed]
    assert report[field] is False
    assert report["status"] == "failed" and "changed" in report["error"]
    assert report["temporary_install_cleaned"] is False
    assert report["workspace_retained"] is True


@pytest.mark.parametrize("operation", ("rollback", "remove"))
def test_denied_installation_rename_never_falls_through_to_recursive_cleanup(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, result: AnalysisRun, operation: str
) -> None:
    current = _bundle(tmp_path / "current", b"new original")
    previous = _bundle(tmp_path / "previous", b"old original")
    workspace = _workspace(tmp_path, monkeypatch)
    output = tmp_path / "evidence"
    calls: list[Path] = []

    def smoke(
        bundle: Path,
        destination: Path,
        workspace: Path,
        platform: str | None,
        *,
        project: Path | None = None,
    ) -> int:
        calls.append(destination)
        _record(destination, result, project)
        return 0

    rename, remove = Mock(side_effect=PermissionError("rename denied")), Mock()
    monkeypatch.setattr(Path, "rename", rename)
    monkeypatch.setattr(shutil, "rmtree", remove)
    monkeypatch.setattr(verify_bundle, "smoke", smoke)
    arguments = (
        _arguments(current, previous, output)
        if operation == "rollback"
        else ["verify", "--bundle", str(current), "--output", str(output)]
    )
    monkeypatch.setattr(sys, "argv", arguments)
    assert verify_bundle.main() == 1
    assert len(calls) == 1
    assert rename.call_count == 1
    remove.assert_not_called()
    report = json.loads((output / "verification.json").read_text())
    assert report["workspace_retained"] is True and workspace.is_dir()
    assert report["temporary_install_cleaned"] is False
    assert "rename denied" in report["error"]


@pytest.mark.parametrize("operation", ("preservation", "cleanup"))
def test_late_permission_failure_retains_workspace_and_terminal_report(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, result: AnalysisRun, operation: str
) -> None:
    current = _bundle(tmp_path / "current", b"original")
    workspace = _workspace(tmp_path, monkeypatch)
    output = tmp_path / "evidence"
    inventory = bundle_inventory
    original_reads = 0

    def checked(path: Path) -> dict[str, object]:
        nonlocal original_reads
        if path == current:
            original_reads += 1
            if original_reads == 2 and operation == "preservation":
                raise PermissionError("preservation denied")
        return inventory(path)

    def smoke(
        bundle: Path,
        destination: Path,
        workspace: Path,
        platform: str | None,
        *,
        project: Path | None = None,
    ) -> int:
        _record(destination, result, project)
        return 0

    remove = Mock(side_effect=PermissionError("cleanup denied"))
    monkeypatch.setattr(shutil, "rmtree", remove)
    monkeypatch.setattr(verify_bundle, "bundle_inventory", checked)
    monkeypatch.setattr(verify_bundle, "smoke", smoke)
    monkeypatch.setattr(
        sys, "argv", ["verify", "--bundle", str(current), "--output", str(output)]
    )
    assert verify_bundle.main() == 1
    report = json.loads((output / "verification.json").read_text())
    assert report["workspace_retained"] is True and workspace.is_dir()
    assert report["temporary_install_cleaned"] is False
    assert operation + " denied" in report["error"]
    assert remove.call_count == (1 if operation == "cleanup" else 0)
    kept = current.name + (".removed" if operation == "cleanup" else "")
    assert (workspace / kept / LAUNCHER).read_bytes() == b"original"
