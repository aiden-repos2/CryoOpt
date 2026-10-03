"""Desktop entry points for bounded studies and their portable saved bundles."""

from collections.abc import Mapping
from pathlib import Path
from typing import TYPE_CHECKING

from PySide6.QtWidgets import QDialog, QFileDialog

from cryoopt.application.optimization_bundle import (
    expected_input_refs,
    load_optimization_study,
    save_optimization_study,
)
from cryoopt.application.optimization_catalogs import (
    load_optimization_catalogs,
    load_pinned_bundled_catalogs,
    project_scientific_fingerprint,
)
from cryoopt.application.optimization_workflow import (
    OptimizationStudy,
    run_optimization,
)
from cryoopt.contracts.catalog import SourceKind
from cryoopt.contracts.optimization_problem import InputProjectRef, OptimizationProblem
from cryoopt.contracts.project_v2 import SystemProjectV2
from cryoopt.gui.optimization_dialog import OptimizationDialog
from cryoopt.gui.output_destination import protect_project_output
from cryoopt.gui.presented_result import PresentedResult, present_result
from cryoopt.gui.project_session import ProjectSession
from cryoopt.gui.project_storage import content_hash
from cryoopt.gui.session_requests import SessionRequest
from cryoopt.io.project_json import (
    canonical_project_json,
    load_project_json,
    load_system_project,
    read_project_bytes,
)

if TYPE_CHECKING:
    from collections.abc import Callable

    from cryoopt.gui.main_window import MainWindow


