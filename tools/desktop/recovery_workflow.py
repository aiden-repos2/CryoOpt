"""Real widget actions for restart recovery after a completed private copy."""

import os
import platform
import sys
from pathlib import Path
from typing import Literal

from PySide6.QtCore import QEvent, QObject, Qt, QTimer, Signal
from PySide6.QtGui import QKeyEvent
from PySide6.QtWidgets import QApplication, QDialog, QFileDialog, QLineEdit

from cryoopt.contracts.validation import ValidationStatus
from cryoopt.gui.main_window import MainWindow
from cryoopt.gui.project_storage import content_hash
from cryoopt.gui.session_requests import SessionRequest
from tools.desktop.build_inventory import file_hash, write_json
from tools.desktop.recovery_dialogs import DialogChoice, RecoveryDialogs
from tools.desktop.recovery_records import (
    ABRUPT_EXIT,
    RecoveryRequest,
    check_copy,
    edit_field,
    ready_record,
)
from tools.desktop.recovery_results import saved_file_evidence
from tools.desktop.recovery_session_checks import recovered_session_checks


class RecoveryWindow(MainWindow):
    def __init__(self, directory: Path) -> None:
        self.errors: list[str] = []
        super().__init__(directory)

    def show_error(self, message: str, details: str | None = None) -> None:
        self.errors.append(message + ("\n" + details if details else ""))


