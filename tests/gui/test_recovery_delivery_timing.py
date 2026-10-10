import json
from pathlib import Path
from types import SimpleNamespace
from typing import cast
from uuid import uuid4

import pytest
from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import QApplication, QMessageBox
from pytestqt.qtbot import QtBot
from tests.gui.test_workflow_boundaries import Desktop
from tests.gui.test_workflow_boundaries import desktop as desktop
from tools.desktop.recovery_dialogs import DialogChoice, RecoveryDialogs
from tools.desktop.recovery_records import expected_draft
from tools.desktop.recovery_workflow import RecoveryWorkflow

from cryoopt.gui.project_session import ProjectSession
from cryoopt.gui.project_storage import content_hash
from cryoopt.gui.recovery_store import make_recovery
from cryoopt.gui.session_requests import SessionRequest
from cryoopt.gui.task_runner import TaskCompletion


class _WorkflowProbe(SimpleNamespace):
    def _advance(self) -> None:
        RecoveryWorkflow._advance(cast(RecoveryWorkflow, self))

    def _recovered(self) -> None:
        RecoveryWorkflow._recovered(cast(RecoveryWorkflow, self))


@pytest.mark.parametrize(
    ("button_label", "phase"), (("Cancel", "cancel"), ("Recover copy", "recover"))
)
def test_recovery_check_waits_for_actual_modal_delivery(
    desktop: Desktop,
    qtbot: QtBot,
    tmp_path: Path,
    reference_bytes: bytes,
    monkeypatch: pytest.MonkeyPatch,
    button_label: str,
    phase: str,
) -> None:
    window = desktop.window
    initial = window.session
    expected = expected_draft("valid")
    source_path = str(tmp_path / "source.json")
    source_hash = content_hash(reference_bytes)
    record = make_recovery(str(uuid4()), expected, source_path, source_hash)
    recovery_path = window.recovery.store.save(record)
    original_copy = recovery_path.read_bytes()
    driver = RecoveryDialogs(window)
    driver.expect(DialogChoice("Inspect local draft", button_label))
    validations: list[bool] = []
    followups: list[bool] = []
    monkeypatch.setattr(window, "errors", desktop.errors, raising=False)
    monkeypatch.setattr(window.analysis, "validate", lambda: validations.append(True))
    probe = _WorkflowProbe(
        window=window,
        initial_session=initial,
        expected=expected,
        prepared={"source_path": source_path, "source_hash": source_hash},
        dialogs=driver,
        phase=phase,
        report={},
        _check_cancel=lambda request: None,
        _cancelled=lambda request, outcome: followups.append(True),
    )
    snapshots: list[dict[str, object]] = []
    failures: list[str] = []
    completed: list[TaskCompletion] = []
    window.jobs.runner.completed.connect(completed.append)

    def observe_delivery(point: str) -> None:
        request = window.session.active_request
        snapshot: dict[str, object] = {
            "point": point,
            "workers": window.jobs.runner.pending_count,
            "settled": window.jobs.settled,
            "choices": len(driver.choices),
            "initial_session": window.session is initial,
            "request_kind": request.kind if request is not None else None,
        }
        try:
            probe._advance()
        except Exception as exc:
            failures.append(f"{point}: {type(exc).__name__}: {exc}")
        snapshot.update(
            phase_after=probe.phase,
            validations_after=len(validations),
            followups_after=len(followups),
            request_unchanged=window.session.active_request == request,
        )
        snapshots.append(snapshot)

    original_bind = window.bind_session

    def bind_session(session: ProjectSession) -> None:
        original_bind(session)
        window.recovery.timer.stop()
        observe_delivery("session_bound")

    monkeypatch.setattr(window, "bind_session", bind_session)
    original_exec = QMessageBox.exec
    modal_events: list[dict[str, object]] = []
    watchdog_fired: list[bool] = []

    def modal_exec(dialog: QMessageBox) -> int:
        def record(point: str) -> None:
            clicked = dialog.clickedButton()
            modal_events.append(
                {
                    "point": point,
                    "clicked_button": clicked.text() if clicked is not None else None,
                    "visible": dialog.isVisible(),
                    "native_proxy": dialog.testAttribute(
                        Qt.WidgetAttribute.WA_DontShowOnScreen
                    ),
                    "result": dialog.result(),
                }
            )

        dialog.buttonClicked.connect(lambda _: record("button_clicked"))
        dialog.finished.connect(lambda _: record("finished"))
        dialog.finished.connect(lambda _: observe_delivery("dialog_finished"))
        watchdog = QTimer(dialog)
        watchdog.setSingleShot(True)
        watchdog.timeout.connect(lambda: watchdog_fired.append(True))
        watchdog.timeout.connect(dialog.reject)
        watchdog.start(5000)
        try:
            result = original_exec(dialog)
            record("exec_return")
            return result
        finally:
            watchdog.stop()

    monkeypatch.setattr(QMessageBox, "exec", modal_exec)
    try:
        window.recovery.open_draft(str(recovery_path))
        open_request = window.session.active_request
        assert open_request is not None and open_request.kind == "open"
        qtbot.waitUntil(
            lambda: any(item.request == open_request for item in completed),
            timeout=10000,
        )
        print(
            json.dumps(
                {
                    "check": "recovery-modal-delivery",
                    "qt_platform": QApplication.platformName(),
                    "requested_button": button_label,
                    "modal_events": modal_events,
                    "watchdog_fired": bool(watchdog_fired),
                    "delivery_snapshots": snapshots,
                    "driver_clicked": driver.clicked,
                },
                sort_keys=True,
            )
        )
        assert not failures
        expected_points = ["dialog_finished"]
        if phase == "recover":
            expected_points.append("session_bound")
        assert [item["point"] for item in snapshots] == expected_points
        for snapshot in snapshots:
            assert snapshot["workers"] == 0
            assert snapshot["choices"] == 0
            assert snapshot["settled"] is False
            assert snapshot["phase_after"] == phase
            assert snapshot["validations_after"] == 0
            assert snapshot["followups_after"] == 0
            assert snapshot["request_unchanged"] is True
        assert snapshots[0]["initial_session"] is True
        assert snapshots[0]["request_kind"] == "open"
        assert driver.clicked == ["Inspect local draft: " + button_label]
        assert window.jobs.settled
        assert window.session.active_request is None
        if phase == "cancel":
            assert window.session is initial and not initial.dirty
        else:
            assert snapshots[1]["initial_session"] is False
            assert snapshots[1]["request_kind"] is None
            assert window.session is not initial
        assert recovery_path.read_bytes() == original_copy

        probe._advance()
        if phase == "cancel":
            assert probe.phase == "checking-cancel"
            qtbot.waitUntil(lambda: followups == [True], timeout=10000)
            assert not validations
        else:
            assert probe.phase == "validate"
            assert validations == [True]
            checks = probe.report["restored_session_checks"]
            assert len(checks) == 10 and all(checks.values())
            assert probe.report["restored_active_request"] is None
            assert not followups
        assert window.jobs.settled
    finally:
        driver.stop()
        window.recovery.timer.stop()


def test_delivery_depth_survives_nested_callback_and_exception(
    desktop: Desktop,
) -> None:
    jobs = desktop.window.jobs
    request = desktop.window.session.request("open")
    states: list[tuple[str, bool, int]] = []

    def observe(point: str) -> None:
        states.append((point, jobs.settled, jobs.runner.pending_count))

    def inner(current: SessionRequest, outcome: object) -> None:
        observe("inner")
        assert current == request and outcome == "inner result"
        raise ValueError("deliberate nested delivery failure")

    def outer(current: SessionRequest, outcome: object) -> None:
        observe("outer_before")
        assert current == request and outcome == "outer result"
        jobs._deliver(inner, current, "inner result")
        observe("outer_after")

    assert jobs.settled
    jobs._deliver(outer, request, "outer result")
    assert states == [
        ("outer_before", False, 0),
        ("inner", False, 0),
        ("outer_after", False, 0),
    ]
    assert jobs.settled
    assert len(desktop.errors) == 1
    assert "result could not be displayed" in desktop.errors[0]
    desktop.errors.clear()
    desktop.window.session.cancel()
