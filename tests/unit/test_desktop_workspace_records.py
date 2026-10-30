import json
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

import pytest
from tools.desktop import process_groups, verification_workspace, verify_bundle
from tools.desktop.build_inventory import write_json


def test_workspace_record_denial_retains_location_and_terminal_error(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    workspace = tmp_path / "owned"
    workspace.mkdir()
    output = tmp_path / "output"
    output.mkdir()
    error = PermissionError("workspace record denied")

    def record(path: Path, value: object) -> None:
        if path.name == "workspace.json":
            raise error
        write_json(path, value)

    remove = Mock()
    monkeypatch.setattr(tempfile, "mkdtemp", Mock(return_value=str(workspace)))
    monkeypatch.setattr(shutil, "rmtree", remove)
    monkeypatch.setattr(verification_workspace, "write_json", record)
    with pytest.raises(PermissionError) as caught:
        verification_workspace.create_workspace(output, "test-", {"status": "failed"})
    assert caught.value is error
    remove.assert_not_called()
    assert workspace.is_dir()
    report = json.loads((output / "verification.json").read_text())
    assert report["workspace"] == str(workspace)
    assert report["workspace_retained"] is True
    assert report["temporary_install_cleaned"] is False


def test_recording_failure_does_not_mask_a_denied_launch(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    error = PermissionError("launch denied")

    def record(path: Path, value: object) -> None:
        if path.name.endswith("result.json"):
            raise PermissionError("terminal record denied")
        write_json(path, value)

    create = Mock(side_effect=error)
    monkeypatch.setattr(subprocess, "Popen", create)
    monkeypatch.setattr(process_groups, "write_json", record)
    with pytest.raises(PermissionError) as caught:
        process_groups.run_owned_process(
            ["never-executed"], tmp_path, {}, tmp_path / "child.log", timeout=1
        )
    assert caught.value is error
    assert any("terminal record denied" in note for note in caught.value.__notes__)


@pytest.mark.parametrize("status", ("failed", "running"))
def test_only_a_verified_success_allows_installation_cleanup(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, status: str
) -> None:
    workspace = tmp_path / "owned"
    installed = workspace / "CryoOpt.app"
    installed.mkdir(parents=True)
    report: dict[str, object] = {
        "status": status,
        "workspace_retained": False,
        "temporary_install_cleaned": False,
    }
    rename, remove = Mock(), Mock()
    monkeypatch.setattr(Path, "rename", rename)
    monkeypatch.setattr(shutil, "rmtree", remove)
    verification_workspace.finish_workspace(workspace, report, installed=installed)
    rename.assert_not_called()
    remove.assert_not_called()
    assert report["workspace_retained"] is True
    assert report["temporary_install_cleaned"] is False and installed.is_dir()


def test_unsupported_process_host_rejects_before_any_write_or_launch(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    create, record = Mock(), Mock()
    monkeypatch.setattr(process_groups, "os", SimpleNamespace(name="unsupported"))
    monkeypatch.setattr(subprocess, "Popen", create)
    monkeypatch.setattr(process_groups, "write_json", record)
    with pytest.raises(RuntimeError, match="requires POSIX"):
        process_groups.run_owned_process(
            ["never-executed"], tmp_path, {}, tmp_path / "child.log", timeout=1
        )
    create.assert_not_called()
    record.assert_not_called()
    assert list(tmp_path.iterdir()) == []


def test_bundle_cli_rejects_unsupported_host_before_creating_installation(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    create, inspect = Mock(), Mock()
    monkeypatch.setattr(verify_bundle, "os", SimpleNamespace(name="unsupported"))
    monkeypatch.setattr(verify_bundle, "create_workspace", create)
    monkeypatch.setattr(verify_bundle, "bundle_inventory", inspect)
    monkeypatch.setattr(
        sys,
        "argv",
        [
            "verify",
            "--bundle",
            str(tmp_path / "app"),
            "--output",
            str(tmp_path / "output"),
        ],
    )
    with pytest.raises(SystemExit) as caught:
        verify_bundle.main()
    assert caught.value.code == 2
    create.assert_not_called()
    inspect.assert_not_called()
    assert list(tmp_path.iterdir()) == []