class RecoveryWorkflow(QObject):
    finished = Signal(int)

    def __init__(
        self,
        application: QApplication,
        request: RecoveryRequest,
        phase: Literal["prepare", "recover"],
        expected: bytes,
        prepared: dict[str, object] | None = None,
    ) -> None:
        super().__init__()
        self.request, self.expected = request, expected
        self.window = RecoveryWindow(request.store)
        self.initial_session = self.window.session
        self.dialogs = RecoveryDialogs(self.window)
        self.prepared = prepared
        self.abrupt_ready = False
        self.report: dict[str, object] = {
            "status": "running",
            "phase": phase,
            "case": request.case,
            "token": request.token,
            "frozen": bool(getattr(sys, "frozen", False)),
            "pid": os.getpid(),
            "python": sys.version,
            "platform": platform.platform(),
            "qt_platform": application.platformName(),
            "errors": self.window.errors,
        }
        self.phase = "open" if phase == "prepare" else "cancel"
        self.timer = QTimer(self)
        self.timer.setInterval(25)
        self.timer.timeout.connect(self.advance)
        self.deadline = QTimer(self)
        self.deadline.setSingleShot(True)
        self.deadline.timeout.connect(lambda: self.fail("Recovery workflow timed out"))
        self.deadline.start(45000)
        self.window.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
        if phase == "prepare":
            # The scripted edit goes straight to the field. Keep user keystrokes out.
            self.window.setWindowFlag(Qt.WindowType.WindowDoesNotAcceptFocus)
        self.window.show()
        if phase == "prepare":
            self.window.project_actions.open_path(str(request.project))
        else:
            self._inspect("Cancel")
        self.timer.start()

    def _inspect(self, button: str) -> None:
        if self.prepared is None:
            raise ValueError("Recovery requires verified preparation")
        self.dialogs.expect(
            DialogChoice("Recovery copies", "OK", str(self.prepared["recovery_path"])),
            DialogChoice("Inspect local draft", button),
        )
        self.window.recovery.inspect()

    def advance(self) -> None:
        try:
            self._advance()
        except Exception as exc:
            self.fail(f"{type(exc).__name__}: {exc}")

    def _advance(self) -> None:
        window = self.window
        if window.errors and self.phase not in {"failed", "closing"}:
            self.fail("Recovery action reported an error")
        idle = window.jobs.settled
        if (
            self.phase == "open"
            and idle
            and window.session.source_path == str(self.request.project)
        ):
            path, text = edit_field(self.request.case)
            if not window.builder.focus_path(path) or window.builder.form is None:
                raise ValueError("The requested builder field is unavailable")
            line = window.builder.form.findChild(QLineEdit, "field:" + path)
            if line is None:
                raise ValueError("The builder field has no actual text editor")
            line.setFocus(Qt.FocusReason.OtherFocusReason)
            line.selectAll()
            for character in text:
                QApplication.sendEvent(
                    line,
                    QKeyEvent(
                        QEvent.Type.KeyPress,
                        0,
                        Qt.KeyboardModifier.NoModifier,
                        character,
                    ),
                )
            if window.session.data != self.expected or not window.session.dirty:
                raise ValueError("Actual builder edit differs from the expected draft")
            self.phase = "copy"
        elif (
            self.phase == "copy"
            and idle
            and window.recovery_status.text() == "Recovery copy saved locally"
        ):
            self.phase = "preparing"
            window.jobs.start("open", self._write_ready, self._ready)
        elif self.phase == "cancel" and idle and not self.dialogs.choices:
            if window.session is not self.initial_session or window.session.dirty:
                raise ValueError("Cancelling recovery changed the session")
            self.phase = "checking-cancel"
            window.jobs.start("open", self._check_cancel, self._cancelled)
        elif self.phase == "recover" and idle and not self.dialogs.choices:
            self._recovered()
        elif self.phase == "validate" and idle and window.session.validation_current:
            validation = window.session.validation
            expected = (
                ValidationStatus.VALID
                if self.request.case == "valid"
                else ValidationStatus.INVALID
            )
            if validation is None or validation.status is not expected:
                raise ValueError(
                    "Recovered validation did not retain the expected state"
                )
            self.report["validation_status"] = validation.status.value
            self._save()
        elif self.phase == "save" and idle and not self.dialogs.choices:
            self.phase = "checking-save"
            window.jobs.start("open", self._check_saved, self._saved)
        elif self.phase == "failed" and idle:
            self._shutdown()
        elif self.phase == "closing" and not window.isVisible():
            self.timer.stop()
            self.deadline.stop()
            window.result_actions.documents.close()
            self.finished.emit(0 if self.report["status"] == "passed" else 1)

    def _write_ready(self, session: SessionRequest) -> dict[str, object]:
        record = ready_record(
            self.request,
            session.session_id,
            frozen=bool(self.report["frozen"]),
            pid=os.getpid(),
        )
        write_json(self.request.directory / "prepared.json", record)
        return record

    def _ready(self, request: SessionRequest, result: object) -> None:
        if not isinstance(result, dict):
            raise TypeError("Expected completed recovery readiness")
        self.abrupt_ready = True
        self.timer.stop()
        self.deadline.stop()
        self.finished.emit(ABRUPT_EXIT)

    def _check_cancel(self, request: SessionRequest) -> None:
        if self.prepared is None:
            raise ValueError("Missing preparation")
        check_copy(self.request, str(self.prepared["session_id"]))
        if (
            file_hash(Path(str(self.prepared["recovery_path"])))
            != self.prepared["recovery_hash"]
        ):
            raise ValueError("Cancelling inspection changed the recovery file")

    def _cancelled(self, request: SessionRequest, result: object) -> None:
        self.report["cancel_preserved_session_and_copy"] = True
        self.phase = "recover"
        self._inspect("Recover copy")

    def _recovered(self) -> None:
        session = self.window.session
        checks = recovered_session_checks(
            session, self.initial_session, self.expected, self.prepared
        )
        self.report["restored_session_checks"] = checks
        self.report["restored_active_request"] = (
            session.active_request.kind if session.active_request is not None else None
        )
        if not all(checks.values()):
            raise ValueError(
                "Recovered session lost draft, source identity "
                "or stale-result boundaries"
            )
        self.report.update(
            restored_draft_hash=content_hash(session.data),
            restored_dirty=session.dirty,
            restored_source_path=session.source_path,
            restored_source_hash=session.source_hash,
            no_restored_results=True,
            recovered_session_id=session.session_id,
        )
        self.phase = "validate"
        self.window.analysis.validate()

    def _save(self) -> None:
        self.phase = "save"
        destination = str(self.request.destination)
        if self.request.case == "valid":
            self.dialogs.expect(DialogChoice("Save project as", "Save", destination))
            self.window.project_actions.save_as()
        else:
            self.dialogs.expect(
                DialogChoice("Save local draft", "Save", destination),
                DialogChoice("Save local draft", "Yes"),
            )
            self.window.project_actions.save_draft()

    def _check_saved(self, request: SessionRequest) -> dict[str, object]:
        if self.prepared is None:
            raise ValueError("Missing preparation")
        return saved_file_evidence(self.request, self.prepared)

    def _saved(self, request: SessionRequest, result: object) -> None:
        if not isinstance(result, dict):
            raise TypeError("Expected verified explicit save")
        session = self.window.session
        valid = self.request.case == "valid"
        destination = self.request.destination if valid else self.request.project
        if (
            session.data != self.expected
            or session.dirty is valid
            or session.source_path is None
            or Path(session.source_path) != destination
        ):
            raise ValueError("Explicit save changed the recovered session unexpectedly")
        self.report.update(result)
        self.report.update(
            status="passed",
            source_unchanged=True,
            dialog_actions=self.dialogs.clicked,
            saved_dirty=session.dirty,
        )
        self._shutdown()

    def fail(self, message: str) -> None:
        self.report.update(
            stopped_phase=self.phase,
            dialog_actions=self.dialogs.clicked,
            pending_dialogs=[
                choice.title + ": " + choice.button for choice in self.dialogs.choices
            ],
        )
        self.window.errors.append(message)
        self.report["status"] = "failed"
        self.phase = "failed"
        self.dialogs.stop()
        modal = QApplication.activeModalWidget()
        self.report["active_dialog"] = (
            modal.windowTitle() if modal is not None else None
        )
        if modal is not None:
            self.report["dialog_type"] = type(modal).__name__
        if isinstance(modal, QFileDialog):
            self.report["selected_files"] = modal.selectedFiles()
        if isinstance(modal, QDialog):
            modal.reject()
        self.window.recovery.timer.stop()
        self.window.jobs.cancel()

    def _shutdown(self) -> None:
        self.phase = "closing"
        self.dialogs.stop()
        self.window.recovery.timer.stop()
        # The diagnostic has already checked its explicit save; do not write again.
        self.window.lifecycle.closing = True
        self.window.setEnabled(False)
        self.window.results.plot.shutdown()
