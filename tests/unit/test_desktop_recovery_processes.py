import os
import signal
import time
from unittest.mock import Mock, call

import pytest
from tools.desktop import process_groups, verify_recovery

pytestmark = pytest.mark.skipif(os.name != "posix", reason="tests POSIX group signals")


def test_exited_leader_does_not_skip_descendant_escalation(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    process = Mock(pid=321)
    process.poll.return_value = 86
    kill = Mock()
    wait = Mock(side_effect=[False, False, True])
    monkeypatch.setattr(os, "killpg", kill)
    monkeypatch.setattr(process_groups, "wait_group_exit", wait)
    verify_recovery._stop_group(process)
    assert kill.call_args_list == [call(321, signal.SIGTERM), call(321, signal.SIGKILL)]
    assert wait.call_args_list == [
        call(process, timeout=0),
        call(process, timeout=5),
        call(process, timeout=5),
    ]


def test_remaining_owned_group_is_reported_as_cleanup_failure(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(os, "killpg", Mock())
    monkeypatch.setattr(process_groups, "wait_group_exit", Mock(return_value=False))
    with pytest.raises(RuntimeError, match="process group did not exit"):
        verify_recovery._stop_group(Mock(pid=321))


@pytest.mark.parametrize("group_exited", [False, True])
def test_group_liveness_is_independent_of_exited_leader_and_bounded(
    monkeypatch: pytest.MonkeyPatch, group_exited: bool
) -> None:
    process = Mock(pid=321)
    process.poll.return_value = 86
    kill = Mock(side_effect=[None, ProcessLookupError()] if group_exited else None)
    clock = Mock(side_effect=[0.0, 0.0, 5.0])
    sleep = Mock()
    monkeypatch.setattr(os, "killpg", kill)
    monkeypatch.setattr(time, "monotonic", clock)
    monkeypatch.setattr(time, "sleep", sleep)
    assert verify_recovery._wait_group_exit(process, timeout=5) is group_exited
    assert kill.call_args_list == [call(321, 0), call(321, 0)]
    assert process.poll.call_count == 2
    sleep.assert_called_once_with(0.02)


def test_missing_group_finishes_without_escalation(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    kill = Mock(side_effect=ProcessLookupError)
    monkeypatch.setattr(os, "killpg", kill)
    verify_recovery._stop_group(Mock(pid=321))
    assert kill.call_args_list == [call(321, 0)]


def test_permission_failure_is_not_reported_as_successful_cleanup(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(os, "killpg", Mock(side_effect=PermissionError))
    with pytest.raises(PermissionError):
        verify_recovery._stop_group(Mock(pid=321))
