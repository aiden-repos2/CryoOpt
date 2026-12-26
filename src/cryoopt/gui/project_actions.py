"""User-authorized project open/save operations dispatched outside the event loop."""

from pathlib import Path
from typing import TYPE_CHECKING

from PySide6.QtWidgets import QFileDialog, QMessageBox

from cryoopt.application.project_migration import convert_project_v1_to_v2
from cryoopt.gui.output_destination import protect_project_output
from cryoopt.gui.project_session import ProjectSession
from cryoopt.gui.project_storage import (
    OpenedProject,
    SavedProject,
    open_project,
    save_project,
)
from cryoopt.gui.recovery_store import is_draft_path, make_recovery, write_draft
from cryoopt.gui.session_requests import SessionRequest
from cryoopt.io.project_json import (
    canonical_project_json,
    load_project_json,
    load_system_project,
)

if TYPE_CHECKING:
    from cryoopt.gui.main_window import MainWindow


class ProjectActions:
    def __init__(self, window: "MainWindow") -> None:
        self.window = window

    def new(self) -> None:
        session, generation = self.window.session, self.window.session.generation
        if self.window.confirm_abandon() and self._unchanged(session, generation):
            self.window.bind_session(ProjectSession({"schema_version": 1}))
            self.window.show_message(
                "New incomplete draft. Enter your system's inputs explicitly."
            )

    def open(self) -> None:
        session, generation = self.window.session, self.window.session.generation
        if not self.window.confirm_abandon() or not self._unchanged(
            session, generation
        ):
            return
        path, _ = QFileDialog.getOpenFileName(
            self.window,
            "Open CryoOpt project",
            "",
            "Projects (*.json);;Local drafts (*.cryodraft)",
        )
        if path and self._unchanged(session, generation):
            self.open_path(path)

    def open_path(self, path: str) -> None:
        if is_draft_path(Path(path)):
            self.window.recovery.open_draft(path)
        else:
            self.window.jobs.start("open", lambda _: open_project(path), self._opened)

    def save(self) -> None:
        session = self.window.session
        if session.source_path is None:
            self.save_as()
            return
        path, expected = session.source_path, session.source_hash
        self._save(path, expected, True)

    def save_as(self) -> None:
        session, generation = self.window.session, self.window.session.generation
        path, _ = QFileDialog.getSaveFileName(
            self.window,
            "Save project as",
            "project.json",
            "CryoOpt project (*.json)",
            options=QFileDialog.Option.DontConfirmOverwrite,
        )
        if not path or not self._unchanged(session, generation):
            return
        self.window.jobs.start(
            "open", lambda _: _inspect_destination(path), self._save_destination
        )

    def convert_to_v2(self) -> None:
        session, generation = self.window.session, self.window.session.generation
        version = session.draft.get("schema_version")
        if type(version) is not int or version != 1:
            self.window.show_message("Open a version-one project to convert it.")
            return
        default = "project-v2.json"
        if session.source_path is not None:
            source = Path(session.source_path)
            default = str(source.with_name(f"{source.stem}-v2.json"))
        path, _ = QFileDialog.getSaveFileName(
            self.window,
            "Save converted v2 project as",
            default,
            "CryoOpt project (*.json)",
            options=QFileDialog.Option.DontConfirmOverwrite,
        )
        if not path or not self._unchanged(session, generation):
            return
        try:
            protect_project_output(path, session.source_path)
        except ValueError:
            self.window.show_error(
                "Choose another file; conversion cannot replace the opened project "
                "or a symbolic link."
            )
            return
        self.window.jobs.start(
            "open", lambda _: _inspect_destination(path), self._conversion_destination
        )

    def save_draft(self) -> None:
        session, generation = self.window.session, self.window.session.generation
        path, _ = QFileDialog.getSaveFileName(
            self.window,
            "Save local draft",
            "project.cryodraft",
            "Local draft (*.cryodraft)",
            options=QFileDialog.Option.DontConfirmOverwrite,
        )
        if not path:
            return
        # A separate explicit confirmation covers local draft replacement.
        answer = QMessageBox.question(
            self.window,
            "Save local draft",
            "Save an unvalidated local draft? "
            "If this destination already exists, replace it?",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.Cancel,
            QMessageBox.StandardButton.Cancel,
        )
        if answer != QMessageBox.StandardButton.Yes or not self._unchanged(
            session, generation
        ):
            return
        source_hash = self.window.session.source_hash

        def write(request: SessionRequest) -> str:
            record = make_recovery(
                request.session_id, request.data, request.source_path, source_hash
            )
            destination = protect_project_output(path, request.source_path)
            write_draft(destination, record, overwrite=True)
            return path

        self.window.jobs.start("save", write, self._draft_saved, mutating=True)

    def _unchanged(self, session: ProjectSession, generation: int) -> bool:
        if self.window.session is session and session.generation == generation:
            return True
        self.window.show_message(
            "The project changed while a dialog was open; choose the action again."
        )
        return False

    def _opened(self, request: SessionRequest, outcome: object) -> None:
        if not isinstance(outcome, OpenedProject):
            raise TypeError("Expected an opened project.")
        if not outcome.version.supported:
            self.window.show_error(outcome.version.message)
            return
        session = ProjectSession(load_project_json(outcome.data))
        session.mark_saved(outcome.data, outcome.path, outcome.source_hash)
        self.window.bind_session(session)
        self.window.show_message(
            outcome.version.message + " Validate to inspect this system."
        )

    def _save_destination(self, request: SessionRequest, outcome: object) -> None:
        if not isinstance(outcome, tuple) or len(outcome) != 2:
            raise TypeError("Expected a destination inspection.")
        path, expected = outcome
        if expected is not None:
            answer = QMessageBox.question(
                self.window,
                "Replace project?",
                f"Replace the inspected file at {path}?",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.Cancel,
                QMessageBox.StandardButton.Cancel,
            )
            if answer != QMessageBox.StandardButton.Yes:
                return
        if not self.window.session.accepts(request):
            self.window.show_message(
                "The project changed while confirming this save; choose Save As again."
            )
            return
        self._save(path, expected, expected is not None)

    def _conversion_destination(self, request: SessionRequest, outcome: object) -> None:
        if not isinstance(outcome, tuple) or len(outcome) != 2:
            raise TypeError("Expected a destination inspection.")
        path, expected = outcome
        if expected is not None:
            answer = QMessageBox.question(
                self.window,
                "Replace converted project?",
                f"Replace the inspected file at {path}?",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.Cancel,
                QMessageBox.StandardButton.Cancel,
            )
            if answer != QMessageBox.StandardButton.Yes:
                return
        if not self.window.session.accepts(request):
            self.window.show_message(
                "The project changed while confirming conversion; choose it again."
            )
            return
        self.window.jobs.start(
            "save",
            lambda request: self._convert_and_save(request, path, expected),
            self._converted,
            mutating=True,
        )

    @staticmethod
    def _convert_and_save(
        request: SessionRequest, path: str, expected: str | None
    ) -> SavedProject:
        destination = protect_project_output(path, request.source_path)
        project = load_system_project(request.data)
        converted = convert_project_v1_to_v2(project)
        return save_project(
            canonical_project_json(converted),
            destination,
            expected_hash=expected,
            overwrite=expected is not None,
        )

    def _converted(self, request: SessionRequest, outcome: object) -> None:
        if not isinstance(outcome, SavedProject):
            raise TypeError("Expected a verified converted project.")
        session = ProjectSession(load_project_json(outcome.written_data))
        session.mark_saved(outcome.written_data, outcome.path, outcome.source_hash)
        self.window.bind_session(session)
        self.window.show_message(f"Converted project saved: {outcome.path}")

    def _save(self, path: str, expected: str | None, overwrite: bool) -> None:
        self.window.jobs.start(
            "save",
            lambda request: save_project(
                request.data, path, expected_hash=expected, overwrite=overwrite
            ),
            self._saved,
            mutating=True,
        )

    def _saved(self, request: SessionRequest, outcome: object) -> None:
        if not isinstance(outcome, SavedProject):
            raise TypeError("Expected a verified save outcome.")
        self.window.session.mark_saved(
            outcome.draft_data, outcome.path, outcome.source_hash
        )
        self.window.show_message(f"Saved project: {outcome.path}")
        self.window.recovery.after_save()

    def _draft_saved(self, request: SessionRequest, outcome: object) -> None:
        self.window.show_message(
            f"Saved local draft: {outcome}. Project validation is still required."
        )


def _inspect_destination(path: str) -> tuple[str, str | None]:
    destination = Path(path).absolute()
    if destination.exists():
        from cryoopt.gui.project_storage import content_hash
        from cryoopt.io.project_json import read_project_bytes

        return str(destination), content_hash(read_project_bytes(destination))
    return str(destination), None