class OptimizeActions:
    def __init__(self, window: "MainWindow") -> None:
        self.window = window

    def optimize(self) -> None:
        session = self.window.session
        project = self._saved_project()
        if project is None:
            return
        if not any(
            scenario.operating_case is not None
            and scenario.operating_case.required_for_design
            for scenario in project.scenarios
        ):
            self.window.show_error("Add a required operating case before optimizing.")
            return
        if not all(scenario.system.cable_assemblies for scenario in project.scenarios):
            self.window.show_error("Add a cable assembly before optimizing.")
            return
        fingerprint = project_scientific_fingerprint(project)
        reference = InputProjectRef(
            project_id=project.project_id, project_fingerprint=fingerprint
        )
        generation = session.generation
        dialog = OptimizationDialog(project, reference, self.window)
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return
        if not self.window.project_actions._unchanged(session, generation):
            return
        try:
            problem = dialog.problem()
        except ValueError as exc:
            self.window.show_error(str(exc))
            return
        catalog_paths = self._choose_bundled_catalogs(project, problem)
        if catalog_paths is None or not self.window.project_actions._unchanged(
            session, generation
        ):
            return
        expected_hash = session.source_hash
        self.window.jobs.start_cancellable(
            "optimize",
            lambda request, cancelled: self._run(
                request, problem, expected_hash, catalog_paths, cancelled
            ),
            self._presented,
        )

    def save_study(self) -> None:
        session = self.window.session
        study = session.result
        if not session.result_current or not isinstance(study, OptimizationStudy):
            self.window.show_error("Run a current optimization before saving a study.")
            return
        if study.result.completion_status not in {"complete", "complete_unverified"}:
            self.window.show_error("Only a finished optimization can be saved.")
            return
        generation = session.generation
        path, _ = QFileDialog.getSaveFileName(
            self.window,
            "Save optimization study in a new folder",
            "cryoopt-study",
            "Optimization study folder (*)",
            options=QFileDialog.Option.DontConfirmOverwrite,
        )
        if not path or not self._unchanged_result(session, generation, study):
            return
        try:
            destination = protect_project_output(path, session.source_path)
        except ValueError as exc:
            self.window.show_error(str(exc))
            return
        self.window.jobs.start(
            "save",
            lambda _: save_optimization_study(destination, study),
            lambda _request, _outcome: self.window.show_message(
                f"Saved optimization study: {destination}"
            ),
            mutating=True,
        )

    def open_study(self) -> None:
        session = self.window.session
        generation = session.generation
        if (
            not self.window.confirm_abandon()
            or not self.window.project_actions._unchanged(session, generation)
        ):
            return
        path = QFileDialog.getExistingDirectory(
            self.window, "Open saved optimization study", ""
        )
        if not path or not self.window.project_actions._unchanged(session, generation):
            return
        self.window.jobs.start(
            "open",
            lambda _request: present_result(load_optimization_study(path)),
            self._opened,
        )

    def _saved_project(self) -> SystemProjectV2 | None:
        session = self.window.session
        if session.dirty or session.source_path is None or session.source_hash is None:
            self.window.show_error("Save the version-two project before optimizing.")
            return None
        project = load_system_project(session.data)
        if not isinstance(project, SystemProjectV2):
            self.window.show_error("Optimization requires a version-two project.")
            return None
        return project

    def _choose_bundled_catalogs(
        self, project: SystemProjectV2, problem: OptimizationProblem
    ) -> dict[tuple[str, str], Path] | None:
        pins = list(project.catalog_manifests)
        if problem.generated_cable is not None:
            pins.extend(
                option.catalog_manifest
                for option in problem.generated_cable.construction_options
                if option.catalog_manifest is not None
            )
        keys = sorted(
            {
                (pin.catalog_id, pin.catalog_version)
                for pin in pins
                if pin.source_kind is SourceKind.BUNDLED
            }
        )
        files: dict[tuple[str, str], Path] = {}
        for catalog_id, version in keys:
            chosen, _ = QFileDialog.getOpenFileName(
                self.window,
                f"Choose pinned catalog {catalog_id} {version}",
                "",
                "Catalog JSON (*.json)",
            )
            if not chosen:
                return None
            files[(catalog_id, version)] = Path(chosen)
        return files

    @staticmethod
    def _run(
        request: SessionRequest,
        problem: OptimizationProblem,
        expected_hash: str | None,
        catalog_paths: Mapping[tuple[str, str], Path],
        cancelled: "Callable[[], bool]",
    ) -> PresentedResult:
        if request.source_path is None or expected_hash is None:
            raise ValueError("Save the project before optimizing.")
        source = Path(request.source_path)
        if content_hash(read_project_bytes(source)) != expected_hash:
            raise ValueError(
                "The project changed on disk; reopen it before optimizing."
            )
        project = load_system_project(request.data)
        if not isinstance(project, SystemProjectV2):
            raise ValueError("Optimization requires a version-two project.")
        reference = problem.source_project
        if reference is None or (
            reference.project_id != project.project_id
            or reference.project_fingerprint != project_scientific_fingerprint(project)
        ):
            raise ValueError("The project no longer matches the selected study.")
        inputs = {reference.project_fingerprint: project}
        paths = {reference.project_fingerprint: source}
        bundled = load_pinned_bundled_catalogs(problem, inputs, catalog_paths)
        registry = load_optimization_catalogs(
            problem, inputs, paths, base_registry=bundled
        )
        study = run_optimization(
            problem,
            inputs,
            catalog_registry=registry,
            cancelled=cancelled,
            source_paths=paths,
            bundled_catalog_paths=catalog_paths,
        )
        return present_result(study)

    def _opened(self, request: SessionRequest, outcome: object) -> None:
        if not isinstance(outcome, PresentedResult) or not isinstance(
            outcome.outcome, OptimizationStudy
        ):
            raise TypeError("Expected a saved optimization study.")
        study = outcome.outcome
        reference = expected_input_refs(study.problem)[0]
        project = study.input_projects[reference.project_fingerprint]
        session = ProjectSession(load_project_json(canonical_project_json(project)))
        # Keep edits separate from the saved study.
        session.mark_recovered(None, None)
        self.window.bind_session(session)
        self._presented(session.request("optimize"), outcome)

    def _presented(self, request: SessionRequest, outcome: object) -> None:
        if not isinstance(outcome, PresentedResult) or not isinstance(
            outcome.outcome, OptimizationStudy
        ):
            raise TypeError("Expected an optimization study.")
        self.window.report.clear()
        self.window.report_generation = None
        self.window.session.finish(request, outcome.outcome)
        self.window.result_summary = outcome.status
        self.window.diagnostics.set_diagnostics(outcome.diagnostics)
        self.window.results.set_views(outcome.views)
        self.window.pages.setCurrentWidget(self.window.results)
        self.window.show_message("Study ready. Inspect candidates before saving.")

    def _unchanged_result(
        self, session: object, generation: int, result: OptimizationStudy
    ) -> bool:
        current = self.window.session
        if (
            current is session
            and current.generation == generation
            and current.result is result
            and current.result_current
        ):
            return True
        self.window.show_message("The result changed; choose Save study again.")
        return False


__all__ = ["OptimizeActions"]
