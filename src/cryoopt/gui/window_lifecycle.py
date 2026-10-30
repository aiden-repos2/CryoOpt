"""Close decisions keep recovery writes, worker threads and browser lifetime safe."""

from typing import TYPE_CHECKING

from PySide6.QtCore import QTimer
from PySide6.QtGui import QCloseEvent
from PySide6.QtWidgets import QMessageBox

from cryoopt.gui.project_session import ProjectSession

if TYPE_CHECKING:
    from cryoopt.gui.main_window import MainWindow


class WindowLifecycle:
    def __init__(self, window: "MainWindow") -> None:
        self.window = window
        self.closing = False
        self.safe_to_close = False

    def confirm_abandon(self) -> bool:
        window = self.window
        session, generation = window.session, window.session.generation
        if window.write_locked:
            window.show_message("Wait for the file write before changing projects.")
            return False
        if not window.session.dirty:
            return True
        answer = QMessageBox.question(
            window,
            "Unsaved draft",
            "Discard unsaved changes and proceed? Use Save or Save Draft first "
            "to keep them. Recovery is best-effort and not a substitute for saving.",
            QMessageBox.StandardButton.Discard | QMessageBox.StandardButton.Cancel,
            QMessageBox.StandardButton.Cancel,
        )
        if answer == QMessageBox.StandardButton.Discard:
            if not self._unchanged(session, generation):
                return False
            window.recovery.save_copy()
            return True
        return False

    def close_event(self, event: QCloseEvent) -> None:
        window = self.window
        session, generation = window.session, window.session.generation
        if self.safe_to_close:
            event.accept()
            return
        if self.closing or not window.confirm_abandon():
            event.ignore()
            return
        if not self._unchanged(session, generation):
            event.ignore()
            return
        if window.jobs.runner.pending_count:
            answer = QMessageBox.question(
                window,
                "Background work",
                "Wait for background work to finish, then close? "
                "Pending results will not be used.",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.Cancel,
                QMessageBox.StandardButton.Cancel,
            )
            if answer != QMessageBox.StandardButton.Yes:
                event.ignore()
                return
            if not self._unchanged(session, generation):
                event.ignore()
                return
        self.closing = True
        # A modal dialog can outlast the final worker's idle signal.
        if window.jobs.runner.pending_count:
            window.jobs.cancel()
        else:
            window.results.plot.shutdown()
        window.setEnabled(False)
        event.ignore()

    def _unchanged(self, session: ProjectSession, generation: int) -> bool:
        if self.window.session is session and session.generation == generation:
            return True
        self.window.show_message(
            "The project changed while confirming close; review the current draft."
        )
        return False

    def abort_close(self) -> None:
        self.closing = False
        self.window.setEnabled(True)

    def work_finished(self) -> None:
        if self.closing:
            self.window.results.plot.shutdown()

    def browser_closed(self) -> None:
        self.safe_to_close = True
        QTimer.singleShot(0, self.window.close)
