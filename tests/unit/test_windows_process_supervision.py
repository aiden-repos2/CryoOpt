"""Platform-independent checks of Windows ownership and failure decisions."""

from __future__ import annotations

import ctypes as ct
import json
import subprocess
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

import pytest
from tools.desktop import process_groups, windows_job


@pytest.mark.parametrize("mode", ("natural", "timeout", "descendant"))
def test_windows_job_lifetime_uses_its_owned_tree(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, mode: str
) -> None:
    process = Mock(pid=321)
    process.wait.side_effect = (
        [subprocess.TimeoutExpired("test", 1), 1] if mode == "timeout" else [0, 0]
    )
    job = Mock()
    job.empty.side_effect = [True] if mode == "natural" else [False, True, True]
    create = Mock(return_value=process)
    monkeypatch.setattr(process_groups, "os", SimpleNamespace(name="nt"))
    monkeypatch.setattr(process_groups, "WindowsJob", Mock(return_value=job))
    monkeypatch.setattr(subprocess, "Popen", create)
    if mode == "descendant":
        # The leader exited, but the job still owns its helper.
        real_wait = process_groups.wait_group_exit
        calls = 0

        def wait(child: subprocess.Popen[bytes], timeout: float) -> bool:
            nonlocal calls
            calls += 1
            return False if calls == 1 else real_wait(child, timeout)

        monkeypatch.setattr(process_groups, "wait_group_exit", wait)
    result = process_groups.run_owned_process(
        ["test-only.exe"], tmp_path, {}, tmp_path / "child.log", timeout=1
    )
    assert create.call_args.kwargs["creationflags"] == windows_job.CREATE_SUSPENDED
    assert create.call_args.kwargs["start_new_session"] is False
    job.attach_and_resume.assert_called_once_with(process)
    assert result.group_exited_without_cleanup is (mode == "natural")
    assert result.timed_out is (mode == "timeout")
    assert job.terminate.call_count == (mode != "natural")
    job.close.assert_called_once_with()
    assert process not in process_groups._WINDOWS_JOBS
    evidence = json.loads((tmp_path / "child.result.json").read_text())
    assert evidence["group_exited"] is True
    assert evidence["status"] == ("completed" if mode == "natural" else "failed")


def test_assignment_denial_never_runs_the_suspended_child(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    process, job = Mock(pid=321), Mock()
    denial = PermissionError("AssignProcessToJobObject denied")
    job.attach_and_resume.side_effect = denial
    job.empty.return_value = True
    monkeypatch.setattr(process_groups, "os", SimpleNamespace(name="nt"))
    monkeypatch.setattr(process_groups, "WindowsJob", Mock(return_value=job))
    monkeypatch.setattr(subprocess, "Popen", Mock(return_value=process))
    with pytest.raises(PermissionError) as caught:
        process_groups.run_owned_process(
            ["never-started.exe"], tmp_path, {}, tmp_path / "child.log", timeout=1
        )
    assert caught.value is denial
    process.kill.assert_called_once_with()
    job.terminate.assert_not_called()
    job.close.assert_called_once_with()
    assert process not in process_groups._WINDOWS_JOBS
    assert (
        "AssignProcessToJobObject denied"
        in json.loads((tmp_path / "child.result.json").read_text())["error"]
    )


def test_untracked_windows_process_is_never_terminated(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(process_groups, "os", SimpleNamespace(name="nt"))
    process = Mock(pid=123)
    with pytest.raises(process_groups.ProcessCleanupError, match="no owned Windows"):
        process_groups.stop_group(process)
    process.kill.assert_not_called()


@pytest.mark.parametrize("earlier_failure", (False, True))
def test_handle_close_failure_is_recorded_without_masking_launch_denial(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, earlier_failure: bool
) -> None:
    job, process = Mock(), Mock(pid=321)
    job.empty.return_value = True
    process.wait.return_value = 0
    close_error = OSError("CloseHandle failed")
    denial = PermissionError("launch denied")
    job.close.side_effect = close_error
    monkeypatch.setattr(process_groups, "os", SimpleNamespace(name="nt"))
    monkeypatch.setattr(process_groups, "WindowsJob", Mock(return_value=job))
    monkeypatch.setattr(
        subprocess,
        "Popen",
        Mock(side_effect=denial) if earlier_failure else Mock(return_value=process),
    )
    with pytest.raises(PermissionError if earlier_failure else OSError) as caught:
        process_groups.run_owned_process(
            ["test.exe"], tmp_path, {}, tmp_path / "child.log", timeout=1
        )
    assert caught.value is (denial if earlier_failure else close_error)
    record = json.loads((tmp_path / "child.result.json").read_text())
    assert record["status"] == "failed"
    assert record["handle_close_error"] == str(close_error)


def test_windows_api_structures_use_fixed_win32_sizes() -> None:
    assert ct.sizeof(windows_job.Accounting) == 48
    assert ct.sizeof(windows_job.ThreadEntry) == 28


def test_job_assignment_precedes_resuming_only_its_primary_thread(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    events: list[str] = []

    def record(event: str) -> int:
        events.append(event)
        return 1

    kernel = Mock()
    kernel.CreateJobObjectW.return_value = 100
    kernel.OpenProcess.return_value = 200
    kernel.AssignProcessToJobObject.side_effect = lambda *_: record("assign")
    kernel.CreateToolhelp32Snapshot.return_value = 300

    def entry(snapshot: int, pointer: ct.c_void_p) -> int:
        value = ct.cast(pointer, ct.POINTER(windows_job.ThreadEntry)).contents
        value.pid, value.tid = 321, 456
        return 1

    kernel.Thread32First.side_effect = entry
    kernel.OpenThread.return_value = 400
    kernel.ResumeThread.side_effect = lambda *_: record("resume")
    monkeypatch.setattr(windows_job, "_kernel", lambda: kernel)
    job = windows_job.WindowsJob()
    job.attach_and_resume(Mock(pid=321))
    assert events == ["assign", "resume"]
    kernel.OpenProcess.assert_called_once_with(0x0101, False, 321)
    kernel.OpenThread.assert_called_once_with(0x0002, False, 456)
    assert kernel.CloseHandle.call_count == 3
    job.close()
