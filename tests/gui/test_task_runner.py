from threading import Event, get_ident

from pytestqt.qtbot import QtBot

from cryoopt.gui.project_session import ProjectSession
from cryoopt.gui.task_runner import TaskCompletion, TaskRunner


def test_work_runs_off_ui_thread_and_returns_on_ui_thread(qtbot: QtBot) -> None:
    runner = TaskRunner()
    request = ProjectSession({}).request("render")
    main_thread = get_ident()
    callbacks: list[int] = []
    runner.completed.connect(lambda _: callbacks.append(get_ident()))
    with qtbot.waitSignal(runner.completed) as signal:
        runner.submit(request, get_ident)
    completion = signal.args[0]
    assert isinstance(completion, TaskCompletion)
    assert completion.outcome != main_thread
    assert callbacks == [main_thread]
    assert not runner.pending_count


def test_cancellation_discards_running_work_and_skips_queued_work(qtbot: QtBot) -> None:
    runner = TaskRunner()
    session = ProjectSession({})
    first, second = session.request("render"), session.request("render")
    started, release = Event(), Event()
    executed: list[str] = []
    completed: list[TaskCompletion] = []
    runner.completed.connect(completed.append)

    def operation() -> int:
        started.set()
        assert release.wait(5)
        return 42

    runner.submit(first, operation)
    runner.submit(second, lambda: executed.append("queued"))
    qtbot.waitUntil(started.is_set)
    runner.cancel_all()
    assert runner.pending_count == 2
    with qtbot.waitSignal(runner.idle):
        release.set()
    assert not executed
    assert len(completed) == 2
    assert all(item.cancelled and item.outcome is None for item in completed)


def test_expected_and_unexpected_failures_are_distinct(qtbot: QtBot) -> None:
    runner = TaskRunner()
    session = ProjectSession({})

    def fail(exception: Exception) -> None:
        raise exception

    with qtbot.waitSignal(runner.completed) as expected_signal:
        runner.submit(
            session.request("render"), lambda: fail(ValueError("input error"))
        )
    expected = expected_signal.args[0]
    assert isinstance(expected, TaskCompletion)
    assert expected.failure is not None and expected.failure.expected
    assert expected.failure.developer_traceback is None
    with qtbot.waitSignal(runner.completed) as unexpected_signal:
        runner.submit(session.request("render"), lambda: fail(RuntimeError("internal")))
    unexpected = unexpected_signal.args[0]
    assert isinstance(unexpected, TaskCompletion)
    assert unexpected.failure is not None and not unexpected.failure.expected
    assert "RuntimeError: internal" in (unexpected.failure.developer_traceback or "")
