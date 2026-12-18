import json
import shutil
import subprocess
from pathlib import Path
from types import SimpleNamespace
from typing import Literal
from unittest.mock import Mock

import pytest
from tests.unit._desktop_workspace_fixture import LAUNCHER
from tests.unit._desktop_workspace_fixture import owned_workspace as owned_workspace
from tests.unit._recovery_fixture import prepared, recovered
from tools.desktop import process_groups, verify_recovery
from tools.desktop.recovery_records import ABRUPT_EXIT, RecoveryRequest, read_object
from tools.desktop.verify_recovery import PhaseExit


def _bundle(directory: Path) -> Path:
    directory.mkdir()
    (directory / LAUNCHER).write_bytes(b"not executed by unit tests")
    (directory / LAUNCHER).chmod(0o700)
    return directory


@pytest.mark.parametrize(
    "failure",
    [
        None,
        "unexpected-exit",
        "timeout",
        "missing-ready",
        "wrong-ready-pid",
        "corrupt-copy",
        "source-changed",
        "installed-changed",
        "wrong-recover-pid",
        "missing-recovered",
        "saved-file-changed",
        "original-bundle-changed",
    ],
)
def test_two_process_verification_rejects_false_evidence_and_preserves_files(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, failure: str | None
) -> None:
    bundle = _bundle(tmp_path / "bundle")
    output = tmp_path / "checks"
    calls: list[tuple[str, str]] = []

    def run(
        executable: Path,
        request: RecoveryRequest,
        phase: Literal["prepare", "recover"],
        workspace: Path,
        platform: str | None,
        log: Path,
    ) -> PhaseExit:
        assert executable.is_relative_to(workspace)
        assert not executable.is_relative_to(bundle)
        calls.append((request.case, phase))
        log.write_text("simulated child result; no app was launched\n")
        if phase == "prepare":
            before = prepared(request, pid=101)
            marker = request.directory / "prepared.json"
            if failure == "missing-ready":
                marker.unlink()
            elif failure == "wrong-ready-pid":
                before["pid"] = 999
                marker.write_text(json.dumps(before))
            elif failure == "corrupt-copy":
                Path(str(before["recovery_path"])).write_bytes(b"{broken")
            elif failure == "source-changed":
                request.project.write_bytes(b"changed by simulated child")
            elif failure == "installed-changed":
                executable.write_bytes(b"changed installed child")
            elif failure == "original-bundle-changed":
                (bundle / LAUNCHER).write_bytes(b"changed original")
            return PhaseExit(
                101,
                0 if failure == "unexpected-exit" else ABRUPT_EXIT,
                failure == "timeout",
            )
        before = read_object(request.directory / "prepared.json")
        recovered(request, before, pid=999 if failure == "wrong-recover-pid" else 102)
        if failure == "missing-recovered":
            (request.directory / "recovered.json").unlink()
        elif failure == "saved-file-changed":
            request.destination.write_bytes(b"changed save")
        return PhaseExit(102, 0)

    monkeypatch.setattr(verify_recovery, "run_phase", run)
    status = verify_recovery.main(["--bundle", str(bundle), "--output", str(output)])
    result = read_object(output / "verification.json")
    assert status == (0 if failure is None else 1)
    assert result["status"] == ("passed" if failure is None else "failed")
    assert result["temporary_install_cleaned"] == (failure is None)
    assert result["workspace_retained"] == (failure is not None)
    assert (output / "valid-prepare.log").is_file()
    if failure is None:
        assert calls == [
            ("valid", "prepare"),
            ("valid", "recover"),
            ("invalid-text", "prepare"),
            ("invalid-text", "recover"),
        ]
        assert result["original_projects_unchanged"] is True
        assert result["installed_copy_unchanged"] is True
        assert (output / "valid/saved-project.json").is_file()
        assert (output / "invalid-text/saved.cryodraft").is_file()
    elif failure in {
        "unexpected-exit",
        "timeout",
        "missing-ready",
        "wrong-ready-pid",
        "corrupt-copy",
        "source-changed",
        "installed-changed",
    }:
        assert calls == [("valid", "prepare")]
    if failure != "original-bundle-changed":
        assert (bundle / LAUNCHER).read_bytes() == b"not executed by unit tests"
    if failure != "source-changed":
        assert result["original_projects_unchanged"] is True


def test_altered_initial_install_is_rejected_before_any_child(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    bundle = _bundle(tmp_path / "bundle")
    output = tmp_path / "check"
    copy = shutil.copytree

    def changed(source: Path, destination: Path, *, symlinks: bool) -> Path:
        result = copy(source, destination, symlinks=symlinks)
        (destination / LAUNCHER).write_bytes(b"bad copy")
        return result

    child = Mock()
    monkeypatch.setattr(shutil, "copytree", changed)
    monkeypatch.setattr(verify_recovery, "run_phase", child)
    assert verify_recovery.main(["--bundle", str(bundle), "--output", str(output)]) == 1
    child.assert_not_called()
    report = read_object(output / "verification.json")
    assert report["temporary_install_cleaned"] is False
    assert report["workspace_retained"] is True
    assert report["original_bundle_unchanged"] is True
    assert (bundle / LAUNCHER).read_bytes() == b"not executed by unit tests"


@pytest.mark.parametrize("symlink", (False, True))
def test_existing_or_symlink_outputs_are_not_overwritten(
    tmp_path: Path, symlink: bool
) -> None:
    bundle = _bundle(tmp_path / "bundle")
    target = tmp_path / "prior"
    target.mkdir()
    (target / "evidence").write_bytes(b"keep")
    output = target
    if symlink:
        output = tmp_path / "link"
        output.symlink_to(target, target_is_directory=True)
    with pytest.raises((FileExistsError, SystemExit)):
        verify_recovery.main(["--bundle", str(bundle), "--output", str(output)])
    assert (target / "evidence").read_bytes() == b"keep"


@pytest.mark.parametrize("timeout", (False, True))
def test_phase_command_and_timeout_only_manage_the_owned_child(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, timeout: bool
) -> None:
    monkeypatch.setattr(process_groups, "os", SimpleNamespace(name="posix"))
    request = RecoveryRequest(tmp_path / "case", "valid", "token")
    process = Mock()
    process.pid = 321
    process.wait.side_effect = (
        [subprocess.TimeoutExpired("test", 0.1), -15] if timeout else [ABRUPT_EXIT]
    )
    create = Mock(return_value=process)
    stop = Mock()
    monkeypatch.setattr(subprocess, "Popen", create)
    monkeypatch.setattr(process_groups, "stop_group", stop)
    monkeypatch.setattr(process_groups, "wait_group_exit", Mock(return_value=True))
    outcome = verify_recovery.run_phase(
        tmp_path / LAUNCHER,
        request,
        "prepare",
        tmp_path,
        "offscreen",
        tmp_path / "child.log",
        timeout=0.1,
    )
    assert outcome == PhaseExit(
        321, -15 if timeout else ABRUPT_EXIT, timeout, not timeout
    )
    assert create.call_args.kwargs["start_new_session"] is True
    assert create.call_args.kwargs["env"]["QT_QPA_PLATFORM"] == "offscreen"
    assert create.call_args.args[0][-2:] == ["--token", "token"]
    assert all(call.args == (process,) for call in stop.call_args_list)
    assert stop.call_count == (1 if timeout else 0)
