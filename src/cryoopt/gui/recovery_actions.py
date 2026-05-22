"""Explicit recovery decisions and debounced worker-side copies of dirty drafts."""

from difflib import unified_diff
from pathlib import Path
from typing import TYPE_CHECKING

from PySide6.QtCore import QTimer
from PySide6.QtWidgets import (
    QDialog,
    QDialogButtonBox,
    QInputDialog,
    QMessageBox,
    QPlainTextEdit,
    QVBoxLayout,
)

from cryoopt.gui.project_session import ProjectSession
from cryoopt.gui.recovery_store import (
    RecoveryRecord,
    RecoveryStore,
    make_recovery,
    read_recovery,
)
from cryoopt.gui.session_requests import SessionRequest
from cryoopt.io.project_json import load_project_json, read_project_bytes

if TYPE_CHECKING:
    from cryoopt.gui.main_window import MainWindow


class RecoveryActions:
    def __init__(self, window: "MainWindow", directory: Path) -> None:
        self.window = window
        self.store = RecoveryStore(directory)
        self._recovered_record: RecoveryRecord | None = None
        self.timer = QTimer(window)
        self.timer.setSingleShot(True)
        self.timer.setInterval(1200)
        self.timer.timeout.connect(self.save_copy)

    def schedule(self) -> None:
        self.timer.start()

    def reset_session(self) -> None:
        self.timer.stop()
        self._recovered_record = None

    def save_copy(self) -> None:
        self.timer.stop()
        session = self.window.session
        if not session.dirty:
            return
        store, source_hash = self.store, session.source_hash

        def write(request: SessionRequest) -> str:
            record = make_recovery(
                request.session_id, request.data, request.source_path, source_hash
            )
            return str(store.save(record))

        self.window.jobs.background(write, self._copied)

    def inspect(self) -> None:
        self.window.jobs.start("open", lambda _: self.store.entries(), self._listed)

    def open_draft(self, path: str) -> None:
        self.window.jobs.start(
            "open",
            lambda _: read_recovery(path),
            lambda request, result: self._loaded(request, result, Path(path)),
        )

    def after_save(self) -> None:
        self.timer.stop()
        store = self.store
        session_id = self.window.session.session_id
        recovered = self._recovered_record
        self._recovered_record = None

        def discard(_: SessionRequest) -> None:
            store.discard(session_id)
            if recovered is not None:
                store.discard(recovered.session_id, expected=recovered)

        self.window.jobs.background(discard, lambda request, result: None)

    def _copied(self, request: SessionRequest, outcome: object) -> None:
        if request.generation == self.window.session.generation:
            self.window.recovery_status.setText("Recovery copy saved locally")

    def _listed(self, request: SessionRequest, outcome: object) -> None:
        if not isinstance(outcome, tuple):
            raise TypeError("Expected recovery paths.")
        paths = tuple(str(path) for path in outcome)
        if not paths:
            self.window.show_message("No saved recovery copies.")
            return
        selected, accepted = QInputDialog.getItem(
            self.window,
            "Recovery copies",
            "Choose a local copy to inspect:",
            paths,
            0,
            False,
        )
        if accepted:
            self.open_draft(selected)

    def _loaded(self, request: SessionRequest, outcome: object, path: Path) -> None:
        if not isinstance(outcome, RecoveryRecord):
            raise TypeError("Expected a recovery record.")
        dialog = QMessageBox(self.window)
        dialog.setWindowTitle("Inspect local draft")
        dialog.setText(
            f"Saved: {outcome.saved_at_utc}\n"
            f"Source: {outcome.source_path or '(unsaved)'}\n"
            "Recovery opens an editable copy; it never overwrites the source."
        )
        recover = dialog.addButton("Recover copy", QMessageBox.ButtonRole.AcceptRole)
        compare = dialog.addButton(
            "View differences", QMessageBox.ButtonRole.ActionRole
        )
        discard = dialog.addButton(
            "Discard recovery copy", QMessageBox.ButtonRole.DestructiveRole
        )
        canonical = (
            self.store.directory / (outcome.session_id + ".cryodraft")
        ).absolute()
        is_private_record = path.absolute() == canonical
        discard.setEnabled(is_private_record)
        dialog.addButton(QMessageBox.StandardButton.Cancel)
        dialog.exec()
        if not self.window.session.accepts(request):
            self.window.show_message(
                "The project changed while inspecting recovery; inspect the copy again."
            )
            return
        clicked = dialog.clickedButton()
        if clicked == recover:
            if not self.window.confirm_abandon() or not self.window.session.accepts(
                request
            ):
                return
            session = ProjectSession(load_project_json(outcome.data))
            session.mark_recovered(outcome.source_path, outcome.source_hash)
            self.window.bind_session(session)
            self._recovered_record = outcome if is_private_record else None
            self.window.show_message("Recovered draft. Validate and save explicitly.")
        elif clicked == compare:
            self.window.jobs.start(
                "open", lambda _: _recovery_diff(outcome), self._show_diff
            )
        elif clicked == discard:
            store = self.store
            self.window.jobs.start(
                "save",
                lambda _: store.discard(outcome.session_id, expected=outcome),
                lambda request, result: self.window.show_message(
                    "Recovery copy discarded; source unchanged."
                ),
                mutating=True,
            )

    def _show_diff(self, request: SessionRequest, outcome: object) -> None:
        dialog = QDialog(self.window)
        dialog.setWindowTitle("Saved source versus recovery draft")
        dialog.resize(900, 600)
        layout = QVBoxLayout(dialog)
        text = QPlainTextEdit()
        text.setReadOnly(True)
        text.setAccessibleName("Recovery differences")
        text.setPlainText(str(outcome))
        layout.addWidget(text)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        buttons.rejected.connect(dialog.reject)
        layout.addWidget(buttons)
        dialog.exec()


def _recovery_diff(record: RecoveryRecord) -> str:
    import json

    source: dict[str, object] = {}
    if record.source_path is not None:
        try:
            source = dict(load_project_json(read_project_bytes(record.source_path)))
        except (OSError, ValueError) as exc:
            return (
                f"Saved source could not be read: {exc}\n"
                "Recovery draft remains available."
            )
    before = json.dumps(
        source, indent=2, sort_keys=True, ensure_ascii=False
    ).splitlines()
    after = json.dumps(
        load_project_json(record.data), indent=2, sort_keys=True, ensure_ascii=False
    ).splitlines()
    return (
        "\n".join(
            unified_diff(
                before, after, fromfile="saved source", tofile="recovery draft"
            )
        )
        or "No text differences."
    )
