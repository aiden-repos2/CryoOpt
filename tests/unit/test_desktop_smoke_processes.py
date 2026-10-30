import json
import subprocess
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

import pytest
from tests.unit.test_desktop_replacement import _bundle
from tools.desktop import process_groups, verify_bundle, verify_recovery
from tools.desktop.process_groups import ProcessCleanupError
from tools.desktop.recovery_records import RecoveryRequest


@pytest.fixture(autouse=True)
def posix_process_model(monkeypatch: pytest.MonkeyPatch) -> None:
    """These mock cases assert POSIX startup; Windows has its own unit cases."""
    monkeypatch.setattr(process_groups, "os", SimpleNamespace(name="posix"))


@pytest.mark.parametrize("mode", ("passed", "nonzero", "timeout", "survivor"))
def test_smoke_records_owned_lifecycle_and_never_accepts_forced_cleanup(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, mode: str
) -> None:
    bundle = _bundle(tmp_path / "bundle", b"mock launcher, never executed")
    process = Mock(pid=321)
    process.wait.side_effect = {
        "passed": [0],
        "nonzero": [3],
        "timeout": [subprocess.TimeoutExpired("mock", 180), -15],
        "survivor": [0, 0],
    }[mode]
    create = Mock(return_value=process)
    stop = Mock()
    wait = Mock(side_effect=[False, True] if mode == "survivor" else [True])
    monkeypatch.setattr(subprocess, "Popen", create)
    monkeypatch.setattr(process_groups, "stop_group", stop)
    monkeypatch.setattr(process_groups, "wait_group_exit", wait)

    status = verify_bundle.smoke(bundle, tmp_path / "smoke", tmp_path, "cocoa")

    assert status == {"passed": 0, "nonzero": 3, "timeout": 1, "survivor": 1}[mode]
    assert create.call_args.kwargs["start_new_session"] is True
    assert create.call_args.kwargs["cwd"] == tmp_path
    assert create.call_args.kwargs["env"]["QT_QPA_PLATFORM"] == "cocoa"
    assert stop.call_count == (1 if mode in {"timeout", "survivor"} else 0)
    if stop.called:
        stop.assert_called_once_with(process)
    assert (
        json.loads((tmp_path / "smoke.command.json").read_text())
        == create.call_args.args[0]
    )
    assert json.loads((tmp_path / "smoke.process.json").read_text()) == {"pid": 321}
    result = json.loads((tmp_path / "smoke.result.json").read_text())
    assert result["pid"] == 321 and result["group_exited"] is True
    assert result["timed_out"] == (mode == "timeout")
    assert result["group_exited_without_cleanup"] == (mode in {"passed", "nonzero"})
    assert result["cleanup_attempted"] == (mode in {"timeout", "survivor"})
    assert (
        result["returncode"]
        == {"passed": 0, "nonzero": 3, "timeout": -15, "survivor": 0}[mode]
    )


@pytest.mark.parametrize("denied", (False, True))
def test_unconfirmed_group_propagates_and_records_without_retrying_cleanup(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, denied: bool
) -> None:
    bundle = _bundle(tmp_path / "bundle", b"mock")
    process = Mock(pid=321)
    process.wait.return_value = 0
    error = (
        PermissionError("signal denied")
        if denied
        else RuntimeError("group still alive")
    )
    stop = Mock(side_effect=error)
    monkeypatch.setattr(subprocess, "Popen", Mock(return_value=process))
    monkeypatch.setattr(process_groups, "wait_group_exit", Mock(return_value=False))
    monkeypatch.setattr(process_groups, "stop_group", stop)
    with pytest.raises(PermissionError if denied else ProcessCleanupError):
        verify_bundle.smoke(bundle, tmp_path / "smoke", tmp_path, "offscreen")
    stop.assert_called_once_with(process)
    result = json.loads((tmp_path / "smoke.result.json").read_text())
    assert result["status"] == "failed" and result["group_exited"] is False
    assert result["cleanup_attempted"] is True
    assert str(error) in result["error"]


@pytest.mark.parametrize("phase", ("launch", "group-check"))
def test_permission_failure_is_not_turned_into_a_signal_retry(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, phase: str
) -> None:
    bundle = _bundle(tmp_path / "bundle", b"mock")
    error = PermissionError("exact denied operation")
    process = Mock(pid=321)
    process.wait.return_value = 0
    create = (
        Mock(side_effect=error) if phase == "launch" else Mock(return_value=process)
    )
    stop = Mock()
    monkeypatch.setattr(subprocess, "Popen", create)
    monkeypatch.setattr(process_groups, "wait_group_exit", Mock(side_effect=error))
    monkeypatch.setattr(process_groups, "stop_group", stop)
    with pytest.raises(PermissionError) as caught:
        verify_bundle.smoke(bundle, tmp_path / "smoke", tmp_path, None)
    assert caught.value is error
    stop.assert_not_called()
    result = json.loads((tmp_path / "smoke.result.json").read_text())
    assert result["group_exited"] == (phase == "launch")
    assert result["error"] == "PermissionError: exact denied operation"


def test_recovery_compatibility_exports_share_the_single_group_implementation() -> None:
    assert verify_recovery._stop_group is process_groups.stop_group
    assert verify_recovery._wait_group_exit is process_groups.wait_group_exit


def test_recovery_rejects_clean_leader_exit_with_surviving_helpers(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    request = RecoveryRequest(tmp_path / "case", "valid", "token")
    monkeypatch.setattr(
        verify_recovery,
        "run_owned_process",
        Mock(return_value=process_groups.ProcessExit(321, 86, False, False)),
    )
    with pytest.raises(RuntimeError, match="surviving helpers"):
        verify_recovery.run_phase(
            tmp_path / "CryoOpt",
            request,
            "prepare",
            tmp_path,
            "offscreen",
            tmp_path / "prepare.log",
        )
